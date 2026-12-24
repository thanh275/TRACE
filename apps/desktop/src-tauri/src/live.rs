// Native Exness quotes. Only the core selects enabled account slots.
// The WebView never handles signed requests or the raw server envelope.
use super::*;
use std::{
    collections::{HashMap, HashSet},
    thread,
    time::{Duration, Instant},
};

#[derive(Clone, Eq, PartialEq, Hash)]
struct Source {
    product: String,
    symbol: String,
    slot: u64,
}
impl Source {
    fn read(t: &Value) -> Option<Self> {
        let product = t["product"].as_str()?;
        let symbol = t["symbol"].as_str()?;
        let slot = t["apiSlot"].as_u64()?;
        (t["online"] == true
            && matches!(product, "metal" | "forex")
            && (1..=99).contains(&slot)
            && symbol.len() == 6
            && symbol.bytes().all(|b| b.is_ascii_uppercase()))
        .then(|| Self {
            product: product.into(),
            symbol: symbol.into(),
            slot,
        })
    }
    fn message(&self) -> Value {
        json!({"slot":self.slot,"symbol":self.symbol,"product":self.product})
    }
}
fn notify(app: &AppHandle, event: Value) {
    for w in app.webview_windows().values() {
        let _ = w.eval(format!("window.traceLive?.({event})"));
    }
}
struct Stream {
    child: Option<Child>,
    retry: Option<Instant>,
    delay: u64,
    since: Instant,
    failures: u8,
}
impl Drop for Stream {
    fn drop(&mut self) {
        if let Some(child) = self.child.as_mut() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}
fn spawn(app: AppHandle, source: &Source, vault: &std::path::Path) -> Option<Child> {
    let mut child = Command::new(vault.join("Contents/MacOS/TRACE-Vault"))
        .arg("--exness-live")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let mut event = source.message();
    if writeln!(child.stdin.take()?, "{event}").is_err() {
        let _ = child.kill();
        let _ = child.wait();
        return None;
    }
    let out = child.stdout.take()?;
    thread::spawn(move || {
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            if line.len() > 256 {
                break;
            }
            let Ok(row) = serde_json::from_str::<Value>(&line) else {
                break;
            };
            let (Some(bid), Some(ask), Some(at)) =
                (row["bid"].as_f64(), row["ask"].as_f64(), row["at"].as_u64())
            else {
                continue;
            };
            if bid > 0. && ask >= bid {
                event["bid"] = json!(bid);
                event["ask"] = json!(ask);
                event["at"] = json!(at);
                notify(&app, event.clone());
            }
        }
    });
    Some(child)
}
pub fn start(app: AppHandle) {
    thread::spawn(move || {
        let mut streams = HashMap::<Source, Stream>::new();
        loop {
            thread::sleep(Duration::from_secs(1));
            let Some(list) = minutes::core(&app, json!({"v":1,"op":"minute_jobs"})) else {
                streams.clear();
                continue;
            };
            let sources: HashSet<_> = list["sources"]
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(Source::read)
                .collect();
            streams.retain(|key, _| sources.contains(key));
            for source in sources {
                let now = Instant::now();
                let state = streams.entry(source.clone()).or_insert(Stream {
                    child: None,
                    retry: Some(now),
                    delay: 5,
                    since: now,
                    failures: 0,
                });
                if let Some(child) = state.child.as_mut() {
                    let Ok(Some(exit)) = child.try_wait() else {
                        continue;
                    };
                    state.child = None;
                    let mut event = source.message();
                    if state.since.elapsed().as_secs() > 60 {
                        state.failures = 0;
                        state.delay = 5
                    }
                    if exit.code() == Some(14) {
                        minutes::pause_quotes(source.slot, 300)
                    }
                    if exit.code() != Some(3) || state.failures >= 3 {
                        state.retry = None;
                        event["issue"] = json!(match exit.code() {
                            Some(5) => "Vault chưa mở được Keychain",
                            Some(6) => "Exness từ chối đăng ký báo giá",
                            Some(7) => "Exness chưa chấp nhận kết nối trực tiếp",
                            Some(8) => "Chưa xác minh máy chủ Exness",
                            Some(11) => "Exness · Xác thực báo giá thất bại (401)",
                            Some(12) => "Exness · Không có quyền nhận báo giá (403)",
                            Some(13) => "Exness · Không tìm thấy kênh báo giá (404)",
                            Some(14) => "Exness · Vượt giới hạn báo giá (429)",
                            Some(15) => "Exness · Yêu cầu báo giá không hợp lệ (400)",
                            Some(16) => "Exness trả HTTP 200 thay vì mở luồng giá",
                            Some(17) => "Exness yêu cầu chuyển địa chỉ · Đã dừng",
                            Some(4) => "Chưa xác nhận quyền nhận giá",
                            _ => "Đã ngắt báo giá Exness",
                        });
                    } else {
                        state.failures += 1;
                        state.retry = Some(now + Duration::from_secs(state.delay));
                        state.delay = (state.delay * 2).min(60);
                        event["issue"] = json!("Đang nối lại Exness");
                    }
                    notify(&app, event);
                }
                if state.retry.is_some_and(|at| now >= at) {
                    let pending = list["jobs"].as_array().is_some_and(|a| {
                        a.iter().any(|j| {
                            matches!(j["product"].as_str(), Some("metal" | "forex"))
                                && j["apiSlot"] == source.slot
                                && !j["download"].is_string()
                        })
                    });
                    if pending || minutes::quote_paused(source.slot) {
                        continue;
                    }
                    minutes::pause_quotes(source.slot, 5);
                    state.retry = None;
                    state.since = now;
                    state.child = vault_path()
                        .ok()
                        .filter(|p| p.join("Contents/Resources/live-v1").is_file())
                        .and_then(|p| spawn(app.clone(), &source, &p));
                    if state.child.is_none() {
                        let mut event = source.message();
                        event["issue"] = json!("Cần Vault hỗ trợ giá trực tiếp");
                        notify(&app, event);
                    }
                }
            }
        }
    });
}
