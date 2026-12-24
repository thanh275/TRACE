#[path="../../../../crates/domain/src/market/journal/signals.rs"]
mod signals;
use super::*;
use std::sync::Arc;
use std::time::{Duration, Instant};

#[derive(Default)]
pub(super) struct Feed {
    worker: Option<Child>,
    sample: Arc<Mutex<Option<(Instant, Value)>>>,
    mask: u64,
    epoch: u64,
    purpose: String,
    rules: Value,
    frame_pending: bool,
    last: String,
}
fn allowed_rules(rules:&Value,closed:&Value,now:u64)->Vec<Value>{
    let Some(stamp)=closed[0].as_u64() else{return vec![]};
    if now.checked_sub(stamp).is_none_or(|age|age>=1000){return vec![]}
    rules.as_array().into_iter().flatten().filter_map(|r|{
        let id=r["id"].as_u64()? as usize;
        let expires=r["expires_ms"].as_u64()?;
        if expires<=now||id>=12||r["tick"]!=closed[1]||r["basis"]!=if id<6{"trade"}else{"mid"}{return None}
        let side=closed[id+2].as_i64()?;
        Some(json!({"horizon_s":r["horizon_s"],"basis":r["basis"],"version":r["version"],
            "issued_ms":stamp,"expires_ms":expires,"participate":side>0}))
    }).collect()
}
impl Feed {
    pub fn running(&mut self) -> bool {
        if let Some(worker) = &mut self.worker {
            match worker.try_wait() {
                Ok(Some(status)) => {
                    self.worker = None;
                    self.last = if status.success() {
                        "Đã kết thúc"
                    } else {
                        "Lỗi tiếp nhận"
                    }
                    .into();
                }
                _ => return true,
            }
        }
        false
    }
    pub fn stop(&mut self) {
        if let Some(mut child) = self.worker.take() {
            let _ = child.kill();
            let _ = child.wait();
            self.last = "Đã dừng".into()
        }
        self.sample = Default::default();
    }
    fn snapshot(&mut self) -> Value {
        let active = self.running();
        let sample = self.sample.lock().ok().and_then(|m| m.clone());
        let age = sample.as_ref().map(|(t, _)| t.elapsed());
        let fresh = active && age.is_some_and(|n| n < Duration::from_secs(3));
        let mut data = sample.map(|(_, v)| v).unwrap_or(Value::Null);
        if matches!(self.purpose.as_str(), "final" | "shadow" | "compare") {
            data = json!({"elapsed":data["elapsed"].as_u64()});
        } else if !fresh && data.is_object() {
            data["frame"] = Value::Null;
        }
        let raw=data.get_mut("frame").and_then(Value::as_object_mut)
            .and_then(|v|v.remove("closedRules")).unwrap_or_default();
        let now=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
            .map_or(0,|d|d.as_millis() as u64);
        let visible=if fresh && active && data["frame"]["ready"]==true && matches!(self.purpose.as_str(),"preview"|"research"){
            allowed_rules(&self.rules["rules"],&raw,now)
        }else{vec![]};
        json!({"frames":if visible.is_empty(){Value::Null}else{self.rules["frames"].clone()},"visible":visible,"purpose":self.purpose,"active":active,"epoch":self.epoch,"mask":self.mask,"data":data,"note":self.last,
           "fresh":fresh,"age_ms":age.map(|n|n.as_millis())})
    }
    fn start(&mut self, mask: u64, seconds: u64, archive: Vec<String>, paper:Option<PathBuf>) -> Result<(), String> {
        let mut command = Command::new(
            std::env::current_exe()
                .map_err(|_| "Thiếu ứng dụng")?
                .with_file_name("trace-feed"),
        );
        command.env_remove("TRACE_SPOT_STATE");
        if let Some(path)=paper{command.env("TRACE_SPOT_STATE",path);}
        let mut child=command.arg(mask.to_string())
        .arg(seconds.to_string())
        .args(archive)
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .stdout(Stdio::piped())
        .spawn()
        .map_err(|_| "Không mở được bộ đọc M3")?;
        let out = BufReader::new(child.stdout.take().unwrap());
        self.sample = Default::default();
        let shared = self.sample.clone();
        let rules=self.rules.clone();
        std::thread::spawn(move || {
            let mut ledger=signals::Signals::default();
            let mut view=Value::Null;
            for line in out.lines().map_while(Result::ok) {
                let Ok(mut v) = serde_json::from_str::<Value>(&line) else {
                    break;
                };
                if v["frame"]["mask"] != mask && v["frame"]["mask"] != 0 {
                    break;
                }
                if rules["rules"].as_array().is_some_and(|a|!a.is_empty()) && v["frame"]["ready"]==true {
                    let closed=&v["frame"]["closedRules"];
                    let now=std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0,|d|d.as_millis() as u64);
                    if let Some(stamp)=closed[0].as_u64().filter(|t|now.checked_sub(*t).is_some_and(|age|age<1000)){
                        if view["stamp"]!=stamp{
                            let visible=allowed_rules(&rules["rules"],closed,now);
                            view=ledger.update(&rules,&visible,stamp);
                        }
                        v["signals"]=view.clone();
                    }
                }
                let Ok(mut slot) = shared.lock() else { break };
                *slot = Some((Instant::now(), v));
            }
        });
        self.epoch += 1;
        self.mask = mask;
        self.worker = Some(child);
        self.last = "Đang chờ nguồn".into();
        Ok(())
    }
}
impl Host {
    pub(super) fn feed_call(&mut self, op: &str, p: &Value) -> Result<Value, String> {
        if op == "feed_read" {
            let mut view=self.feed.snapshot();
            let frames=&view["frames"];
            if self.feed.frame_pending && p["check_alert"]==true && frames["personal_s"].is_u64()
                && ["mid","trade"].iter().any(|&b|frames[b]["beats_personal"]==true)
                && ["mid","trade"].iter().all(|&b|frames[b]["frames"].as_array().is_none_or(|hs|hs.iter().all(|h|
                    view["visible"].as_array().is_some_and(|vs|vs.iter().any(|v|v["basis"]==b&&v["horizon_s"]==*h))))) {
                // The host mutex lets just one window announce this result per stream.
                self.feed.frame_pending=false;
                view["frame_alert"]=self.feed.rules["alerts"].clone();
            }
            return Ok(view);
        }
        if p["epoch"] != self.feed.epoch {
            return Err("Phiên trực tiếp đã thay đổi".into());
        }
        if op == "feed_stop" {
            self.feed.stop();
            return Ok(self.feed.snapshot());
        }
        if self.test
            || op != "feed_start"
            || self.feed.running()
            || p["consent"] != "BTCUSDT_SPOT_PUBLIC"
        {
            return Err("Chưa cho phép mở nguồn".into());
        }
        let mask = p["mask"]
            .as_u64()
            .filter(|n| (1..=7).contains(n))
            .ok_or("Chọn ít nhất một kênh")?;
        let seconds = p["seconds"]
            .as_u64()
            .filter(|n| matches!(n, 30 | 900 | 3600))
            .ok_or("Sai thời lượng")?;
        let current = self.call(&json!({"v":1,"op":"init"}))?;
        if !current["meta"].is_null() || current["gen"] != p["gen"] || current["offline"] != true {
            return Err("Về trang chọn phiên trước khi mở nguồn".into());
        }
        let paper=if p["paper_version"].is_u64(){
            let purpose=if p["record"]==true{p["purpose"].clone()}else{json!("preview")};
            let saved=self.call(&json!({"op":"archive_live","v":1,"gen":p["gen"],"mask":mask,"version":p["paper_version"],"purpose":purpose,"action":"attach","ack":p["paper_ack"]}))?;
            if let Some(err)=saved["error"].as_str(){return Err(err.into())}
            Some(self.dir.join(saved["name"].as_str().ok_or("Thiếu tệp trạng thái")?))
        }else{None};
        let mut args = vec![];
        if p["record"] == true {
            let plan = self.call(
                &json!({"v":1,"gen":p["gen"],"op":"archive_begin","plan":p["plan"],"purpose":p["purpose"],"limit":p["limit"],"mask":mask}),
            )?;
            if let Some(e) = plan["error"].as_str() {
                return Err(e.into());
            }
            args.push(
                self.dir
                    .join(plan["name"].as_str().ok_or("Không có tệp")?)
                    .to_str()
                    .ok_or("Tên tệp")?
                    .to_owned(),
            );
            args.push(plan["limit"].as_u64().ok_or("Thiếu hạn mức")?.to_string());
        }
        let purpose = if args.is_empty() {
            "preview"
        } else {
            p["purpose"].as_str().ok_or("Thiếu mục đích")?
        };
        self.feed.rules=if matches!(purpose,"research"|"preview"){
             self.call(&json!({"v":1,"gen":p["gen"],"op":"archive_rules","mask":mask}))?
        }else{Value::Null};
        self.feed.start(mask, seconds, args,paper)?;
        self.feed.frame_pending=p["frame_alert"]==true && self.feed.rules["alerts"]["enabled"]==true;
        self.feed.purpose = purpose.to_owned();
        Ok(self.feed.snapshot())
    }
}
