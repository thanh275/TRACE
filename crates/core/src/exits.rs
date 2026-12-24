//! Immutable plans per replay and group. Never mutate a paper account.
use super::*;
use trace_domain::{
    exits::{compare, lock},
    session::research,
};

impl App {
    pub(super) fn exit_study(&self, op: &str, r: &V) -> Res<V> {
        let tape = self.tape.as_ref().ok_or("Chọn phiên trước")?;
        if r["id"] != tape.id
            || r["at"] != self.at
            || self.health["rank"].as_u64().unwrap_or(0) >= 2
        {
            return Err("Kiểm tra phiên, mốc và trạng thái nguồn".into());
        }
        let run = r["run"]
            .as_u64()
            .filter(|x| *x > 0)
            .ok_or("Tạo nhóm để có hạn mức trước")?;
        let prefix = format!("paper-{}-{run}", tape.id);
        let group = self.store.get(&prefix)?;
        if group["v"] != 1 || group["start"].as_u64().is_none_or(|n| n > self.at) {
            return Err("Chưa có nhóm tại mốc này".into());
        }
        let auto = op.starts_with("lab_research_");
        let kind = if auto { "research" } else { "exit" };
        let key = format!("{prefix}-{kind}");
        let head = self.store.get(&key)?;
        let last = if head.is_null() {
            0
        } else {
            head.as_u64().ok_or("Lỗi sổ so sánh")?
        };
        let writing = matches!(op, "lab_exit_lock" | "lab_research_lock");
        let mut out = json!({"id":tape.id,"at":self.at,"gen":self.generation,
          "enabled":false,"provider":"DeepSeek","network":false,"run":run,"count":last});
        if auto {
            let pref = self.store.get(&format!("bench-pref-{}", tape.symbol))?;
            out["personal"] = pref["personal_s"].clone();
            out["pref_revision"] = json!(pref["revision"].as_u64().unwrap_or(0));
            if writing && r["pref_revision"] != out["pref_revision"] {
                return Err("Khung cá nhân vừa đổi. Mở lại nhóm.".into());
            }
        }
        let seq = if writing {
            let latest = self.store.get(&format!("paper-{}-latest", tape.id))?;
            if r["count"] != last
                || r["latest"] != latest
                || r["revision"] != group["revision"]
                || group.get("sealed").is_some()
                || (group["active"] != true && latest != run)
                || group["last"].as_u64().is_none_or(|n| n > self.at)
            {
                return Err("Nhóm đã khóa hoặc thay đổi. Mở lại bảng.".into());
            }
            last.checked_add(1).ok_or("Quá nhiều lượt")?
        } else if last == 0 {
            return Ok(out);
        } else if let Some(n) = r.get("study") {
            n.as_u64()
                .filter(|n| *n > 0 && *n <= last)
                .ok_or("Sai lượt thử")?
        } else {
            last
        };
        let slot = format!("{key}-{seq}");
        let stored = self.store.get(&slot)?;
        let record = if writing {
            if !stored.is_null() {
                return Err("Lượt đã tồn tại".into());
            }
            if auto {
                let plan = research::lock(tape, self.at, &r["plan"])?;
                json!({"version":1,"start":self.at,"plan":plan,"config":group["config"],"personal":out["personal"]})
            } else {
                let plan = lock(tape, self.at, &r["plan"])?;
                json!({"version":1,"start":self.at,"plan":plan,"config":group["config"]})
            }
        } else {
            stored
        };
        if record["version"] != 1 || record["config"] != group["config"] {
            return Err("Lỗi tham số đã khóa".into());
        }
        let start = record["start"].as_u64().ok_or("Thiếu mốc phát")?;
        out["study"] = json!(seq);
        if start > self.at {
            out["before"] = json!(start);
            return Ok(out);
        }
        let mut report = if auto {
            let compute = if op == "lab_research_series" {
                research::series::run
            } else {
                research::run
            };
            compute(
                tape,
                &record["config"],
                &record["plan"],
                start,
                self.at,
                record["personal"].as_u64(),
            )?
        } else {
            compare(tape, &record["config"], &record["plan"], start, self.at)?
        };
        report["group"] = json!(run);
        report["study"] = json!(seq);
        if writing {
            if self.store.used()?.saturating_add(65536) > self.quota {
                return Err("Thiếu dung lượng lưu lượt".into());
            }
            self.store.transaction(|| {
                self.store.put(&slot, &record)?;
                storage::cut(if auto { "research_lock" } else { "exit_lock" })?;
                self.store.put(&key, &json!(seq))
            })?;
            storage::cut(if auto {
                "research_committed"
            } else {
                "exit_committed"
            })?;
            out["count"] = json!(seq);
        }
        out["report"] = report;
        Ok(out)
    }
}
