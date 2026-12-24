// One background reader for the whole app. Only the core can enumerate enabled symbols.
use super::*;
use std::{
    collections::HashMap,
    thread,
    time::{Duration, Instant},
};
use std::sync::atomic::{AtomicU64, Ordering};
// Share a slot cooldown between M1 and live connection setup. Healthy
// WebSockets continue receiving server pushes without new REST requests.
static QUOTE_PAUSE: [AtomicU64; 100] = [const { AtomicU64::new(0) };100];
pub(super) fn pause_quotes(slot:u64, seconds:u64) {
    if let Some(p)=QUOTE_PAUSE.get(slot as usize) {
        p.fetch_max(now_s().saturating_add(seconds),Ordering::Relaxed);
    }
}
pub(super) fn quote_paused(slot:u64)->bool {
    QUOTE_PAUSE.get(slot as usize).is_none_or(|p|p.load(Ordering::Relaxed)>now_s())
}
static UM_BACKOFF: AtomicU64 = AtomicU64::new(0);
static PROBE_AFTER: AtomicU64 = AtomicU64::new(0);
fn now_s() -> u64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_secs()
}
pub(super) fn core(app: &AppHandle, payload: Value) -> Option<Value> {
    let state = app.try_state::<Mutex<Host>>()?;
    let mut h = state.lock().ok()?;
    if h.test || h.feed.running() {
        return None;
    }
    h.call(&payload).ok()
}
struct VaultFeed(Child, BufReader<ChildStdout>);
impl Drop for VaultFeed {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}
impl VaultFeed {
    fn launch(slot: u64) -> Option<Self> {
        let mut child = Command::new(vault_path().ok()?.join("Contents/MacOS/TRACE-Vault"))
            .arg("--exness-m1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .ok()?;
        writeln!(child.stdin.as_mut()?, "{slot}").ok()?;
        let pipe = BufReader::new(child.stdout.take()?);
        let mut feed = Self(child, pipe);
        if feed.read()?["ready"] != true {
            return None;
        }
        Some(feed)
    }
    fn read(&mut self) -> Option<Value> {
        let mut line = String::new();
        self.1.read_line(&mut line).ok()?;
        serde_json::from_str(&line).ok()
    }
    fn page(&mut self, job: &Value) -> Option<Value> {
        writeln!(self.0.stdin.as_mut()?, "{job}").ok()?;
        self.read()
    }
}
fn stop_exness(app: &AppHandle, slot: u64, reason:&str) {
    if let Some(result) = core(app, json!({"v":1,"op":"minute_stop","apiSlot":slot,"reason":reason})) {
        for key in result["keys"].as_array().into_iter().flatten() {
            let e = json!({"key":key,"note":"Đã dừng Exness. Kiểm tra TRACE-Vault trước khi bật lại.","stopped":true});
            for w in app.webview_windows().values() {
                let _ = w.eval(format!("window.traceMinutes?.({e})"));
            }
        }
    }
}
pub fn start(app: AppHandle) {
    let local=app.clone();
    thread::spawn(move || {
        let mut delay=2;
        loop {
            thread::sleep(Duration::from_secs(delay));
            delay=15;
            let Some(list)=core(&local,json!({"v":1,"op":"adaptive_jobs"})) else{continue};
            for job in list["jobs"].as_array().into_iter().flatten(){
                let mut update=core(&local,json!({"v":1,"op":"adaptive_step","key":job["key"],"scope":job["scope"]}))
                    .unwrap_or_else(||json!({"error":true}));
                if update["ready"]==false {delay=0;}
                update["key"]=job["key"].clone();
                update["scope"]=job["scope"].clone();
                for w in local.webview_windows().values(){
                    let _=w.eval(format!("window.traceResearch?.({update})"));
                }
                // Yield between pages, so the price feeds and UI keep priority.
                thread::sleep(Duration::from_millis(100));
            }
        }
    });
    for product in ["exness","spot","futures"] {
        start_reader(app.clone(), product);
    }
}
// Cache only one verified BTCUSDT perpetual month, in RAM. Recheck the
// authorized source and revision through minute_jobs before each 1k page.
fn from_month(cache: &(u64, Vec<Value>), start: u64) -> Option<Value> {
    if start < cache.0 {return None}
    let rows=&cache.1;
    let offset=rows.partition_point(|r| r[0].as_u64().unwrap_or(0)<start);
    (offset<rows.len()).then(||Value::Array(rows[offset..rows.len().min(offset+1000)].to_vec()))
}
fn start_reader(app: AppHandle, product: &'static str) {
    let exness=product=="exness";
    thread::spawn(move || {
        let Ok(exe) = std::env::current_exe() else {
            return;
        };
        let (tx, rx) = std::sync::mpsc::sync_channel::<Value>(16);
        let local_app = app.clone();
        thread::spawn(move || {
            for job in rx {
                let ok = advisor::request(&local_app, &job, true).is_ok();
                let status = if ok {
                    "Đã lưu giả thuyết local để thử trên nến mới."
                } else {
                    "Chưa có đề xuất local hợp lệ. Tiếp tục phân tích tại máy."
                };
                let event = json!({"key":job["key"],"note":status});
                for w in local_app.webview_windows().values() {
                    let _ = w.eval(format!("window.traceMinutes?.({event})"));
                }
            }
        });
        let mut vaults = HashMap::<u64, VaultFeed>::new();
        let mut paused=HashMap::<u64,(Instant,u64)>::new();
        let mut month=(0, Vec::<Value>::new());
        let mut blocked = HashMap::<String, Instant>::new();
        let mut delay = 2;
        loop {
            thread::sleep(Duration::from_secs(delay));
            delay = 3;
            let Some(list) = core(&app, json!({"v":1,"op":"minute_jobs"})) else {
                continue;
            };
            let Some(jobs) = list["jobs"].as_array() else {
                continue;
            };
            if exness && list["exEnabled"] != true {
                vaults.clear();
                continue;
            }
            vaults.retain(|slot, _| {
                list["exSlots"]
                    .as_array()
                    .is_some_and(|a| a.iter().any(|v| v.as_u64() == Some(*slot)))
            });
            for job in jobs {
                let slot = job["apiSlot"].as_u64().unwrap_or(0);
                if exness && paused.get(&slot).is_some_and(|(at,s)|at.elapsed().as_secs()<*s){continue;}
                if job["end"].is_u64() != exness || (!exness && job["product"]!=product) {
                    continue;
                }
                let Some(symbol) = job["symbol"].as_str() else {
                    continue;
                };
                let (key, flag) = match job["product"].as_str() {
                    Some("forex" | "metal") => (format!("ex-{slot}-{symbol}"), ""),
                    Some("spot") => (format!("spot-{symbol}"), "--minutes"),
                    Some("futures") => (format!("futures-{symbol}"), "--minutes-um"),
                    _ => continue,
                };
                let Some(start) = job["start"].as_u64() else {
                    continue;
                };
                let key=if job["download"].is_string(){format!("archive-{key}")}else{key};
                if blocked
                    .get(&key)
                    .is_some_and(|at| at.elapsed() < Duration::from_secs(60))
                {
                    continue;
                }
                // Recheck after awaiting earlier symbols. Closed or disabled tabs expire immediately.
                if !core(&app, json!({"v":1,"op":"minute_jobs"}))
                    .is_some_and(|v| v["jobs"].as_array().is_some_and(|a| a.contains(job)))
                {
                    break;
                }
                if flag=="--minutes-um" && UM_BACKOFF.load(Ordering::Relaxed)>now_s() {continue;}
                let archive=job["download"].is_string();
                // If the live request already timed out, don't send a second
                // REST request for today's incomplete UTC file on the same host.
                if archive && flag=="--minutes-um" && symbol=="BTCUSDT"
                    && blocked.contains_key("futures-BTCUSDT")
                    && std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
                        .is_ok_and(|now|start/86400>=now.as_secs()/86400) {
                    continue;
                }
                let mut through = Value::Null;
                let monthly=archive && flag=="--minutes-um" && symbol=="BTCUSDT";
                let page = if let Some(page)=monthly.then(||from_month(&month,start)).flatten() {
                    page
                } else if job["cached"] == true {
                    json!([])
                } else if exness {
                    if let std::collections::hash_map::Entry::Vacant(entry) = vaults.entry(slot) {
                        if let Some(feed) = VaultFeed::launch(slot) {
                            entry.insert(feed);
                        }
                    }
                    let Some(feed) = vaults.get_mut(&slot) else {
                        stop_exness(&app, slot,"launch");
                        break;
                    };
                    if !core(&app, json!({"v":1,"op":"minute_jobs"}))
                        .is_some_and(|v| v["jobs"].as_array().is_some_and(|a| a.contains(job)))
                    {
                        break;
                    }
                    let Some(mut response) = feed.page(job) else {
                        vaults.remove(&slot);
                        stop_exness(&app, slot,"channel");
                        break;
                    };
                    if let Some(reason)=response["stopped"].as_str(){
                        vaults.remove(&slot);
                        stop_exness(&app,slot,reason);
                        break
                    }
                    if let Some(wait)=response["retry"].as_u64(){
                        let seconds=wait.max(60);
                        paused.insert(slot,(Instant::now(),seconds));
                        pause_quotes(slot, seconds);
                        let attempt=response["attempt"].as_u64().filter(|n|(1..=3).contains(n))
                            .map(|n|format!(" (lần {n}/3)")).unwrap_or_default();
                        let issue=match response["issue"].as_str(){
                            Some("limit")=>"Exness đang giới hạn lượt đọc",
                            Some("server")=>"Máy chủ Exness tạm gián đoạn",
                            _=>"Kết nối Exness gián đoạn",
                        };
                        for tab in list["sources"].as_array().into_iter().flatten().filter(|t|
                            matches!(t["product"].as_str(),Some("metal"|"forex")) && t["apiSlot"]==slot) {
                            let event=json!({"key":tab["key"],"note":format!("{issue}. Thử lại sau ít nhất {seconds} giây{attempt}.")});
                            for w in app.webview_windows().values(){
                                let _=w.eval(format!("window.traceMinutes?.({event})"));
                            }
                        }
                        continue;
                    }
                    if response["archiveError"].is_string(){
                        let _=core(&app,json!({"v":1,"op":"minute_page","job":job,"archiveError":"range"}));
                        for w in app.webview_windows().values(){let _=w.eval("window.traceDownloadRefresh?.()");}
                        break;
                    }
                    through = response["end"].take();
                    response["bars"].take()
                } else {
                    let result = Command::new(exe.with_file_name("trace-feed"))
                        .args([if !archive {flag} else if job["roll"]==true {"--daily-um"} else if flag=="--minutes-um" {"--history-um"} else {"--history-spot"}, symbol, &start.to_string()])
                        .output();
                    let mut data=result
                        .ok()
                        .filter(|r| r.status.success())
                        .and_then(|r| serde_json::from_slice::<Value>(&r.stdout).ok())
                        .unwrap_or(Value::Null);
                    if monthly && data["monthly"].is_array(){
                        if let Value::Array(rows)=data["monthly"].take(){month=(start,rows);}
                        from_month(&month,start).unwrap_or(Value::Null)
                    } else {data}
                };
                let retry = page["retry"].as_u64();
                if flag=="--minutes-um" {
                    if let Some(wait)=retry {
                        UM_BACKOFF.fetch_max(now_s().saturating_add(wait.max(60)), Ordering::Relaxed);
                    }
                }
                let result = if page.is_array() {
                    core(
                        &app,
                        json!({"v":1,"op":"minute_page","job":job,"bars":page,"through":through}),
                    )
                } else {
                    None
                };
                let ok = result.as_ref().is_some_and(|v| v["stored"] == true);
                if archive && !ok && page.is_array(){
                    let _=core(&app,json!({"v":1,"op":"minute_page","job":job,"archiveError":"disk"}));
                    for w in app.webview_windows().values(){let _=w.eval("window.traceDownloadRefresh?.()");}
                    break;
                }
                if exness && !ok {
                    if core(&app, json!({"v":1,"op":"minute_jobs"}))
                        .is_some_and(|v| v["jobs"].as_array().is_some_and(|a| a.contains(job)))
                    {
                        vaults.remove(&slot);
                        stop_exness(&app, slot,"store");
                    }
                    break;
                }
                let note = if ok {
                    blocked.remove(&key);
                    ""
                } else {
                    blocked.insert(key.clone(), Instant::now());
                    if retry.is_some() {
                        "Binance đang giới hạn lượt tải."
                    } else if page["pendingDaily"] == true {
                        "Chờ Binance công bố tệp ngày UTC đã kết thúc."
                    } else if page["network"] == "dns" {
                        "Không phân giải được tên miền sàn. Sẽ thử lại."
                    } else if page["network"] == "offline" {
                        "Máy chưa có kết nối Internet. Sẽ thử lại."
                    } else if page["network"] == "tls" {
                        "Chưa xác minh được kết nối bảo mật tới sàn."
                    } else if page["http"] == 403 || page["http"] == 451 {
                        "Sàn từ chối truy cập. Kiểm tra điều kiện sử dụng của sàn."
                    } else if page["timeout"] == true {
                        if archive {"Lịch sử hết thời gian chờ. Sẽ thử lại."}
                        else {"M1 trực tiếp hết thời gian chờ. Sẽ thử lại."}
                    } else if page.is_array() {
                        "Chưa thể nối nến. Kiểm tra khoảng thiếu và hạn mức kho."
                    } else {
                        "Chưa tải được nến. Kiểm tra mã và kết nối."
                    }
                };
                let mut targets = result
                    .as_ref()
                    .and_then(|v| v["targets"].as_array())
                    .cloned()
                    .unwrap_or_default();
                if targets.is_empty() {
                    if let Some(space) = core(&app, json!({"v":1,"op":"minute_jobs"})) {
                        for t in space["sources"]
                            .as_array()
                            .into_iter()
                            .flatten()
                            .filter(|t| {
                                t["online"] == true
                                    && t["product"] == job["product"]
                                    && t["symbol"] == job["symbol"]
                                    && (!exness || t["apiSlot"].as_u64().unwrap_or(1) == slot)
                            })
                        {
                            targets.push(json!({"key":t["key"]}));
                        }
                    }
                }
                for target in targets {
                    let mut status = note;
                    if target["researchError"]==true {
                        for w in app.webview_windows().values(){
                            let event=json!({"key":target["key"],"error":true});
                            let _=w.eval(format!("window.traceResearch?.({event})"));
                        }
                    }
                    if target["consult"]==true && tx.try_send(json!({"key":target["key"],"end":result.as_ref().map(|v|&v["end"])})).is_err(){
                        status="Hàng đợi Ollama đầy, bỏ qua mốc này.";
                    }
                    let event =
                        json!({"key":target["key"],"note":status,"archive":archive,"rolling":job["roll"],"alerts":target["alerts"],"download":target["download"]});
                    for w in app.webview_windows().values() {
                        let _ = w.eval(format!("window.traceMinutes?.({event})"));
                    }
                }
                if let Some(wait) = retry {
                    delay = wait.max(60);
                    break;
                }
                if archive && ok {delay=if monthly{0}else{1};}
                thread::sleep(Duration::from_millis(250))
            }
        }
    });
}

// Ephemeral check only. The webview cannot supply a URL, a key or an arbitrary backfill.
pub fn probe(app: &AppHandle, payload: &Value) -> Result<Value, String> {
    let futures=payload["product"]=="futures";
    let space=core(app, json!({"v":1,"op":"space_read","gen":payload["gen"]})).ok_or("Dừng phiên dữ liệu khác trước khi thử")?;
    if let Some(error)=space["error"].as_str(){return Err(error.to_owned());}
    if futures {
        if !space["space"]["tabs"].as_array().is_some_and(|tabs|tabs.iter().any(|t|
            t["product"]=="futures" && t["symbol"]=="BTCUSDT" && t["online"]==true)) {
            return Err("Chỉ thử trên tab Futures BTCUSDT đang đồng bộ.".into());
        }
        let now=now_s();
        let after=PROBE_AFTER.load(Ordering::Relaxed);
        if now<UM_BACKOFF.load(Ordering::Relaxed) || now<after || PROBE_AFTER.compare_exchange(
            after,now+60,Ordering::Relaxed,Ordering::Relaxed).is_err(){
            return Err("Đang nghỉ giữa hai lần kiểm tra. Hãy chờ lượt tiếp theo.".into());
        }
    }
    let end = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| "Sai giờ")?
        .as_secs()
        .saturating_sub(3)
        / 60
        * 60;
    let start = end - 300;
    let exe = std::env::current_exe().map_err(|_| "Thiếu ứng dụng")?;
    let output = Command::new(exe.with_file_name("trace-feed"))
        .args([if futures {"--probe-um"}else{"--minutes"}, "BTCUSDT", &start.to_string()])
        .output()
        .map_err(|_| "Không mở được nguồn")?;
    let raw: Value = serde_json::from_slice(&output.stdout)
        .map_err(|_| "Chưa tải được nến Binance. Kiểm tra kết nối.")?;
    if raw["timeout"]==true { return Err("Hết thời gian chờ phản hồi HTTPS từ sàn. Dữ liệu đã lưu vẫn còn.".into()); }
    if raw["network"]=="dns" { return Err("Chưa phân giải được tên miền sàn.".into()); }
    if raw["network"]=="tls" { return Err("Không xác minh được kết nối bảo mật.".into()); }
    if raw["network"]=="offline" { return Err("Máy đang ngoại tuyến.".into()); }
    if raw["http"]==403 || raw["http"]==451 {return Err("Binance từ chối truy cập. Kiểm tra điều kiện sử dụng của sàn.".into());}
    if let Some(wait)=raw["retry"].as_u64() {
        if futures {UM_BACKOFF.fetch_max(now_s().saturating_add(wait.max(60)),Ordering::Relaxed);}
        return Err("Binance đang giới hạn lượt tải. Dừng thử.".into());
    }
    if futures && raw["restCode"].is_i64() {
        let cause=match raw["restCode"].as_i64() {
            Some(-1001)=>"HTTPS hết thời gian chờ",
            Some(-1003|-1006)=>"Không phân giải được tên miền HTTPS",
            _=>"Kết nối HTTPS bị gián đoạn",
        };
        let ticker=raw["ticker/24hr"]["lastPrice"].as_f64().filter(|p|*p>0.);
        let mark=raw["premiumIndex"]["markPrice"].as_f64().filter(|p|*p>0.);
        if ticker.is_none() && mark.is_none(){
            return Err(format!("{cause}. WebSocket cũng chưa trả báo giá. Giữ nguyên lịch sử."));
        }
        return Ok(json!({"bars":0,"ws":true,"cause":cause,"ticker":ticker,"mark":mark}));
    }
    let bars = raw
        .as_array()
        .filter(|v| v.len() >= 5)
        .ok_or("Thiếu nến Binance")?;
    for (i, b) in bars.iter().take(5).enumerate() {
        if b[0] != start + i as u64 * 60
            || !b.as_array().is_some_and(|a| {
                a.len() == 7 && a[1..5].iter().all(|x| x.as_f64().is_some_and(|p| p > 0.))
            })
        {
            return Err("Nến không liên tục hoặc sai giá".into());
        }
    }
    Ok(json!({"start":start,"end":end,"bars":5,"close":bars[4][4]}))
}

