use super::*;
use trace_domain::evaluation::{benchmark::simulate, HORIZONS_S};

pub(crate) fn update_pref(prefs: &mut V, field: &str, h: &V) -> Res<()> {
    if !(h.as_u64().is_some_and(|x| HORIZONS_S.contains(&x))
        || field == "personal_s" && h.is_null())
    {
        return Err("Thời hạn không hợp lệ".into());
    }
    let revision = prefs["revision"]
        .as_u64()
        .and_then(|n| n.checked_add(1))
        .ok_or("Lỗi phiên bản")?;
    if field == "personal_s" && prefs[field] != *h {
        prefs["personal_revision"] = json!(revision);
    }
    prefs[field] = h.clone();
    prefs["revision"] = json!(revision);
    Ok(())
}
impl App {
    pub(super) fn bench_badge(&self) -> Res<V> {
        if self.tape.is_none() {
            return Ok(V::Null);
        }
        self.store.get(&format!("bench-{}-badge", self.id()))
    }

    pub(super) fn benchmark(&self, op: &str, req: &V) -> Res<V> {
        let tape = self.tape.as_ref().ok_or("Chưa mở phiên")?;
        if req["id"] != tape.id {
            return Err("Phiên đã thay đổi".into());
        }
        let key = format!("bench-pref-{}", tape.symbol);
        let prefix = format!("bench-{}-", tape.id);
        let latest = format!("{prefix}latest");
        let mut prefs = self.store.get(&key)?;
        if prefs.is_null() {
            prefs = json!({"revision":0,"standard_s":300,"personal_s":null});
        }
        let mut last = self.store.get(&latest)?.as_u64().unwrap_or(0);
        let can_run = tape.symbol == "XAUUSD" || market_mask(&tape.id).is_some_and(|m| m & 2 != 0);
        if op != "bench_read" && (req["revision"] != prefs["revision"] || req["latest"] != last) {
            return Err("Cấu hình hoặc lượt gần nhất đã đổi. Hãy mở lại bảng.".into());
        }
        match op {
            "bench_set" => {
                let field = match req["field"].as_str() {
                    Some("personal_s") => "personal_s",
                    Some("standard_s") => "standard_s",
                    _ => return Err("Sai loại khung".into()),
                };
                let h = req.get("seconds").ok_or("Thiếu thời hạn")?;
                update_pref(&mut prefs, field, h)?;
                self.store.put(&key, &prefs)?;
            }
            "bench_run" => {
                if !can_run {
                    return Err("Mẫu chi phí cần kênh Bid/Ask.".into());
                }
                let id = last.checked_add(1).ok_or("Quá nhiều lượt")?;
                let stamp = format!("{prefix}{id}");
                let mut report = simulate(
                    &tape.symbol,
                    prefs["standard_s"].as_u64().ok_or("Sai chuẩn")?,
                    prefs["personal_s"].as_u64(),
                )?;
                report["scope"] = json!(tape.id);
                report["run"] = json!(id);
                report["revision"] = prefs["revision"].clone();
                if self
                    .store
                    .used()?
                    .saturating_add(report.to_string().len() as u64 + 32768)
                    > self.quota
                {
                    return Err("Không đủ hạn mức lưu lượt mới.".into());
                }
                self.store.transaction(|| {
                    if !self.store.get(&stamp)?.is_null() {
                        return Err("Lượt đã tồn tại".into());
                    }
                    self.store.put(&stamp, &report)?;
                    self.store.put(
                        &format!("{prefix}badge"),
                        &json!({"run":id,"partial":report["partial_delays_s"]}),
                    )?;
                    self.store.put(&latest, &json!(id))
                })?;
                last = id;
            }
            "bench_read" => {}
            _ => return Err("Sai yêu cầu".into()),
        }
        let selected = if op == "bench_read" && req.get("run").is_some() {
            req["run"]
                .as_u64()
                .filter(|n| *n > 0 && *n <= last)
                .ok_or("Lượt không tồn tại")?
        } else {
            last
        };
        let report = if selected > 0 {
            self.store.get(&format!("{prefix}{selected}"))?
        } else {
            V::Null
        };
        Ok(
            json!({"gen":self.generation,"id":tape.id,"symbol":tape.symbol,"prefs":prefs,
          "can_run":can_run,"horizons":HORIZONS_S,"latest":last,"report":report}),
        )
    }
}
