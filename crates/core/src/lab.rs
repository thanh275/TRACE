//! M5. Offline only, no API credentials or transport accepted.
use super::*;
use trace_domain::{
    assistant::{Evidence, Query},
    session::{prices, replay, terms},
};

impl App {
    // The selected source group is ended in the same transaction as its successor.
    // Rebuild before cancelling, so a prior stop cannot generate a second exit.
    fn seal_group(&self, key: &str, tape: &Tape, at: u64, expected: &V, latest: bool) -> Res<()> {
        let mut header = self.store.get(key)?;
        let mut rev = header["revision"].as_u64().ok_or("Thiếu nhóm cũ")?;
        if *expected != rev
            || header["sealed"].is_number()
            || (!latest && header["active"] != true)
            || header["last"].as_u64().is_none_or(|n| n > at)
        {
            return Err("Nhóm cũ đã thay đổi hoặc mốc xem chưa hợp lệ".into());
        }
        let start = header["start"].as_u64().ok_or("Lỗi mốc đầu")?;
        let mut log = (1..=rev)
            .map(|n| self.store.get(&format!("{key}-{n}")))
            .collect::<Res<Vec<_>>>()?;
        let snapshot = replay(tape, at, &header["config"], start, &log)?;
        let prior = log.len();
        for (account, w) in snapshot["balances"]
            .as_array()
            .ok_or("Lỗi số dư")?
            .iter()
            .enumerate()
        {
            for (kind, field) in [("cancel", "pending"), ("close", "filled")] {
                if w[field].as_u64().unwrap_or(0) > 0 {
                    log.push(json!({"account":account,"at":at,"kind":kind}));
                }
            }
        }
        let done = replay(tape, at, &header["config"], start, &log)?;
        if !done["balances"]
            .as_array()
            .is_some_and(|all| all.iter().all(|w| w["pending"] == 0 && w["filled"] == 0))
        {
            return Err("Không thể chốt đủ ba sổ".into());
        }
        for row in log.iter().skip(prior) {
            rev += 1;
            let slot = format!("{key}-{rev}");
            if !self.store.get(&slot)?.is_null() {
                return Err("Nhật ký đã thay đổi".into());
            }
            self.store.put(&slot, row)?
        }
        header["revision"] = json!(rev);
        header["last"] = json!(at);
        header["sealed"] = json!(at);
        header["active"] = json!(false);
        self.store.put(key, &header)
    }