// The native helper owns credentials. Only fixed operations and one symbol cross IPC.
pub fn info(p: &Value) -> Result<Value, String> {
    let kind = p["kind"].as_str().ok_or("Thiếu tác vụ")?;
    let product = p["product"].as_str().ok_or("Thiếu sản phẩm")?;
    if !matches!(product, "spot" | "futures" | "metal" | "forex")
        || !matches!(
            kind,
            "catalog" | "fees" | "estimate" | "costs" | "spread" | "profiles" | "addProfile"
        )
        || (matches!(kind, "costs" | "spread") && !matches!(product, "metal" | "forex"))
    {
        return Err("Không hỗ trợ".into());
    }
    let symbol = p["symbol"].as_str().unwrap_or("");
    let slot = p["apiSlot"]
        .as_u64()
        .filter(|n| *n <= 99)
        .ok_or("Chọn hồ sơ API")?;
    if slot == 0
        && !(kind == "profiles"
            || (matches!(product, "spot" | "futures") && matches!(kind, "catalog" | "estimate")))
    {
        return Err("Cần chọn API tài khoản".into());
    }
    if !matches!(kind, "catalog" | "profiles" | "addProfile")
        && (!(5..=22).contains(&symbol.len())
            || !symbol
                .bytes()
                .all(|c| c.is_ascii_uppercase() || c.is_ascii_digit()))
    {
        return Err("Chọn mã trước".into());
    }
    let mut child = Command::new(vault_path()?.join("Contents/MacOS/TRACE-Vault"))
        .arg(match kind {
            "profiles" => "--profiles",
            "addProfile" => "--add-profile",
            _ => "--market-info",
        })
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "Không mở được TRACE-Vault")?;
    writeln!(
        child.stdin.take().ok_or("Lỗi đầu vào")?,
        "{}",
        json!({"kind":kind,"product":product,"symbol":symbol,"apiSlot":slot})
    )
    .map_err(|_| "Không gửi được yêu cầu")?;
    let out = child.wait_with_output().map_err(|_| "Thiếu phản hồi")?;
    if !out.status.success() || out.stdout.len() > 500000 {
        return Err("Không nhận được dữ liệu sàn".into());
    }
    serde_json::from_slice(&out.stdout).map_err(|_| "Không nhận được dữ liệu hợp lệ".into())
}

