use super::*;
use trace_domain::evaluation::{confirmation as cf, HORIZONS_S};

impl App {
    // All M4 runs on a symbol use the same synthetic source and endpoint.
    // Only inspect local reports, never subscribe to other replay channels.
    fn waiting_runs(&self, symbol: &str) -> Res<Vec<V>> {
        let ids: &[&str] = if symbol == "BTCUSDT" {
            &BTC_IDS
        } else {
            &["L", "Q"]
        };
        let mut out = Vec::new();
        for id in ids {
            let last = self
                .store
                .get(&format!("bench-{id}-latest"))?
                .as_u64()
                .unwrap_or(0);
            let assigned = self
                .store
                .get(&format!("bench-{id}-confirmed"))?
                .as_u64()
                .unwrap_or(0);
            for n in assigned..last {
                let r = self.store.get(&format!("bench-{id}-{}", n + 1))?;
                if r["version"] != "benchmark-demo-1"
                    || r["simulated"] != true
                    || r["symbol"] != symbol
                    || r["scope"] != *id
                    || r["run"] != n + 1
                    || !r["standard_s"]
                        .as_u64()
                        .is_some_and(|s| HORIZONS_S.contains(&s))
                    || !(r["personal_s"].is_null()
                        || r["personal_s"]
                            .as_u64()
                            .is_some_and(|s| HORIZONS_S.contains(&s)))
                {
                    return Err(
                        "Thiếu hoặc sai lượt M4. Không thể chọn riêng một phần nhóm.".into(),
                    );
                }
                out.push(json!({"scope":id,"run":n+1,"revision":r["revision"],
                    "standard_s":r["standard_s"],"personal_s":r["personal_s"]}));
            }
        }
        Ok(out)
    }

    pub(super) fn confirmation(&self, op: &str, r: &V) -> Res<V> {
        let t = self.tape.as_ref().ok_or("Chưa mở phiên")?;
        if r["id"] != t.id
            || !(t.symbol == "XAUUSD" || market_mask(&t.id).is_some_and(|m| m & 2 != 0))
        {
            return Err("Cần đúng phiên M4 có Bid/Ask".into());
        }
        if op != "confirm_read" && self.health["rank"].as_u64().unwrap_or(0) >= 2 {
            return Err("Đang tạm dừng do sự cố nguồn.".into());
        }
        let key = format!("confirmation-{}", t.symbol);
        let last_key = format!("{key}-latest");
        // Keep just a high-water mark across explicit history removal.
        let seq_key = format!("used-m4-{}", t.symbol);
        let mut seq = self.store.get(&seq_key)?.as_u64().unwrap_or(0);
        let mut last = self.store.get(&last_key)?.as_u64().unwrap_or(0);
        let idx = match (op, r.get("index")) {
            ("confirm_read", Some(i)) => i
                .as_u64()
                .filter(|&i| i > 0 && i <= last)
                .ok_or("Không có nhóm")?,
            _ => last,
        };
        let mut record = self.store.get(&format!("{key}-{idx}"))?;
        if idx > 0
            && (record["index"] != idx
                || record["dataset"]["symbol"] != t.symbol
                || (idx == last && record["dataset"]["seq"] != seq))
        {
            return Err("Hồ sơ nhóm không khớp. Không thể mở tập.".into());
        }
        let mut waiting = self.waiting_runs(&t.symbol)?;
        let mut preview = json!({"dataset":cf::dataset(&t.symbol,seq+1)?,"candidates":waiting});
        if op == "confirm_lock" {
            if waiting.is_empty() || record["state"] == "locked" || preview != r["preview"] {
                return Err("Nhóm trống, đang chờ mở hoặc đã thay đổi. Hãy tải lại.".into());
            }
            let mut policy = cf::policy(&r["mode"], &r["alpha_bp"], &r["margin_milli_r"])?;
            let rule = trace_domain::evaluation::eligibility::lock(
                r,
                &self.store.response_profile(&t.symbol)?,
            )?;
            policy["delays_s"] = rule["delays"].clone();
            policy["execution"] = rule;
            policy["cost_policy"] = json!(cf::COST_POLICY);
            last += 1;
            seq += 1;
            record = json!({"version":cf::VERSION,"index":last,"dataset":preview["dataset"],
                "candidates":waiting,"policy":policy,"state":"locked","synthetic":true,"approved":false});
            self.confirm_space(&record)?;
            self.store.transaction(|| {
                self.store.put(&format!("{key}-{last}"), &record)?;
                self.store.put(&last_key, &json!(last))?;
                self.store.put(&seq_key, &json!(seq))?;
                for a in waiting.drain(..) {
                    let id = a["scope"].as_str().ok_or("Thiếu phiên")?;
                    self.store
                        .put(&format!("bench-{id}-confirmed"), &a["run"])?;
                }
                storage::cut("confirm_lock")
            })?;
            storage::cut("confirm_locked")?;
            preview = json!({"dataset":cf::dataset(&t.symbol,seq+1)?,"candidates":[]});
        } else if op != "confirm_read"
            && (r["index"] != last
                || r["dataset"] != record["dataset"]["id"]
                || record["state"] != "locked")
        {
            return Err("Tập đã được xử lý hoặc khác với tập đang xem.".into());
        }
        let stamp = format!("{key}-{last}");
        if op == "confirm_cancel" {
            record["state"] = json!("cancelled");
            self.store.put(&stamp, &record)?;
        } else if op == "confirm_open"
            || (op == "confirm_lock" && record["policy"]["manual"] == false)
        {
            cf::authorize(&record, &r["ack"])?;
            self.confirm_space(&record)?;
            // Commit the receipt before reading any outcomes. A crash can
            // leave an incomplete report, never an offer to rescore it.
            record["state"] = json!("consumed");
            self.store.transaction(|| self.store.put(&stamp, &record))?;
            storage::cut("confirm_consumed")?;
            record["result"] = cf::evaluate(&record)?;
            record["state"] = json!("complete");
            self.store.transaction(|| {
                self.store.put(&stamp, &record)?;
                storage::cut("confirm_save")
            })?;
            storage::cut("confirm_committed")?;
        }
        Ok(
            json!({"gen":self.generation,"id":t.id,"latest":last,"record":record,"preview":preview,"profile":self.store.response_profile(&t.symbol)?}),
        )
    }

    fn confirm_space(&self, record: &V) -> Res<()> {
        let n = record["candidates"].as_array().ok_or("Thiếu lượt")?.len() as u64;
        if self.store.used()?.saturating_add(65536 + 32768 * n) > self.quota {
            return Err("Chưa đủ dung lượng lưu kết quả nhóm.".into());
        }
        Ok(())
    }
}