    pub(super) fn lab(&self, op: &str, r: &V) -> Res<V> {
        let tape = self.tape.as_ref().ok_or("Chọn một phiên trước")?;
        if r["id"] != tape.id || r["at"] != self.at {
            return Err("Mốc hoặc cặp đã thay đổi. Mở lại bảng.".into());
        }
        let at = self.at;
        let prefix = format!("paper-{}-", tape.id);
        let head = format!("{prefix}latest");
        let latest = self.store.get(&head)?.as_u64().unwrap_or(0);
        let budget = self.budget()?;
        let meta = json!({"id":tape.id,"gen":self.generation,"at":at,"provider":"DeepSeek","enabled":false,"network":false});
        let room = |bytes: u64| -> Res<()> {
            if self.store.used()?.saturating_add(bytes + 32768) > self.quota {
                return Err("Không đủ dung lượng để ghi".into());
            }
            Ok(())
        };
        if op == "lab_ticket" {
            room(1024)?;
            if self.health["rank"].as_u64().unwrap_or(0) >= 2 {
                return Err("Nguồn bị khóa".into());
            }
            return self.debit(r, &budget);
        }
        if op == "lab_flow" {
            let q = Query {
                generation: self.generation,
                request: r["request"].as_u64().ok_or("Thiếu mã yêu cầu")?,
                at_ms: at,
                candle_s: self.seconds,
            };
            let evidence = Evidence::flow(tape, q)?;
            let mut output = meta;
            output["answer"] = evidence.answer(tape, q, None)?;
            return Ok(output);
        }
        if op == "lab_budget" {
            let mut output = self.settings(r, true)?;
            output["id"] = json!(tape.id);
            output["at"] = json!(at);
            return Ok(output);
        }
        let quote = prices(tape, at);
        let writing = matches!(op, "lab_create" | "lab_action");
        if writing
            && (r["latest"] != latest
                || quote.is_none()
                || self.health["rank"].as_u64().unwrap_or(0) >= 2)
        {
            return Err("Kiểm tra lượt mới nhất, Bid/Ask và trạng thái nguồn.".into());
        }
        let creating = op == "lab_create";
        let run = if creating {
            latest.checked_add(1).ok_or("Quá nhiều nhóm")?
        } else if let Some(n) = r.get("run") {
            n.as_u64()
                .filter(|j| *j > 0 && *j <= latest)
                .ok_or("Sai nhóm")?
        } else {
            latest
        };
        let mut output = meta;
        output["zones"] = json!(trace_domain::calendar::ZONES);
        output["latest"] = json!(if creating { run } else { latest });
        output["quote"] = json!(quote);
        output["capacity"] = self.capacity(&budget).unwrap_or(V::Null);
        output["budget"] = budget;
        output["run"] = json!(run);
        if run == 0 {
            return Ok(output);
        }
        let key = format!("{prefix}{run}");
        let mut header = self.store.get(&key)?;
        if creating {
            if !header.is_null() {
                return Err("Nhóm đã tồn tại".into());
            }
            let cfg = &r["config"];
            let term = |item: &str| json!({"value":cfg[item]["value"],"mode":cfg[item]["mode"]});
            let mut clean = json!({"currency":cfg["currency"],"capital":cfg["capital"],"fee":cfg["fee"],
                "position":term("position"),"portfolio":term("portfolio"),"daily":term("daily")});
            if let Some(z) = cfg.get("zone") {
                clean["zone"] = json!(z.as_str().ok_or("Thiếu múi giờ nhóm")?);
            }
            for k in ["loss_streak", "drawdown_bps"] {
                if let Some(n) = cfg.get(k) {
                    clean[k] = n.clone();
                }
            }
            terms(tape, &clean)?;
            header = json!({"v":1,"config":clean,"start":at,"last":at,"revision":0,"active":true});
        }
        if header["v"] != 1 {
            return Err("Không đọc được nhóm đã lưu".into());
        }
        let start = header["start"].as_u64().ok_or("Lỗi mốc đầu")?;
        let last = header["last"].as_u64().ok_or("Lỗi mốc cuối")?;
        let rev = header["revision"].as_u64().ok_or("Lỗi phiên bản")?;
        let adding = op == "lab_action";
        let sealed = header["sealed"].as_u64();
        let active = sealed.is_none() && (run == latest || header["active"] == true);
        let cursor = sealed.map_or(at, |n| n.min(at));
        if adding && (r["run"] != run || !active || at < last || r["revision"] != rev) {
            return Err("Nhóm đã khóa, mốc cũ hoặc có thao tác mới. Mở lại bảng.".into());
        }
        if at < start {
            output["before"] = json!(true);
            return Ok(output);
        }
        let mut log = Vec::new();
        for n in 1..=rev {
            let record = self.store.get(&format!("{key}-{n}"))?;
            if record["at"].as_u64().ok_or("Nhật ký thiếu mốc")? > at {
                break;
            }
            log.push(record);
        }
        if adding {
            let cmd = &r["cmd"];
            let mut event = json!({"at":at,"kind":cmd["kind"],"account":cmd["account"]});
            if matches!(cmd["kind"].as_str(), Some("reserve" | "fill")) {
                event["steps"] = cmd["steps"].clone();
            }
            if cmd["kind"] == "reserve" {
                if cmd.get("stop").is_some() || cmd.get("target").is_some() {
                    event["stop"] = cmd["stop"].clone();
                    event["target"] = cmd["target"].clone();
                    if let Some(n) = cmd.get("accept_steps") {
                        event["accept_steps"] = n.clone();
                    }
                } else {
                    event["risk"] = cmd["risk"].clone();
                }
            }
            log.push(event);
            header["revision"] = json!(rev.checked_add(1).ok_or("Quá nhiều thao tác")?);
            header["last"] = json!(at);
        }
        let result = replay(tape, cursor, &header["config"], start, &log)?;
        if let Some(suggestion) = result.get("suggestion") {
            if !adding {
                return Err("Nhật ký chưa xác nhận".into());
            }
            output["suggestion"] = suggestion.clone();
            return Ok(output);
        }
        if writing {
            room(2048)?;
            self.store.transaction(|| {
                if adding {
                    let slot = format!("{key}-{}", rev + 1);
                    if !self.store.get(&slot)?.is_null() {
                        return Err("Đã ghi thao tác".into());
                    }
                    self.store.put(&slot, log.last().ok_or("Thiếu thao tác")?)?;
                } else {
                    if latest > 0 {
                        let source = r
                            .get("source_run")
                            .map_or(Some(latest), V::as_u64)
                            .filter(|n| *n > 0 && *n <= latest)
                            .ok_or("Thiếu nhóm nguồn")?;
                        let source_key = format!("{prefix}{source}");
                        if r["seal"] == true {
                            self.seal_group(
                                &source_key,
                                tape,
                                at,
                                &r["revision"],
                                source == latest,
                            )?;
                            storage::cut("paper_seal")?;
                        } else {
                            let old_key = format!("{prefix}{latest}");
                            let mut old = self.store.get(&old_key)?;
                            if old["v"] != 1 {
                                return Err("Thiếu nhóm trước".into());
                            }
                            if old.get("active").is_none() {
                                old["active"] = json!(true);
                                self.store.put(&old_key, &old)?;
                            }
                        }
                    }
                    self.store.put(&head, &json!(run))?;
                }
                storage::cut("paper_before_header")?;
                self.store.put(&key, &header)
            })?;
            storage::cut("paper_committed")?;
        }
        output["readonly"] = json!(!active || at < last);
        if sealed.is_some_and(|n| n <= at) {
            output["sealed"] = json!(cursor);
            output["quote"] = json!(prices(tape, cursor));
        }
        output["start"] = json!(start);
        output["config"] = header["config"].clone();
        output["revision"] = json!(log.len());
        output["result"] = result;
        Ok(output)
    }
}
