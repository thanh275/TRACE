mod study;
mod workspace;
mod history_sync;
mod allowance;
mod benchmark;
mod confirmation;
mod reaction;
mod exits;
mod desk;
mod lab;
#[cfg(test)]
mod paper_recovery;
mod storage;
mod shadow;
use serde_json::{json, Value as V};
use std::io::{self, BufRead, Write};
use std::path::PathBuf;
use storage::Store;
use trace_domain::{market_mask, Res, Tape, BTC_IDS, INTERVALS, TAPE_IDS};
fn pref_key(id: &str, seconds: u64) -> String {
    if seconds == 1 {
        format!("prefs-{id}")
    } else {
        format!("prefs-{id}-{seconds}")
    }
}
fn healthy() -> V {
    json!({"reason":"","rank":0,"ack":false,"log":[]})
}
struct App {
    reaction: Option<reaction::Timer>,
    health: V,
    store: Store,
    tape: Option<Tape>,
    generation: u64,
    at: u64,
    basis: String,
    seconds: u64,
    quota: u64,
    notice: String,
}
impl App {
    fn start(store: Store) -> Res<Self> {
        let notes = store.recover()?;
        let state = store.get("session")?;
        let mut app = Self {
            reaction: None,
            health: healthy(),
            seconds: 1,
            quota: store.get("quota")?.as_u64().unwrap_or(1_000_000_000_000),
            store,
            tape: None,
            generation: 0,
            at: 0,
            basis: "mid".into(),
            notice: String::new(),
        };
        if state["dirty"] == true {
            if let Some(id) = state["id"].as_str() {
                match app.open(id, true) {
                    Ok(()) => {
                        app.at = state["at"]
                            .as_u64()
                            .unwrap_or(0)
                            .min(app.tape.as_ref().unwrap().duration);
                        app.notice = format!(
                            "Đã phục hồi phiên {id} · tạm dừng tại {} ms. Đã đối chiếu nhật ký. {}",
                            app.at, app.notice
                        )
                    }
                    Err(e) => {
                        app.notice = e;
                    }
                }
            }
        }
        if !notes.is_empty() {
            app.notice = format!("{} {}", app.notice, notes).trim().to_owned()
        }
        Ok(app)
    }
    fn id(&self) -> &str {
        self.tape.as_ref().map(|t| t.id.as_str()).unwrap_or("")
    }
    fn checkpoint(&self, dirty: bool) -> Res<()> {
        self.store.put(
            "session",
            &json!({"id":self.tape.as_ref().map(|t|&t.id),"at":self.at,"dirty":dirty}),
        )
    }
    fn open(&mut self, id: &str, restore: bool) -> Res<()> {
        let mut t = Tape::load(id)?;
        let note = self.store.attach(&mut t, self.quota, self.id(), restore)?;
        let prefs = self.store.get(&format!("price-{}", t.symbol))?;
        let seconds = if t.multi_interval() {
            self.store
                .get(&format!("interval-{}", t.symbol))?
                .as_u64()
                .filter(|n| INTERVALS.contains(n))
                .unwrap_or(1)
        } else {
            1
        };
        let basis = prefs.as_str().unwrap_or("mid").to_owned();
        if !restore {
            self.store.transaction(|| {
                self.store
                    .put("session", &json!({"id":id,"at":0,"dirty":true}))?;
                if let Some(mask) = market_mask(id) {
                    self.store.put("channels-BTCUSDT", &json!(mask))?;
                }
                Ok(())
            })?;
            storage::cut("after_open")?;
        }
        self.seconds = seconds;
        self.basis = basis;
        self.generation += 1;
        self.at = 0;
        self.tape = Some(t);
        self.health = healthy();
        self.notice = note;
        Ok(())
    }
    fn reply(&mut self, r: V) -> Res<V> {
        if r["v"] != 1 {
            return Err("Không khớp giao thức".into());
        }
        let op = r["op"].as_str().ok_or("request")?;
        if matches!(op,"adaptive_jobs"|"adaptive_step"){return self.adaptive_step(&r)}
        if op=="study_probe" {return study::probe(&r)}
        if matches!(op,"chat_ticket"|"chat_snapshot"|"study_snapshot"|"study_ticket"|"study_propose"){return self.study(&r)}
        if matches!(op,"minute_jobs"|"minute_page"|"minute_stop"){return self.space(&r)}
        if op=="budget_receipt" {return self.settle(&r)}
        if op != "init" && op != "quit" && r["gen"] != self.generation {
            return Err("Phiên đã thay đổi, hãy đồng bộ lại.".into());
        }
        let target = r["id"].as_str().unwrap_or("");
        match op {
            "init" => {}
            "study_overview" => return self.overview(),
            "study_inbox" => return self.inbox(&r),
            "study_rehearse" | "study_scores" | "study_window" | "study_journal" | "study_archive_log" | "study_read" | "study_page" | "study_picks" | "study_manual" => return self.study(&r),
            "space_coverage" | "space_chart" | "space_data" | "space_read" | "space" => return self.space(&r),
            "budget_read" | "budget_save" => return self.settings(&r,op=="budget_save"),
            "preflight" => {
                let result = trace_domain::preflight::review(&r["answers"])?;
                return Ok(json!({"gen":self.generation,"result":result}));
            }
            "open" => self.open(target, false)?,
            "interval" => {
                let t = self.tape.as_ref().ok_or("Chưa chọn phiên")?;
                let n = r["seconds"].as_u64().ok_or("Thiếu độ dài nến")?;
                if !t.multi_interval() || !INTERVALS.contains(&n) {
                    return Err("Không hỗ trợ độ dài nến này".into());
                }
                if self.seconds != n {
                    self.store
                        .put(&format!("interval-{}", t.symbol), &json!(n))?;
                    self.seconds = n;
                    self.generation += 1;
                }
            }
            "incident" => {
                if self.id().is_empty() {
                    return Err("Chưa có phiên".into());
                }
                let rank = r["rank"].as_i64().ok_or("Thiếu sự cố")?;
                let old = self.health["rank"].as_i64().unwrap();
                if rank == -1 {
                    self.health["ack"] = json!(true);
                } else if !(0..=3).contains(&rank) {
                    return Err("Sai mức".into());
                } else if rank > old || rank == 0 && old != 0 {
                    let label = ["Đã phục hồi", "Nguồn chậm", "Sai mã", "Mất luồng"][rank as usize];
                    let log = self.health["log"].as_array_mut().unwrap();
                    log.insert(0, json!(format!("{} ms · {}", self.at, label)));
                    log.truncate(100);
                    self.health["ack"] = json!(false);
                    self.health["rank"] = json!(rank);
                    self.health["reason"] = json!(if rank > 0 { label } else { "" });
                }
            }
            "remove_pair" | "home" => {
                if op == "remove_pair" {
                    if self.id().is_empty() || r["confirm"] != true {
                        return Err("Cần xác nhận gỡ".into());
                    }
                    let ids: &[&str] = if BTC_IDS.contains(&self.id()) {
                        &BTC_IDS
                    } else {
                        &["L", "Q"]
                    };
                    self.store.remove_group(ids, true, self.id())?;
                } else {
                    self.checkpoint(false)?;
                }
                self.health = healthy();
                self.tape = None;
                self.at = 0;
                self.notice.clear();
                self.generation += 1;
            }
            "view" => {
                let t = self.tape.as_ref().ok_or("Chưa chọn mẫu")?;
                let at = r["at"].as_u64().ok_or("mốc")?;
                let basis = r["basis"].as_str().ok_or("giá")?;
                if self.health["rank"].as_u64().unwrap_or(0) >= 2 && at > self.at {
                    return Err("Đã khóa phát tiến do sự cố mô phỏng".into());
                }
                let frame = t.candles(at, basis, self.seconds)?;
                self.shadow_advance(t,at)?;
                let save = || {
                    self.store
                        .put("session", &json!({"id":t.id,"at":at,"dirty":true}))
                };
                if self.basis != basis && frame["basis"] != "last" && frame["basis"] != "depth" {
                    self.store.transaction(|| {
                        self.store
                            .put(&format!("price-{}", t.symbol), &json!(basis))?;
                        storage::cut("during_price")?;
                        save()
                    })?;
                    self.basis = basis.into();
                } else {
                    save()?
                }
                storage::cut("after_checkpoint")?;
                let alerts=self.desk_notices(t,at,&frame)?;
                self.at = at;
                return Ok(json!({"gen":self.generation,"frame":frame,"notices":alerts}));
            }
            "after" => {
                let t = self.tape.as_ref().ok_or("no session")?;
                let rows: Vec<_> = t
                    .events
                    .iter()
                    .filter(|e| e["known"].as_u64().unwrap() > self.at)
                    .take(10)
                    .collect();
                return Ok(json!({"gen":self.generation,"after":rows}));
            }
            "lab_research_series" | "lab_research_read" | "lab_research_lock" | "lab_exit_read" | "lab_exit_lock" => return self.exit_study(op, &r),
            "lab_read" | "lab_ticket" | "lab_flow" | "lab_budget" | "lab_create" | "lab_action" => return self.lab(op, &r),
            "archive_list"|"archive_pin"|"archive_begin"|"archive_delete"|"archive_replay"|"archive_liquidity"|"archive_readiness"|"archive_live" | "archive_paper" | "archive_compare" | "archive_plan"|"archive_rules"|"archive_parallel" | "archive_display" | "archive_open" | "archive_walk" | "archive_estimate"|"archive_lock"=>{
                if self.tape.is_some(){return Err("Đóng mẫu trước khi mở lịch sử Binance".into())}
                return self.store.archive(&r,self.quota)
            }
            "desk_read" | "desk_alerts" | "desk_topics" | "desk_note" | "desk_forget" | "desk_save" | "desk_restore" | "desk_drop" => return self.desk(op,&r),
            "shadow_read" | "shadow_start" | "shadow_pause" => return self.shadow_panel(op,&r),
            "response_show"|"response_open"|"response_decide"|"response_skip"=>return self.response(op,&r),
            "confirm_read" | "confirm_lock" | "confirm_open" | "confirm_cancel" => return self.confirmation(op, &r),
            "bench_read" | "bench_set" | "bench_run" => return self.benchmark(op, &r),
            "review" => {
                use trace_domain::evaluation::research::{snapshot, VERSION};
                let t = self.tape.as_ref().ok_or("Chưa chọn phiên")?;
                let h = r["horizon"].as_u64().ok_or("Thiếu thời hạn")?;
                let rule = r["method"].as_str().ok_or("Thiếu quy tắc")?;
                let issue = r["issue"].as_u64().ok_or("Thiếu mốc gốc")?;
                if r["at"] != self.at
                    || r["id"] != t.id
                    || issue == 0
                    || issue > self.at
                    || !issue.is_multiple_of(1000)
                {
                    return Err("Mốc đối chiếu không còn hợp lệ.".into());
                }
                let data = snapshot(t, self.at, h, rule)?;
                let row = &data["rows"][(issue / 1000 - 1) as usize];
                let key = format!("review-{}-{VERSION}-{h}-{rule}-{issue}", t.id);
                let first = self.store.record_review(&key, row)?;
                return Ok(json!({"gen":self.generation,"review":data,
                    "announce":first && row["comparison"]=="conflict","issue_ms":issue}));
            }
            "labels" | "set_path" => {
                let t = self.tape.as_ref().ok_or("Chưa chọn phiên")?;
                if r["at"] != self.at || r["id"] != self.id() {
                    return Err("Mốc xem đã thay đổi. Mở lại bảng đối chiếu.".into());
                }
                let key = "research-horizon-BTCUSDT";
                let h = if r["horizon"].is_null() {
                    self.store.get(key)?.as_u64().unwrap_or(5)
                } else {
                    r["horizon"].as_u64().ok_or("Thời hạn không hợp lệ")?
                };
                use trace_domain::evaluation::labels::{with_personal, Personal};
                let path_key = format!("research-path-{}-{h}", t.symbol);
                let change = op == "set_path";
                let saved = self.store.get(&path_key)?;
                let personal = if change {
                    if r["horizon"].is_null()
                        || r.get("personal").is_none()
                        || r.get("previous") != Some(&saved)
                    {
                        return Err("Cấu hình đã thay đổi. Mở lại bảng M4 trước khi lưu.".into());
                    }
                    Personal::parse(&r["personal"])?
                } else {
                    Personal::parse(&saved)?
                };
                let result = with_personal(t, self.at, h, personal)?;
                if change {
                    self.store.put(&path_key, &result["personal"])?;
                } else if !r["horizon"].is_null() {
                    self.store.put(key, &json!(h))?;
                }
                return Ok(json!({"gen":self.generation,"labels":result}));
            }
            "compare" => {
                let active = self.tape.as_ref().ok_or("Chưa chọn mẫu")?;
                if active.id == target
                    || market_mask(&active.id).is_none()
                    || market_mask(target).is_none()
                    || r["at"] != self.at
                    || r["basis"] != self.basis
                {
                    return Err("Chọn hai mẫu BTCUSDT M3 khác nhau tại mốc đang xem.".into());
                }
                let other = self.store.archived(target)?;
                if other.start != active.start
                    || other.symbol != active.symbol
                    || other.source != active.source
                {
                    return Err("Khác nguồn, cặp hoặc mốc gốc.".into());
                }
                let summarize = |t: &Tape| -> Res<V> {
                    let frame = t.candles(
                        self.at,
                        &self.basis,
                        if t.multi_interval() { self.seconds } else { 1 },
                    )?;
                    let bars = frame["bars"].as_array().ok_or("bars")?;
                    Ok(
                        json!({"id":t.id,"mask":market_mask(&t.id),"basis":frame["basis"],"bars":bars.len(),
                       "close":bars.last().map(|b|&b["c"]),"events":frame["count"],"volume":frame["volume"],
                       "ready":frame["market"]["ready"],"incident":frame["incident"]}),
                    )
                };
                return Ok(
                    json!({"gen":self.generation,"at":self.at,"seconds":self.seconds,
                    "left":summarize(active)?,"right":summarize(&other)?}),
                );
            }
            "inspect" => {
                let t = self.tape.as_ref().ok_or("no session")?;
                let sec = r["time"].as_u64().ok_or("time")?;
                let rows: Vec<_> = t
                    .events
                    .iter()
                    .filter(|e| {
                        e["known"].as_u64().unwrap() <= self.at
                            && e["event"].as_u64().unwrap() / 1000 / self.seconds * self.seconds
                                == sec
                    })
                    .collect();
                return Ok(json!({"gen":self.generation,"rows":rows}));
            }
            "settings" => {
                if self.id().is_empty()
                    || !r["prefs"].is_object()
                    || r["prefs"].to_string().len() > 32000
                {
                    return Err("Tùy chọn không hợp lệ".into());
                }
                self.store
                    .put(&pref_key(self.id(), self.seconds), &r["prefs"])?;
                return Ok(json!({"gen":self.generation,"saved":true}));
            }
            "pin" => {
                let mut item = self.store.get(target)?;
                if !TAPE_IDS.contains(&target) || item["id"] != target {
                    return Err("Thiếu đoạn".into());
                }
                item["pin"] = json!(item["pin"] != true);
                self.store.put(target, &item)?;
            }
            "delete" => {
                if !TAPE_IDS.contains(&target) || r["confirm"] != true {
                    return Err("Cần xác nhận xóa".into());
                }
                if self.store.get(target)?["pin"] == true {
                    return Err("Hãy bỏ ghim trước khi xóa".into());
                }
                self.store.remove_group(&[target], true, self.id())?;
                if self.id() == target {
                    self.tape = None;
                    self.at = 0;
                    self.generation += 1;
                    self.health = healthy();
                    self.notice.clear();
                }
            }
            "quota" => {
                let quota = r["bytes"].as_u64().ok_or("hạn mức")?;
                if ![
                    500_000_000_000,
                    100_000_000_000,
                    1_000_000_000_000,
                    1_000_000,
                ]
                .contains(&quota)
                {
                    return Err("Hạn mức không hợp lệ".into());
                }
                self.store.make_space(quota, 0, self.id())?;
                self.store.put("quota", &json!(quota))?;
                self.quota = quota;
            }
            "quit" => {
                self.checkpoint(false)?;
                return Ok(json!({"closed":true}));
            }
            _ => return Err("Thao tác ngoài phạm vi".into()),
        }
        let latency: Vec<_> = [5, 30]
            .iter()
            .map(|n| {
                let mut delays: Vec<_> = self
                    .tape
                    .iter()
                    .flat_map(|t| t.events.iter().rev())
                    .filter(|e| e["known"].as_u64().unwrap() <= self.at)
                    .take(*n)
                    .map(|e| e["known"].as_u64().unwrap() - e["event"].as_u64().unwrap())
                    .collect();
                delays.sort_unstable();
                let len = delays.len();
                if len == 0 {
                    None
                } else {
                    Some((delays[(len - 1) / 2] + delays[len / 2]) as f64 / 2.)
                }
            })
            .collect();
        let meta = self.tape.as_ref().map(Tape::meta);
        let frame = self
            .tape
            .as_ref()
            .map(|t| t.candles(self.at, &self.basis, self.seconds))
            .transpose()?;
        Ok(
            json!({"shadow":self.store.get(&format!("shadow-{}-active",self.id()))?,"bench":self.bench_badge()?,"gen":self.generation,"quoteBasis":self.basis,"lastMask":self.store.get("channels-BTCUSDT")?.as_u64().unwrap_or(7),"latency":latency,"health":self.health,"meta":meta,"frame":frame,"notice":self.notice,"prefs":self.store.get(&pref_key(self.id(),self.seconds))?,"segments":self.store.list()?,"used":self.store.used()?,"quota":self.quota,"offline":true}),
        )
    }
}
fn main() -> Result<(), String> {
    let dir = std::env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .ok_or("Missing directory")?;
    let mut app = App::start(Store::new(&dir)?)?;
    let mut out = io::stdout().lock();
    for s in io::stdin().lock().lines() {
        let line = s.map_err(storage::io)?;
        let ans = serde_json::from_str(&line)
            .map_err(|e| e.to_string())
            .and_then(|r| app.reply(r))
            .unwrap_or_else(|e| json!({"error":e}));
        writeln!(out, "{}", ans).map_err(storage::io)?;
        out.flush().map_err(storage::io)?;
        if ans["closed"] == true {
            break;
        }
    }
    Ok(())
}
