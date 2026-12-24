//! Diagnostic commands are available exclusively in a disposable self-test session.
use super::*;
use std::{thread, time::Duration};

use crate::memory::rss;
pub fn record(h: &Host, row: &Value) -> Result<(), String> {
    let mut f = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(h.dir.join("result.jsonl"))
        .map_err(|e| e.to_string())?;
    writeln!(f, "{}", row)
        .and_then(|_| f.sync_data())
        .map_err(|e| e.to_string())
}
pub fn dispatch(app: &AppHandle, window: &WebviewWindow, p: &Value) -> Result<Value, String> {
    let op = p["op"].as_str().ok_or("op")?;
    let state = app.state::<Mutex<Host>>();
    if !state.lock().unwrap().test {
        return Err("Chỉ dùng trong phiên kiểm thử".into());
    }
    match op {
        "test_conflict" => {
            state.lock().unwrap().samples.clear();
            for w in app.webview_windows().values() {
                w.eval("window.traceConflict?.()")
                    .map_err(|e| e.to_string())?;
            }
        }
        "test_sample" => {
            let engine = match p["engine"].as_str() {
                Some("canvas") => "canvas",
                Some("lwc") => "lwc",
                _ => return Err("engine".into()),
            };
            state.lock().unwrap().samples.clear();
            for w in app.webview_windows().values() {
                w.eval(format!("window.traceBench?.('{engine}')"))
                    .map_err(|e| e.to_string())?;
            }
        }
        "test_ready" => {
            let mut h = state.lock().unwrap();
            h.samples
                .insert(window.label().to_string(), p["sample"].clone());
        }
        "test_check" => {
            let h = state.lock().unwrap();
            return Ok(
                json!({"samples":h.samples,"host_rss":rss(std::process::id()),"core_rss":rss(h.child.id()),"core":h.child.id()}),
            );
        }
        "test_close" => {
            for (label, w) in app.webview_windows() {
                if label != window.label() {
                    w.destroy().map_err(|e| e.to_string())?
                }
            }
        }
        "test_single" => {
            let mut child = Command::new(std::env::current_exe().map_err(|e| e.to_string())?)
                .arg("--probe-existing")
                .spawn()
                .map_err(|e| e.to_string())?;
            let result = child.wait().map_err(|e| e.to_string())?;
            return Ok(json!({"exit":result.code()}));
        }
        "test_last" => {
            let app = app.clone();
            let w = window.clone();
            thread::spawn(move || {
                thread::sleep(Duration::from_millis(150));
                let _ = w.close();
                thread::sleep(Duration::from_millis(900));
                let n = app.webview_windows().len();
                {
                    let state = app.state::<Mutex<Host>>();
                    let mut h = state.lock().unwrap();
                    let v = h.call(&json!({"v":1,"op":"init"})).unwrap_or_default();
                    h.resume_test = true;
                    let _ = record(
                        &h,
                        &json!({"background_windows":n,"core":h.child.id(),"at":v["frame"]["at"],"id":v["meta"]["id"]}),
                    );
                }
                if n == 0 {
                    let _ = show(&app, false);
                } else {
                    app.exit(1)
                }
            });
        }
        "result" => {
            let h = state.lock().unwrap();
            record(&h, &p["value"])?;
            if p["done"] == true {
                drop(h);
                app.exit(0);
            }
        }
        _ => return Err("Sai yêu cầu kiểm thử".into()),
    }
    Ok(json!({}))
}