// Only the foreground, enabled Binance instrument. Throttle across redraws,
// account copies and re-opening a tab, including venue Retry-After responses.
pub fn pulse(app: &AppHandle, payload: &Value) -> Result<Value, String> {
    static LIMIT: Mutex<Option<(Instant, String, Value)>> = Mutex::new(None);
    let mut last = LIMIT.try_lock().map_err(|_| "Bảng giá đang cập nhật")?;
    // space_read must carry the current UI generation. A stale response is
    // an explicit error, never evidence that the selected feed is disabled.
    let data = core(app, json!({"v":1,"op":"space_read","gen":payload["gen"]}))
        .ok_or("Nguồn tạm dừng")?;
    if let Some(error) = data["error"].as_str() {
        return Err(error.to_owned());
    }
    let space = &data["space"];
    let tab = space["tabs"].as_array().into_iter().flatten().find(|t| {
        t["online"] == true && t["key"] == space["active"] && t["key"] == payload["key"]
            && matches!(t["product"].as_str(), Some("spot" | "futures"))
    }).ok_or("Chưa bật cặp Binance")?;
    let product = tab["product"].as_str().ok_or("Thiếu sản phẩm")?;
    if product=="futures" && UM_BACKOFF.load(Ordering::Relaxed)>now_s() {
        return Err("Binance yêu cầu chờ trước khi cập nhật.".into());
    }
    let symbol = tab["symbol"].as_str().ok_or("Thiếu mã")?;
    let id = format!("{product}-{symbol}");
    if let Some((at, name, value)) = last.as_ref() {
        let elapsed = at.elapsed().as_secs();
        if elapsed < value["retry"].as_u64().unwrap_or(0) {
            return Err("Sàn giới hạn lượt đọc, đang chờ".into());
        }
        if elapsed < 10 && name == &id {
            return Ok(value.clone());
        }
        if elapsed < 2 {
            return Err("Đang đổi cặp".into());
        }
    }
    let exe = std::env::current_exe().map_err(|_| "Thiếu ứng dụng")?;
    let output = Command::new(exe.with_file_name("trace-feed"))
        .args(["--pulse", product, symbol]).output().map_err(|_| "Chưa mở được bảng giá")?;
    if !output.status.success() || output.stdout.len() > 170_000 {
        return Err("Không có bảng giá".into());
    }
    let value: Value = serde_json::from_slice(&output.stdout).map_err(|_| "Sai bảng giá")?;
    if value["symbol"] != symbol || value["product"] != product {
        return Err("Sai mã bảng giá".into());
    }
    if product=="futures" {
        if let Some(wait)=value["retry"].as_u64() {
            UM_BACKOFF.fetch_max(now_s().saturating_add(wait.max(60)),Ordering::Relaxed);
        }
    }
    *last = Some((Instant::now(), id, value.clone()));
    Ok(value)
}
