use super::*;
use trace_domain::evaluation::{shadow, HORIZONS_S};

const VERSION: &str = "replay-shadow-1";
impl App {
    // A high-water mark survives rewind. Append-only event keys remain scoped
    // to one immutable fixture, horizon and rule version.
    pub(super) fn shadow_advance(&self, t: &Tape, at: u64) -> Res<()> {
        if at / 1000 <= self.at / 1000 {
            return Ok(());
        }
        let key = format!("shadow-{}-active", t.id);
        let Some(h) = self.store.get(&key)?.as_u64() else {
            return Ok(());
        };
        let prefix = format!("shadow-{}-{VERSION}-{h}", t.id);
        let cursor = format!("{prefix}-cursor");
        let last = self
            .store
            .get(&cursor)?
            .as_u64()
            .ok_or("Thiếu mốc chạy song song")?;
        let stop = at.min(t.duration) / 1000;
        if stop <= last {
            return Ok(());
        }
        if self
            .store
            .used()?
            .saturating_add(32768 + (stop - last) * 2048)
            > self.quota
        {
            return Err("Không đủ dung lượng. Tạm dừng chạy song song để tiếp tục.".into());
        }
        let first = self
            .store
            .get(&format!("{prefix}-first"))?
            .as_u64()
            .ok_or("Thiếu mốc bắt đầu")?;
        self.store.transaction(|| {
            for sec in last + 1..=stop {
                let k = format!("{prefix}-issue-{sec}");
                if !self.store.get(&k)?.is_null() {
                    return Err("Trùng bản dự báo gốc".into());
                }
                self.store.put(&k, &shadow::issue(t, sec * 1000, h))?;
                if sec >= first + h {
                    let source = self.store.get(&format!("{prefix}-issue-{}", sec - h))?;
                    let score = format!("{prefix}-score-{sec}");
                    if source["due_ms"] != sec * 1000 || !self.store.get(&score)?.is_null() {
                        return Err("Sai mốc đối chiếu".into());
                    }
                    self.store.put(&score, &shadow::settle(t, &source))?;
                }
            }
            storage::cut("shadow_rows")?;
            self.store.put(&cursor, &json!(stop))
        })
    }

    pub(super) fn shadow_panel(&self, op: &str, r: &V) -> Res<V> {
        let t = self.tape.as_ref().ok_or("Chưa mở phiên")?;
        if r["id"] != t.id
            || r["at"] != self.at
            || !(t.id == "L" || market_mask(&t.id).is_some_and(|m| m & 3 != 0))
        {
            return Err("Cần phiên dài có giá tại đúng mốc đang xem".into());
        }
        let key = format!("shadow-{}-active", t.id);
        let mut active = self.store.get(&key)?;
        let h = r.get("h").unwrap_or(&active).as_u64().unwrap_or(5);
        if !HORIZONS_S.contains(&h) || r.get("h").is_some_and(|v| v != h) {
            return Err("Sai thời hạn".into());
        }
        let prefix = format!("shadow-{}-{VERSION}-{h}", t.id);
        let first_key = format!("{prefix}-first");
        let cursor = format!("{prefix}-cursor");
        let mut start = self.store.get(&first_key)?.as_u64();
        let mut last = self.store.get(&cursor)?.as_u64();
        if op != "shadow_read" {
            if r.get("expected") != Some(&active) {
                return Err("Trạng thái đã đổi, hãy mở lại".into());
            }
            if op == "shadow_start" {
                if self.health["rank"].as_u64().unwrap_or(0) >= 2
                    || !active.is_null()
                    || self.at >= t.duration
                {
                    return Err("Cần nguồn hợp lệ, còn thời gian và chưa có lượt chạy.".into());
                }
                active = json!(h);
                self.store.transaction(|| {
                    if start.is_none() {
                        let sec = self.at / 1000;
                        self.store.put(&first_key, &json!(sec + 1))?;
                        self.store.put(&cursor, &json!(sec))?;
                        start = Some(sec + 1);
                        last = Some(sec);
                    }
                    self.store.put(&key, &active)
                })?;
            } else {
                if active != h {
                    return Err("Không đúng lượt đang chạy".into());
                }
                active = V::Null;
                self.store.put(&key, &active)?;
            }
        }
        let end = last.unwrap_or(0).min(self.at / 1000);
        let mut rows = Vec::new();
        if let Some(begin) = start {
            for sec in begin..=end {
                let mut entry = self.store.get(&format!("{prefix}-issue-{sec}"))?;
                if entry["issued_ms"] != sec * 1000 {
                    return Err("Thiếu bản gốc".into());
                }
                if sec + h <= end {
                    entry["score"] = self.store.get(&format!("{prefix}-score-{}", sec + h))?;
                    if entry["score"].is_null() {
                        return Err("Thiếu kết quả đối chiếu".into());
                    }
                }
                rows.push(entry);
            }
        }
        Ok(
            json!({"gen":self.generation,"version":VERSION,"id":t.id,"source":t.source,"symbol":t.symbol,
        "h":h,"horizons":HORIZONS_S,"at":self.at,"active":active,"start_ms":start.map(|x|x*1000),
        "summary":shadow::summary(&rows),"rows":rows,"approved":false,"live":false,"unit":"half-cent",
        "models":["flat","momentum_1s","reversal_1s"],"band":20,"class_order":["up","down","flat"]}),
        )
    }
}
