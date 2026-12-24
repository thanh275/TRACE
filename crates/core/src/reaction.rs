//! Explicit, local response exercises. The replay clock never measures user
//! latency. The client cannot submit durations, outcomes or an earlier origin.
use super::*;
use std::time::Instant;

pub(super) struct Timer {
    shown: Instant,
    generation: u64,
    at: u64,
    token: u64,
}
impl Store {
    pub(crate) fn response_profile(&self, symbol: &str) -> Res<V> {
        let v = self.get(&format!("response-{symbol}"))?;
        let rows = v.as_array().map(Vec::as_slice).unwrap_or_default();
        let mut opened = 0;
        let mut decisions = vec![];
        for row in rows {
            if row["open_ms"].is_u64() {
                opened += 1;
            }
            if let Some(ms) = row["decision_ms"].as_u64() {
                decisions.push(ms)
            }
        }
        let last = rows.last().cloned().unwrap_or_default();
        let suggested = trace_domain::evaluation::eligibility::suggested(&decisions);
        Ok(
            json!({"symbol":symbol,"source":"simulated_notification","shown":rows.len(),
            "opened":opened,"decisions":decisions.len(),"unanswered":rows.len()-decisions.len(),
            "suggested":suggested,"last_open_ms":last["open_ms"],"last_decision_ms":last["decision_ms"],
            "last_action":last["action"]}),
        )
    }
}
impl App {
    pub(super) fn response(&mut self, op: &str, r: &V) -> Res<V> {
        let now = Instant::now();
        let t = self.tape.as_ref().ok_or("Cần mở mô phỏng")?;
        if r["id"] != t.id || r["at"] != self.at || self.health["rank"].as_u64().unwrap_or(2) >= 2 {
            return Err("Mốc hiển thị đã thay đổi hoặc nguồn bị khóa".into());
        }
        let key = format!("response-{}", t.symbol);
        let mut data = self.store.get(&key)?;
        if data.is_null() {
            data = json!([])
        }
        let rows = data.as_array_mut().ok_or("Sai sổ phản ứng")?;
        let token;
        if op == "response_show" {
            if r["consent"] != "SIM_RESPONSE" || r["shown"] != rows.len() {
                return Err("Cần xác nhận lượt đo mới trên đúng hồ sơ".into());
            }
            if self
                .store
                .used()?
                .saturating_add(65536 + rows.len() as u64 * 256)
                > self.quota
            {
                return Err("Thiếu chỗ lưu lượt đo".into());
            }
            // A close, crash or new exercise without a decision stays
            // unanswered. Do not substitute an artificial timeout.
            token = rows.len() as u64 + 1;
            rows.push(json!({"tape":t.id,"at":self.at,"action":"unanswered"}));
            self.store.put(&key, &data)?;
            self.reaction = Some(Timer {
                shown: now,
                generation: self.generation,
                at: self.at,
                token,
            });
        } else {
            let timer = self.reaction.as_ref().ok_or("Lượt đo đã kết thúc")?;
            token = timer.token;
            if r["token"] != token
                || token != rows.len() as u64
                || self.generation != timer.generation
                || timer.at != self.at
            {
                return Err("Lượt đo không còn hiệu lực".into());
            }
            let row = rows.last_mut().ok_or("Thiếu lượt đo")?;
            let ms = now
                .duration_since(timer.shown)
                .as_micros()
                .div_ceil(1000)
                .max(1) as u64;
            if ms > 86_400_000 && op != "response_skip" {
                self.reaction = None;
                return Err("Lượt đo cũ đã kết thúc mà chưa có quyết định".into());
            }
            match op {
                "response_open" if row["open_ms"].is_null() => row["open_ms"] = json!(ms),
                "response_decide"
                    if !row["open_ms"].is_null()
                        && matches!(r["action"].as_str(), Some("participate" | "abstain")) =>
                {
                    row["decision_ms"] = json!(ms);
                    row["action"] = r["action"].clone()
                }
                "response_skip" => {}
                _ => return Err("Cần mở thông báo trước khi xác nhận quyết định".into()),
            }
            self.store.put(&key, &data)?;
            if op != "response_open" {
                self.reaction = None
            }
        }
        Ok(
            json!({"id":t.id,"gen":self.generation,"token":token,"profile":self.store.response_profile(&t.symbol)?}),
        )
    }
}
