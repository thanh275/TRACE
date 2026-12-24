mod advisor;
mod minutes;
mod live;
mod feed;
mod deepseek;
mod memory;
mod qa;
use serde_json::{json, Value};
use std::{
    io::{BufRead, BufReader, Write},
    path::PathBuf,
    process::{Child, ChildStdout, Command, Stdio},
    sync::Mutex,
};
use tauri::{
    menu::{Menu, PredefinedMenuItem, Submenu},
    AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
};
struct Host {
    feed: feed::Feed,
    child: Child,
    out: BufReader<ChildStdout>,
    dir: PathBuf,
    test: bool,
    samples: std::collections::BTreeMap<String, Value>,
    resume_test: bool,
}
impl Host {
    fn call(&mut self, p: &Value) -> Result<Value, String> {
        let input = self.child.stdin.as_mut().ok_or("Lõi đã tắt")?;
        writeln!(input, "{}", p).map_err(|e| e.to_string())?;
        let mut line = String::new();
        self.out.read_line(&mut line).map_err(|e| e.to_string())?;
        serde_json::from_str(&line)
            .map_err(|_| "Lõi không phản hồi. Mở lại TRACE để phục hồi.".into())
    }
}
fn show(app: &AppHandle, new: bool) -> Result<(), String> {
    let windows = app.webview_windows();
    if !new || !app.state::<Mutex<Host>>().lock().map_err(|_|"Lỗi trạng thái")?.test {
        if let Some(w) = windows.values().next() {
            let _ = w.unminimize();
            let _ = w.show();
            let _ = w.set_focus();
            return Ok(());
        }
    }
    let n = (1..=3)
        .find(|n| !windows.contains_key(&format!("trace{n}")))
        .ok_or("Tối đa 3 cửa sổ")?;
    let mut w = WebviewWindowBuilder::new(app, format!("trace{n}"), WebviewUrl::default())
        .title(format!("TRACE   /   Phòng thử 0{n}"))
        .inner_size(1240., 790.)
        .min_inner_size(910., 620.)
        .on_navigation(|url| url.scheme() == "tauri" && url.host_str() == Some("localhost"));
    {
        let state = app.state::<Mutex<Host>>();
        let h = state.lock().unwrap();
        if h.test {
            w = w.initialization_script(format!(
                "window.__labTest={n};window.__resumeTest={};",
                h.resume_test
            ));
            if n > 1 {
                w = w.position(65. + n as f64 * 45., 80. + n as f64 * 20.);
            }
        }
    }
    w.build().map_err(|e| e.to_string())?;
    Ok(())
}
fn vault_path()->Result<PathBuf,String>{
        let file=std::env::current_exe().map_err(|_|"Thiếu ứng dụng")?;
        let dir=file.ancestors().nth(4).ok_or("Thiếu thư mục ứng dụng")?;
        let vault=dir.join("TRACE-Vault.app");
        if vault.is_symlink() || !vault.is_dir() || !Command::new("/usr/bin/codesign")
            .args(["--verify","--strict","-R=identifier \"local.trace.vault\""]).arg(&vault)
            .status().is_ok_and(|s|s.success()){
            return Err("Đặt TRACE-Vault.app đã ký cạnh TRACE.app rồi thử lại.".into());
        }
        Ok(vault)
}
#[tauri::command]
async fn relay(app: AppHandle, window: WebviewWindow, payload: Value) -> Result<Value, String> {
    let op = payload["op"].as_str().ok_or("Thiếu yêu cầu")?;
    if payload["v"] != 1 || op == "quit" {
        return Err("Yêu cầu không hợp lệ".into());
    }
    if matches!(op, "chat_ticket"|"chat_snapshot"|"study_probe"|"study_ticket"|"study_snapshot"|"study_propose"|"minute_jobs" | "minute_page" | "minute_stop" | "lab_ticket" | "budget_receipt") {
        return Err("Hạn mức chỉ dành cho bước xác nhận gốc".into());
    }
    if op=="open_market_vault" {
        if app.state::<Mutex<Host>>().lock().map_err(|_|"Lỗi trạng thái")?.test {
            return Err("Kiểm thử không mở Keychain".into());
        }
        // This command may only open the companion next to TRACE. No credential parameters.
        let vault=vault_path()?;
        if !Command::new("/usr/bin/open").arg(&vault).status().is_ok_and(|s|s.success()){
            return Err("Không mở được TRACE-Vault. Hãy mở từ Finder.".into());
        }
        return Ok(json!({"opened":true}));
    }
    if op=="tab_chat" {
        return tauri::async_runtime::spawn_blocking(move || advisor::chat(&app,&payload)).await.map_err(|_|"Lỗi trò chuyện")?;
    }
    if op=="market_info" {
        if app.state::<Mutex<Host>>().lock().map_err(|_|"Lỗi trạng thái")?.test {
            return Err("Chế độ thử ngoại tuyến".into())
        }
        if payload["kind"] == "pulse" {
            return tauri::async_runtime::spawn_blocking(move || minutes::pulse(&app,&payload)).await.map_err(|_|"Lỗi bảng giá")?;
        }
        return tauri::async_runtime::spawn_blocking(move || minutes::info(&payload)).await.map_err(|_|"Lỗi tra dữ liệu")?;
    }
    if op=="probe_binance" {
        return tauri::async_runtime::spawn_blocking(move || minutes::probe(&app,&payload)).await.map_err(|_|"Lỗi kiểm tra Binance")?;
    }
    if matches!(op,"advisor_call"|"advisor_bench") {
        return tauri::async_runtime::spawn_blocking(move || advisor::request(&app,&payload,false))
             .await.map_err(|_| "Lỗi thử model")?;
    }
    if matches!(op,"ask_deepseek"|"ask_filtered") {
        return tauri::async_runtime::spawn_blocking(move || deepseek::check(app, payload))
            .await.map_err(|_| "Lỗi bước thử DeepSeek")?;
    }
    if op == "window" {
        show(&app, true)?;
        return Ok(json!({}));
    }
    if op == "metrics" {
        let state = app.state::<Mutex<Host>>();
        let mut h = state.lock().map_err(|_| "Lỗi trạng thái")?;
        let child=h.child.id();
        return Ok(json!({"windows":app.webview_windows().len(),"offline":!h.feed.running(),
            "host_rss":memory::rss(std::process::id()),"core_rss":memory::rss(child)}));
    }
    if op.starts_with("test_") || op == "result" {
        return qa::dispatch(&app, &window, &payload);
    }
    let answer = {
        let state = app.state::<Mutex<Host>>();
        let mut h = state.lock().map_err(|_| "Host lock")?;
        if op.starts_with("adaptive_"){return Err("Chỉ chạy từ bộ đọc kho".into())}
        if op=="archive_begin"||op=="archive_live"&&payload["action"]=="attach"{return Err("Chỉ bộ thu được tạo phiên lưu".into())}
        if (op.starts_with("archive_")||op=="quota") && h.feed.running(){return Err("Hãy dừng phiên trực tiếp trước".into())}
        if op.starts_with("feed_"){
            let result=h.feed_call(op,&payload)?;
            if op!="feed_read" {
                for (_,w) in app.webview_windows(){let _=w.eval("window.syncFeedBadge?.()");}
            }
            return Ok(result)
        }
        if op=="open" && h.feed.running(){return Err("Dừng nguồn trực tiếp trước khi phát lại".into())}
        if op == "save" {
            let ext = payload["ext"].as_str().ok_or("Định dạng")?;
            let body = payload["body"].as_str().ok_or("Tệp trống")?;
            if !matches!(ext, "html" | "json") || body.len() > 1_000_000 {
                return Err("Sai định dạng".into());
            }
            let dir = h.dir.parent().unwrap().join("Reports");
            std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
            let file = dir.join(format!(
                "TRACE-{}.{}",
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap()
                    .as_millis(),
                ext
            ));
            let mut f = std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&file)
                .map_err(|e| e.to_string())?;
            f.write_all(body.as_bytes())
                .and_then(|_| f.sync_all())
                .map_err(|e| e.to_string())?;
            return Ok(json!({"path":file}));
        }
        h.call(&payload)?
    };
    if answer.get("error").is_none()
        && !matches!(
            op,
            "init"
                | "confirm_read" | "response_show" | "response_open" | "response_decide" | "response_skip"
                | "shadow_read"
                | "archive_list" | "archive_replay" | "archive_liquidity" | "archive_readiness" | "archive_live" | "archive_paper" | "archive_compare" | "archive_plan" | "archive_parallel" | "archive_display" | "archive_open" | "archive_walk" | "archive_estimate"
                | "study_archive_log" | "study_read" | "study_page" | "study_journal" | "study_rehearse" | "study_scores" | "study_window" | "study_inbox" | "study_overview" | "space_coverage" | "space_chart" | "space_data" | "space_read" | "desk_read"
                | "bench_read"
                | "lab_read"
                | "lab_exit_read"
                | "lab_research_series"
                | "lab_research_read"
                | "budget_read"
                | "lab_flow"
                | "review"
                | "labels"
                | "compare"
                | "inspect"
                | "after"
                | "preflight"
        )
    {
        for (label, w) in app.webview_windows() {
            if label != window.label() {
                let _ = w.eval("window.traceRefresh?.()");
            }
        }
    }
    Ok(answer)
}
fn main() {
    let test = std::env::args().any(|s| s == "--self-test");
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(state) = app.try_state::<Mutex<Host>>() {
                let h = state.lock().unwrap();
                if h.test {
                    let _ = qa::record(&h, &json!({"second_launch":true,"core":h.child.id()}));
                }
            }
            let _ = show(app, false);
        }))
        .invoke_handler(tauri::generate_handler![relay])
        .setup(move |app| {
            // The plugin must have redirected a second launch before setup.
            if std::env::args().any(|s| s == "--probe-existing") {
                std::process::exit(41);
            }
            let qa = app.config().identifier == "local.trace.m2qa";
            let test = test || qa;
            let dir = if qa {
                std::env::current_exe()?
                    .ancestors()
                    .nth(4)
                    .unwrap()
                    .join(format!("qa-{}", std::process::id()))
                    .join("M2")
            } else if test {
                std::env::current_dir()?
                    .join(".work")
                    .join(format!("ui-{}", std::process::id()))
                    .join("M2")
            } else {
                app.path().app_data_dir()?.join("M2")
            };
            std::fs::create_dir_all(&dir)?;
            let mut child = Command::new(std::env::current_exe()?.with_file_name("trace-core"))
                .arg(&dir)
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .spawn()?;
            let out = BufReader::new(child.stdout.take().unwrap());
            let mut h = Host {
                feed: Default::default(),
                child,
                out,
                dir,
                test,
                samples: Default::default(),
                resume_test: false,
            };
            h.call(&json!({"op":"init","v":1}))?;
            app.manage(Mutex::new(h));
            let handle = app.handle();
            let menu = Menu::new(handle)?;
            let sub = Submenu::new(handle, "TRACE", true)?;
            sub.append(&tauri::menu::MenuItem::with_id(
                handle,
                "open",
                "Mở TRACE",
                true,
                Some("Cmd+O"),
            )?)?;
            sub.append(&PredefinedMenuItem::close_window(
                handle,
                Some("Đóng cửa sổ"),
            )?)?;
            sub.append(&tauri::menu::MenuItem::with_id(
                handle,
                "exit",
                "Thoát TRACE",
                true,
                Some("Cmd+Q"),
            )?)?;
            menu.append(&sub)?;
            menu.append(&Submenu::with_items(
                handle,
                "Sửa",
                true,
                &[
                    &PredefinedMenuItem::copy(handle, None)?,
                    &PredefinedMenuItem::paste(handle, None)?,
                    &PredefinedMenuItem::select_all(handle, None)?,
                ],
            )?)?;
            handle.set_menu(menu)?;
            let tray = Menu::with_items(
                handle,
                &[
                    &tauri::menu::MenuItem::with_id(
                        handle,
                        "restore",
                        "Mở TRACE",
                        true,
                        None::<&str>,
                    )?,
                    &tauri::menu::MenuItem::with_id(
                        handle,
                        "tray-exit",
                        "Thoát TRACE",
                        true,
                        None::<&str>,
                    )?,
                ],
            )?;
            tauri::tray::TrayIconBuilder::new()
                .icon(handle.default_window_icon().unwrap().clone())
                .menu(&tray)
                .build(handle)?;
            if !test {minutes::start(handle.clone());live::start(handle.clone())}
            show(handle, false)?;
            Ok(())
        })
        .on_menu_event(|app, event| match event.id().as_ref() {
            "exit" | "tray-exit" => app.exit(0),
            "open" | "restore" => {
                let _ = show(app, false);
            }
            _ => {}
        })
        .build(tauri::generate_context!())
        .expect("TRACE");
    app.run(|app, event| match event {
        RunEvent::ExitRequested {
            code: None, api, ..
        } if app.webview_windows().is_empty() => api.prevent_exit(),
        RunEvent::Reopen { .. } => {
            let _ = show(app, false);
        }
        RunEvent::Exit => {
            if let Some(state) = app.try_state::<Mutex<Host>>() {
                if let Ok(mut h) = state.lock() {
                    h.feed.stop();
                    let _ = h.call(&json!({"op":"quit","v":1}));
                    let status = h.child.wait();
                    if h.test {
                        let _ = qa::record(
                            &h,
                            &json!({"quit":status.is_ok_and(|v|v.success()),"core":h.child.id()}),
                        );
                    }
                }
            }
        }
        _ => {}
    });
}
