mod rehearsal;
mod comparison;
use super::*;
use std::os::unix::fs::OpenOptionsExt;
// Fingerprint the same bytes used to recompute a research run, in one pass.
struct ResearchFile(File, crc32fast::Hasher);
impl std::io::Read for ResearchFile {
    fn read(&mut self, buffer: &mut [u8]) -> std::io::Result<usize> {
        let n = std::io::Read::read(&mut self.0, buffer)?;
        self.1.update(&buffer[..n]);
        Ok(n)
    }
}
fn now_ms() -> Res<u64> {
    Ok(std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| "Lỗi đồng hồ")?
        .as_millis() as u64)
}
fn valid_at(v: &V, now: u64) -> bool {
    v["changed_ms"].as_u64().is_some_and(|t| t <= now)
        && v["expires_ms"].as_u64().is_some_and(|t| now < t)
}
fn active_only(mut state: V, now: u64) -> V {
    if let Some(m) = state.as_object_mut() {
        m.retain(|_, v| valid_at(v, now));
    }
    state
}
impl Store {
    // This path has no price reader. The only per-session inputs are the
    // registration, the byte count and a bounded technical coverage index.
    fn checkpoint(&self, items: &[V], plan: &V, now: u64) -> Res<V> {
        use trace_domain::market::journal::coverage::{Segment, Survey};
        let key = plan["key"].as_str().ok_or("Thiếu mã kế hoạch")?;
        let deadlines = plan["deadlines"].as_array().ok_or("Thiếu lịch")?;
        let start = plan["locked_ms"].as_u64().ok_or("Thiếu mốc khóa")?;
        let mask = plan["mask"].as_u64().ok_or("Thiếu kênh")?;
        let mut status = json!({"state":"scheduled","eligible":false});
        for (i, date) in deadlines.iter().enumerate() {
            let end = date.as_u64().ok_or("Sai lịch")?;
            let slot = format!("{key}-technical-{i}");
            let saved = self.get(&slot)?;
            if !saved.is_null() {
                status = saved
            } else if now < end {
                status["next"] = json!(end);
                break;
            } else {
                let h = plan["horizon_s"].as_u64().ok_or("Thiếu khung")?;
                let mut s = if let Some(span) = plan["registration"]["coverage_span_s"].as_u64() {
                    Survey::for_group(mask as u8, h, span)?
                } else {
                    Survey::new(mask as u8, h)?
                };
                let mut seals = vec![];
                let mut missing = 0;
                let mut ids = vec![];
                for v in items {
                    if v["plan"] != key
                        || v["purpose"] != plan["purpose"].as_str().unwrap_or("final")
                        || v["mask"] != mask
                    {
                        s.separate();
                        continue;
                    }
                    let id = v["id"].as_str().ok_or("Thiếu mã")?;
                    if id.parse::<u64>().map_err(|_| "Sai mốc")? > end {
                        continue;
                    }
                    let index = OpenOptions::new()
                        .read(true)
                        .custom_flags(libc::O_NOFOLLOW)
                        .open(self.root.join(format!("btc-{id}.m3cov")))
                        .ok()
                        .filter(|f| f.metadata().is_ok_and(|m| m.is_file() && m.len() <= 196608))
                        .and_then(|f| {
                            serde_json::from_reader::<_, V>(std::io::Read::take(f, 196608)).ok()
                        })
                        .and_then(|m| Segment::from_index(m, v["bytes"].as_u64()?, start, end));
                    if let Some(segment) = index {
                        let seal = crc32fast::hash(
                            segment
                                .technical(v["bytes"].as_u64().ok_or("Thiếu dung lượng")?)
                                .to_string()
                                .as_bytes(),
                        );
                        seals.push(seal);
                        s.push(segment)?;
                        ids.push(id)
                    } else {
                        missing += 1;
                        s.separate()
                    }
                }
                let counts = s.proposal_for_delays(
                    plan["alpha_bp"].as_u64().ok_or("Thiếu mức sai số")?,
                    plan["configurations"].as_u64().ok_or("Thiếu số cấu hình")?,
                    plan["execution"]["delays"]
                        .as_array()
                        .map_or(4, |a| a.len() as u64),
                )?;
                let enough = counts["files"].as_u64().unwrap_or(0)
                    >= plan["min_sessions"].as_u64().ok_or("Chưa khóa số phiên")?
                    && counts["coverage_ppm"].as_u64().unwrap_or(0)
                        >= plan["coverage_ppm"].as_u64().ok_or("Chưa khóa độ phủ")?;
                let state = if enough {
                    "covered"
                } else if i + 1 < deadlines.len() {
                    "reserve"
                } else {
                    "insufficient"
                };
                status = json!({"state":state,"deadline":end,"eligible":false,"sessions":counts["files"],
                     "coverage_ppm":counts["coverage_ppm"],"missing":missing,"ids":ids,"seals":seals});
                self.put(&slot, &status)?;
            }
            if status["state"] != "reserve" {
                break;
            }
        }
        Ok(status)
    }
    fn schedules(&self, items: &[V]) -> Res<Vec<V>> {
        let mut result = vec![];
        let index = self.get("m3-schedules")?;
        for key in index.as_array().into_iter().flatten() {
            let plan = self.get(key.as_str().ok_or("Sai lịch")?)?;
            let now = now_ms()?;
            if plan["purpose"] == "compare" {
                let options =
                    self.compare_options(plan["mask"].as_u64().ok_or("Thiếu kênh")?, now)?;
                if !plan["members"]
                    .as_array()
                    .is_some_and(|a| a.iter().all(|m| options.contains(m)))
                {
                    continue;
                }
            }
            let status = self.checkpoint(items, &plan, now)?;
            if !status["next"].is_null() {
                result.push(
                    json!({"key":key,"purpose":plan["purpose"].as_str().unwrap_or("final"),"mask":plan["mask"],"horizon":plan["horizon_s"],
                   "version":plan["version"],"next":status["next"]}),
                )
            }
        }
        Ok(result)
    }

    pub(super) fn captures(&self) -> Res<Vec<V>> {
        let mut items = vec![];
        let index = self.get("m3-journals")?;
        if index.is_null() {
            return Ok(items);
        }
        for v in index.as_array().ok_or("Lỗi chỉ mục nguồn")? {
            let id = v["id"].as_str().ok_or("Thiếu mã phiên lưu")?;
            if id.len() != 13 || !id.bytes().all(|x| x.is_ascii_digit()) {
                return Err("Sai mã phiên lưu".into());
            }
            if let Ok(md) = fs::symlink_metadata(self.root.join(format!("btc-{id}.m3log"))) {
                if md.is_file() {
                    let mut item = v.clone();
                    let lock = self.get(&format!("m3-purpose-{id}"))?;
                    if lock.is_null() && item.get("purpose").is_none() {
                        // Pre-149 captures can be replayed but never promoted.
                    } else if !matches!(
                        lock["purpose"].as_str(),
                        Some("research" | "final" | "shadow" | "compare")
                    ) || lock["purpose"] != item["purpose"]
                        || lock["mask"] != item["mask"]
                        || lock["plan"] != item["plan"]
                    {
                        return Err("Không khớp mục đích phiên".into());
                    }
                    item["bytes"] = json!(md.len());
                    items.push(item)
                }
            }
        }
        Ok(items)
    }
    fn parallel_lock(&self, items: &[V], r: &V, mut plan: V, quota: u64) -> Res<V> {
        let parent = plan["key"].as_str().ok_or("Thiếu nhóm")?.to_owned();
        let final_receipt = self.get(&format!("{parent}-receipt"))?;
        let ids = final_receipt["result"]["shadow_candidates"]
            .as_array()
            .filter(|a| !a.is_empty())
            .ok_or("Chưa có ứng viên qua tập cuối")?;
        let key = format!("{parent}-shadow");
        if r["ack"] != "LOCK_SHADOW"
            || r["preview"] != plan
            || !self.get(&key)?.is_null()
            || final_receipt["state"] != "complete"
        {
            return Err("Không thể đăng ký lại hoặc thay lịch đã khóa".into());
        }
        let now = now_ms()?;
        let mut prev = now;
        for t in r["deadlines"]
            .as_array()
            .filter(|v| (1..=2).contains(&v.len()))
            .ok_or("Thiếu lịch chạy song song")?
        {
            prev = t
                .as_u64()
                .filter(|&n| n > prev && n < 253402300800000)
                .ok_or("Hạn chính và dự phòng phải ở tương lai, theo thứ tự")?;
        }
        if now < final_receipt["opened_ms"].as_u64().ok_or("Thiếu mốc mở")? {
            return Err("Đồng hồ lùi".into());
        }
        let active = self.schedules(items)?;
        if active
            .iter()
            .any(|x| x["mask"] == plan["mask"] && x["horizon"] == plan["horizon_s"])
        {
            return Err("Lịch cùng phạm vi đang chạy".into());
        }
        let mut keys: Vec<_> = active.into_iter().map(|v| v["key"].clone()).collect();
        keys.push(json!(key));
        plan.as_object_mut().unwrap().remove("technical");
        plan["parent"] = json!(parent);
        plan["purpose"] = json!("shadow");
        plan["key"] = json!(key);
        plan["finalists"] = json!(ids);
        plan["locked_ms"] = json!(now);
        plan["deadlines"] = r["deadlines"].clone();
        if self
            .used()?
            .saturating_add(plan.to_string().len() as u64 + 32768)
            > quota
        {
            return Err("Thiếu chỗ lưu".into());
        }
        self.transaction(|| {
            self.put(&key, &plan)?;
            self.put("m3-schedules", &json!(keys))
        })?;
        Ok(json!({"shadow":plan}))
    }
    fn display_change(&self, prefix: &str, r: &V, shadow: &V) -> Res<V> {
        let basis = r["basis"]
            .as_str()
            .filter(|s| matches!(*s, "trade" | "mid"))
            .ok_or("Sai cơ sở")?;
        let name = format!("{prefix}-display");
        let mut state = self.get(&name)?;
        if state != r["expected"] || shadow["purpose"] != "shadow" {
            return Err("Danh sách đã thay đổi".into());
        }
        let key = shadow["key"].as_str().ok_or("Thiếu lượt")?;
        let now = now_ms()?;
        let slot = &state[basis];
        let next = if r["ack"] == "ROLLBACK_DISPLAY" {
            let old = &slot["previous"];
            if !valid_at(old, now) || !valid_at(slot, now) || slot["key"] != key {
                return Err("Không có phiên bản hợp lệ để quay lại".into());
            }
            let mut restored = old.clone();
            restored["reason"] = json!("rollback");
            restored["changed_ms"] = json!(now);
            restored
        } else {
            let saved = self.get(&format!("{key}-receipt"))?;
            let review = &saved["reviews"][basis];
            if r["ack"] != "APPROVE_FIRST"
                || review["state"] != "review"
                || valid_at(slot, now)
                || (!slot.is_null()
                    && (slot["key"] == key
                        || shadow["locked_ms"].as_u64().unwrap_or(0)
                            < slot["expires_ms"].as_u64().unwrap_or(u64::MAX)))
                || !review["choices"]
                    .as_array()
                    .is_some_and(|v| v.contains(&r["id"]))
            {
                return Err("Chưa đủ điều kiện duyệt lần đầu".into());
            }
            let duration = r["valid_minutes"]
                .as_u64()
                .filter(|n| *n > 0)
                .and_then(|n| n.checked_mul(60000))
                .ok_or("Nhập số phút hiệu lực nguyên dương")?;
            Self::display_record(shadow, basis, &r["id"], now, &V::Null, duration)?
        };
        state[basis] = next;
        self.transaction(|| {
            self.put(&name, &state)?;
            self.put(&format!("{key}-display-{basis}-{now}"), &state[basis])
        })?;
        Ok(json!({"display":state}))
    }
    fn display_record(
        plan: &V,
        basis: &str,
        id: &V,
        now: u64,
        previous: &V,
        duration: u64,
    ) -> Res<V> {
        let rule = plan["registration"]["candidates"]
            .as_array()
            .and_then(|v| v.iter().find(|r| r["basis"] == basis && r["id"] == *id))
            .ok_or("Sai ứng viên")?;
        let expires = now
            .checked_add(duration)
            .filter(|n| *n < 253402300800000 && *n > now)
            .ok_or("Thời hạn không hợp lệ")?;
        let mut backup = previous.clone();
        if let Some(v) = backup.as_object_mut() {
            v.remove("previous");
        }
        Ok(
            json!({"duration_ms":duration,"expires_ms":expires,"key":plan["key"],"version":plan["version"],"rule":rule,"changed_ms":now,"previous":backup,
            "tick_e8":plan["registration"]["tick_e8"],"reason":if previous.is_null(){"owner_approved"}else{"beat_standard_and_incumbent"}}),
        )
    }
    fn open_group(&self, items: &[V], plan: &V, r: &V, quota: u64) -> Res<V> {
        use trace_domain::market::journal::{inspect_for_score, settlement::Group};
        let key = plan["key"].as_str().ok_or("Chưa có lịch đăng ký")?;
        let receipt = format!("{key}-receipt");
        let technical = &plan["technical"];
        if plan["status"] != "locked"
            || technical["state"] != "covered"
            || plan["source"] != "BINANCE_SPOT"
            || plan["symbol"] != "BTCUSDT"
            || plan["registration"]["scoring"] != "spot-v1"
            || r["ack"]
                != if plan["purpose"] == "compare" {
                    "OPEN_COMPARE_ONCE"
                } else if plan["purpose"] == "shadow" {
                    "OPEN_SHADOW_ONCE"
                } else {
                    "OPEN_FINAL_ONCE"
                }
            || r["preview"] != *plan
            || !self.get(&receipt)?.is_null()
        {
            return Err("Cần xác nhận đúng nhóm chưa mở, đã khóa và đủ độ phủ".into());
        }
        let reserve = if plan["purpose"] == "compare" {
            plan["comparisons"]
                .as_u64()
                .unwrap_or(0)
                .saturating_mul(1024)
                .max(1_048_576)
        } else {
            1_048_576
        };
        if self.used()?.saturating_add(reserve) > quota {
            return Err("Thiếu dung lượng lưu kết quả".into());
        }
        let mut scorer = Group::new(plan)?;
        let ids = technical["ids"].as_array().ok_or("Thiếu phiên")?;
        let seals = technical["seals"]
            .as_array()
            .filter(|v| v.len() == ids.len() && !v.is_empty())
            .ok_or("Thiếu dấu kiểm tra")?;
        let mut reads = vec![];
        let mut prior = None;
        for (n, (idx, item)) in items
            .iter()
            .enumerate()
            .filter(|(_, it)| ids.contains(&it["id"]))
            .enumerate()
        {
            let id = item["id"].as_str().ok_or("Thiếu mã")?;
            if ids.get(n) != Some(&item["id"])
                || item["plan"] != key
                || item["purpose"] != plan["purpose"].as_str().unwrap_or("final")
                || item["mask"] != plan["mask"]
            {
                return Err("Sai phạm vi tập cuối".into());
            }
            let metadata = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW)
                .open(self.root.join(format!("btc-{id}.m3cov")))
                .map_err(io)?;
            let index: V = serde_json::from_reader(std::io::Read::take(metadata, 196608))
                .map_err(|_| "Chỉ mục không đọc được")?;
            if seals[n] != crc32fast::hash(index.to_string().as_bytes())
                || index["bytes"] != item["bytes"]
            {
                return Err("Chỉ mục đã thay đổi".into());
            }
            reads.push((
                id,
                item["bytes"].as_u64().ok_or("Thiếu kích thước")?,
                prior != Some(idx),
                seals[n].clone(),
            ));
            prior = Some(idx + 1);
        }
        if reads.len() != ids.len() {
            return Err("Thiếu tệp tập cuối".into());
        }
        // Durable before the first price byte. On interruption, never retry
        // a subset, and never substitute a different session.
        let mut saved =
            json!({"state":"consumed","key":key,"opened_ms":now_ms()?,"approved":false});
        self.transaction(|| {
            if !self.get(&receipt)?.is_null() {
                return Err("Tập đã mở".into());
            }
            self.put(&receipt, &saved)
        })?;
        cut("sealed_after_receipt")?;
        for (id, bytes, separate, seal) in reads {
            if separate {
                scorer.separate()
            }
            let file = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW)
                .open(self.root.join(format!("btc-{id}.m3log")))
                .map_err(io)?;
            let (frame, segment) = inspect_for_score(file)?;
            if frame["source"] != "BINANCE_SPOT"
                || frame["symbol"] != "BTCUSDT"
                || crc32fast::hash(segment.technical(bytes).to_string().as_bytes()) != seal
            {
                return Err("Không khớp chỉ mục. Tập đã mở, cần tập mới.".into());
            }
            scorer.push(segment)?;
        }
        saved["result"] = scorer.finish();
        if plan["purpose"] == "compare" {
            saved["frames"] = trace_domain::market::journal::ranking::compare_frames(
                plan,
                saved["result"]["cases"].as_array().ok_or("Thiếu kết quả")?,
            )?;
        }
        saved["state"] = json!("complete");
        if plan["purpose"] == "shadow" {
            use trace_domain::market::journal::ranking::rank;
            let name = format!(
                "coverage-BTCUSDT-{}-{}-display",
                plan["mask"], plan["horizon_s"]
            );
            let mut display = self.get(&name)?;
            let mut reviews = rank(plan, &saved["result"])?;
            let now = now_ms()?;
            for basis in ["trade", "mid"] {
                if reviews[basis].is_null() {
                    continue;
                }
                let current = active_only(display.clone(), now);
                if current[basis] != plan["registration"]["incumbents"][basis]
                    || (!display[basis].is_null()
                        && current[basis].is_null()
                        && plan["locked_ms"].as_u64() < display[basis]["expires_ms"].as_u64())
                {
                    reviews[basis]["state"] = json!("stale");
                } else if reviews[basis]["state"] == "upgrade" {
                    display[basis] = Self::display_record(
                        plan,
                        basis,
                        &reviews[basis]["choices"][0],
                        now,
                        &display[basis],
                        display[basis]["duration_ms"]
                            .as_u64()
                            .ok_or("Thiếu hiệu lực")?,
                    )?;
                }
            }
            saved["reviews"] = reviews;
            self.transaction(|| {
                self.put(&name, &display)?;
                self.put(&receipt, &saved)
            })?;
        } else {
            self.put(&receipt, &saved)?;
        }
        Ok(json!({"receipt":self.get(&receipt)?}))
    }
    fn coverage(&self, items: &[V], r: &V, quota: u64) -> Res<V> {
        use trace_domain::market::journal::{coverage::Survey, inspect};
        let mask = r["mask"]
            .as_u64()
            .filter(|x| (1..=7).contains(x))
            .ok_or("Thiếu kênh")?;
        let h = r["horizon_s"].as_u64().ok_or("Thiếu thời hạn")?;
        let mut survey = Survey::new(mask as u8, h)?;
        let prefix = format!("coverage-BTCUSDT-{mask}-{h}");
        let version = self.get(&prefix)?.as_u64().unwrap_or(0);
        if matches!(
            r["op"].as_str(),
            Some("archive_plan" | "archive_open" | "archive_parallel" | "archive_display")
        ) {
            let current = r["version"].as_u64().unwrap_or(version);
            if current > version {
                return Err("Sai phiên bản".into());
            }
            let key = format!("{prefix}-{current}");
            let mut plan = self.get(&key)?;
            if !plan["deadlines"].is_null() {
                plan["technical"] = self.checkpoint(items, &plan, now_ms()?)?
            }
            let mut shadow = self.get(&format!("{key}-shadow"))?;
            if r["op"] == "archive_parallel"
                && active_only(self.get(&format!("{prefix}-display"))?, now_ms()?)
                    != plan["registration"]["incumbents"]
            {
                return Err("Quy tắc đối chiếu đã đổi hoặc hết hạn. Lập kế hoạch mới.".into());
            }
            if r["op"] == "archive_parallel" {
                return self.parallel_lock(items, r, plan, quota);
            }
            if r["op"] == "archive_display" {
                return self.display_change(&prefix, r, &shadow);
            }
            if !shadow.is_null() {
                shadow["technical"] = self.checkpoint(items, &shadow, now_ms()?)?
            }
            if r["op"] == "archive_open" {
                let target = if r["ack"] == "OPEN_SHADOW_ONCE" {
                    &shadow
                } else {
                    &plan
                };
                return self.open_group(items, target, r, quota);
            }
            return Ok(
                json!({"plan":plan,"latest":version,"receipt":self.get(&format!("{key}-receipt"))?,
                "shadow":shadow,"follow":self.get(&format!("{key}-shadow-receipt"))?,"display":self.get(&format!("{prefix}-display"))?,
                "profile":self.response_profile("BTCUSDT")?}),
            );
        }
        let find = |key: &V| {
            items
                .iter()
                .position(|v| v["id"] == *key && v["mask"] == mask && v["purpose"] == "research")
                .ok_or("Cần chọn đúng phiên nghiên cứu")
        };
        let first = find(&r["first"])?;
        let last = find(&r["last"])?;
        if last < first {
            return Err("Phiên cuối phải sau phiên đầu".into());
        }
        use trace_domain::market::journal::registration::{freeze, Walk};
        let is_walk = r["op"] == "archive_walk";
        let request = &r["registration"];
        let requested = !request.is_null();
        let prefs = self.get("bench-pref-BTCUSDT")?;
        let standard = prefs["standard_s"].as_u64().unwrap_or(300);
        let span = if request["quantity"].is_null()
            || request["stop_ppm"].is_null()
            || request["costs"].is_null()
        {
            h
        } else {
            h.max(standard)
        };
        if requested {
            survey = Survey::for_group(mask as u8, h, span)?
        }
        let count = items[first..=last]
            .iter()
            .filter(|v| v["mask"] == mask && v["purpose"] == "research")
            .count();
        let mut walk = if is_walk || requested {
            Some(Walk::new(mask as u8, h, count)?)
        } else {
            None
        };
        let mut records = vec![];
        for item in &items[first..=last] {
            if item["mask"] != mask || item["purpose"] != "research" {
                if let Some(w) = walk.as_mut() {
                    w.separate()
                }
                survey.separate();
                continue;
            }
            let id = item["id"].as_str().ok_or("Lỗi chỉ mục")?;
            let f = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW)
                .open(self.root.join(format!("btc-{id}.m3log")))
                .map_err(io)?;
            let mut reader = ResearchFile(f, crc32fast::Hasher::new());
            let (v, segment) = inspect(&mut reader, 4_200_000)?;
            if v["source"] != "BINANCE_SPOT"
                || v["symbol"] != "BTCUSDT"
                || v["frame"]["mask"] != mask
            {
                return Err("Dữ liệu sai nguồn hoặc kênh".into());
            }
            if let Some(w) = walk.as_mut() {
                w.push(&segment)?
            }
            survey.push(segment)?;
            records.push(json!([
                id,
                item["bytes"],
                v["records"],
                v["origin"],
                v["at"],
                reader.1.finalize()
            ]));
        }
        let mut evidence = V::Null;
        if let Some(w) = walk {
            let summary = w.finish()?;
            let key = "research-BTCUSDT";
            let record = json!({"source":"BINANCE_SPOT","symbol":"BTCUSDT","purpose":"research",
                "records":records,"walk":summary});
            if is_walk {
                let run = self
                    .get(key)?
                    .as_u64()
                    .unwrap_or(0)
                    .checked_add(1)
                    .ok_or("Vượt số lượt")?;
                let id = format!("{key}-{run}");
                if !self.get(&id)?.is_null()
                    || self
                        .used()?
                        .saturating_add(record.to_string().len() as u64 + 32768)
                        > quota
                {
                    return Err("Không lưu được lượt nghiên cứu".into());
                }
                self.transaction(|| {
                    self.put(&id, &record)?;
                    self.put(key, &json!(run))
                })?;
                return Ok(json!({"run":run,"walk":summary}));
            }
            let id = request["run"]
                .as_u64()
                .filter(|n| *n != 0)
                .ok_or("Thiếu lượt kiểm tra")?;
            if self.get(&format!("{key}-{id}"))? != record {
                return Err("Phạm vi hoặc dữ liệu khác lượt kiểm tra. Hãy kiểm tra lại.".into());
            }
            evidence = summary;
        }
        let alpha = r["alpha_bp"]
            .as_u64()
            .filter(|x| (1..10000).contains(x))
            .ok_or("Nhập sai số từ 0,01 đến 99,99%")?;
        let margin = r["margin_milli_r"]
            .as_u64()
            .filter(|x| (1..=1_000_000_000).contains(x))
            .ok_or("Nhập mức cải thiện dương theo bước 0,001 R")?;
        let configs = r["configurations"]
            .as_u64()
            .filter(|x| (1..=10000).contains(x))
            .ok_or("Nhập số cấu hình dự kiến từ 1 đến 10000")?;
        let rule =
            trace_domain::evaluation::eligibility::lock(r, &self.response_profile("BTCUSDT")?)?;
        let incumbents = active_only(self.get(&format!("{prefix}-display"))?, now_ms()?);
        let extra = if requested {
            evidence["rules"]
                .as_array()
                .into_iter()
                .flatten()
                .filter(|v| {
                    request["ids"]
                        .as_array()
                        .is_some_and(|ids| ids.contains(&v["id"]))
                })
                .filter(|v| {
                    let old = &incumbents[v["basis"].as_str().unwrap_or("")]["rule"]["id"];
                    !old.is_null() && *old != v["id"]
                })
                .count() as u64
        } else {
            0
        };
        let mut plan = survey.proposal_for_delays(
            alpha,
            configs + extra,
            rule["delays"].as_array().unwrap().len() as u64,
        )?;
        if requested {
            let mut registration = freeze(request, &evidence, configs)?;
            plan["configurations"] = json!(configs);
            registration["incumbents"] = incumbents;
            registration["direct_comparisons"] = json!(extra);
            registration["standard_s"] = json!(standard);
            registration["coverage_span_s"] = json!(span);
            let seconds = plan["seconds"].as_u64().unwrap_or(0).max(1);
            let files = plan["files"].as_u64().unwrap_or(0);
            let length = plan["horizon_s"].as_u64().ok_or("Thiếu thời hạn")?;
            registration["block_sessions"] =
                json!(2_u64.max(((length + 1) * files).div_ceil(seconds)));
            plan["coverage_window_s"] = json!(length);
            plan["horizon_s"] = json!(h);
            registration["personal_s"] = prefs["personal_s"].clone();
            registration["slippage_basis"] = evidence["slippage"].clone();
            plan["registration"] = registration;
        }
        plan["execution"] = rule;
        plan["source"] = json!("BINANCE_SPOT");
        plan["symbol"] = json!("BTCUSDT");
        plan["margin_milli_r"] = json!(margin);
        plan["research"] = json!(records);
        let index = version.checked_add(1).ok_or("Vượt số kế hoạch")?;
        plan["version"] = json!(index);
        plan["key"] = json!(format!("{prefix}-{index}"));
        let mut prev = now_ms()?;
        for deadline in r["deadlines"]
            .as_array()
            .filter(|a| (1..=2).contains(&a.len()))
            .ok_or("Cần lịch đánh giá")?
        {
            prev = deadline
                .as_u64()
                .filter(|t| *t > prev && *t < 253402300800000)
                .ok_or("Nhập hạn tương lai, dự phòng sau hạn chính")?;
        }
        plan["deadlines"] = r["deadlines"].clone();
        if r["op"] == "archive_lock" {
            if plan["status"] != "preview" || r["preview"] != plan || r["ack"] != "LOCK_COVERAGE" {
                return Err("Không đủ bằng chứng hoặc kế hoạch đã thay đổi. Kiểm tra lại.".into());
            }
            if self
                .used()?
                .saturating_add(plan.to_string().len() as u64 + 32768)
                > quota
            {
                return Err("Thiếu chỗ lưu kế hoạch".into());
            }
            plan["status"] = json!("locked");
            plan["locked_ms"] = json!(std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map_err(|_| "clock")?
                .as_millis() as u64);
            if plan["locked_ms"].as_u64() >= plan["deadlines"][0].as_u64() {
                return Err("Đã qua hạn chính".into());
            }
            let key = format!("{prefix}-{index}");
            let active = self.schedules(items)?;
            if active
                .iter()
                .any(|v| v["mask"] == mask && v["horizon"] == h)
            {
                return Err("Lịch cùng phạm vi đang khóa".into());
            }
            let mut keys: Vec<_> = active.into_iter().map(|x| x["key"].clone()).collect();
            keys.push(json!(key));
            self.transaction(|| {
                self.put("m3-schedules", &json!(keys))?;
                if !self.get(&key)?.is_null() {
                    return Err("Kế hoạch đã tồn tại".into());
                }
                self.put(&key, &plan)?;
                self.put(&prefix, &json!(index))
            })?;
        }
        Ok(json!({"plan":plan}))
    }
    pub(crate) fn archive(&self, r: &V, quota: u64) -> Res<V> {
        let op = r["op"].as_str().ok_or("Lỗi thao tác")?;
        if op == "archive_rules" {
            let mask = r["mask"]
                .as_u64()
                .filter(|&n| (1..=7).contains(&n))
                .ok_or("Thiếu kênh")?;
            let mut list = vec![];
            for h in trace_domain::evaluation::HORIZONS_S {
                let state = self.get(&format!("coverage-BTCUSDT-{mask}-{h}-display"))?;
                for basis in ["trade", "mid"] {
                    let v = &state[basis];
                    if !valid_at(v, now_ms()?) {
                        continue;
                    }
                    list.push(
                        json!({"basis":basis,"id":v["rule"]["id"],"tick":v["tick_e8"],
                        "horizon_s":h,"version":v["version"],"expires_ms":v["expires_ms"]}),
                    );
                }
            }
            let compared = self.active_frames(mask)?;
            return Ok(
                json!({"rules":list,"frames":compared["frames"],"execution":compared["execution"],"personal_s":self.get("bench-pref-BTCUSDT")?["personal_s"],"alerts":self.get("desk-BTCUSDT")?["alerts"]}),
            );
        }
        let mut items = self.captures()?;
        if op=="archive_live"{return self.live_book(&items,r,quota)}
        if op=="archive_paper"{return self.rehearse(&items,r,quota)}
        if op == "archive_compare" {
            return self.compare(&items, r, quota);
        }
        if matches!(
            op,
            "archive_plan"
                | "archive_parallel"
                | "archive_display"
                | "archive_open"
                | "archive_walk"
                | "archive_estimate"
                | "archive_lock"
        ) {
            return self.coverage(&items, r, quota);
        }
        if op == "archive_begin" {
            let purpose = r["purpose"]
                .as_str()
                .filter(|v| matches!(*v, "research" | "final" | "shadow" | "compare"))
                .ok_or("Chọn mục đích trước khi lưu")?;
            let mask = r["mask"]
                .as_u64()
                .filter(|m| (1..=7).contains(m))
                .ok_or("Kênh sai")?;
            let selected = &r["plan"];
            if purpose == "compare" && selected.is_null() {
                return Err("Chọn lịch đa khung".into());
            }
            if !selected.is_null()
                && (!matches!(purpose, "final" | "shadow" | "compare")
                    || !self.schedules(&items)?.iter().any(|s| {
                        s["mask"] == mask && s["purpose"] == purpose && s["key"] == *selected
                    }))
            {
                return Err("Sai kế hoạch hoặc lịch đã kết thúc".into());
            }
            let wanted = r["limit"]
                .as_u64()
                .filter(|n| matches!(n, 16_777_216 | 67_108_864 | 268_435_456))
                .ok_or("Giới hạn sai")?;
            let limit = wanted.min(quota.saturating_sub(self.used()?).saturating_sub(1048576));
            if limit < 1048576 {
                return Err("Thiếu chỗ lưu. Hãy điều chỉnh hạn mức.".into());
            }
            let id = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map_err(|_| "clock")?
                .as_millis()
                .to_string();
            let name = format!("btc-{id}.m3log");
            let lock = format!("m3-purpose-{id}");
            if self.root.join(&name).exists() || !self.get(&lock)?.is_null() {
                return Err("Trùng phiên".into());
            }
            items.push(json!({"id":id,"origin":trace_domain::market::journal::iso(&id)?,"mask":mask,"pin":false,"archive":true,"purpose":purpose,"plan":selected}));
            self.transaction(|| {
                self.put(
                    &lock,
                    &json!({"purpose":purpose,"mask":mask,"plan":selected}),
                )?;
                self.put("m3-journals", &json!(items))
            })?;
            return Ok(json!({"name":name,"limit":limit}));
        }
        if op == "archive_list" {
            return Ok(json!({"items":items,"schedules":self.schedules(&items)?}));
        }
        let i = items
            .iter()
            .position(|v| v["id"] == r["key"])
            .ok_or("Không tìm thấy phiên Binance")?;
        let path = self.root.join(format!(
            "btc-{}.m3log",
            r["key"].as_str().ok_or("Thiếu mã")?
        ));
        match op {
            "archive_replay" | "archive_readiness" | "archive_liquidity" => {
                let purpose = items[i]["purpose"].as_str();
                if !matches!(purpose, Some("research") | None)
                    || (op != "archive_replay" && purpose != Some("research"))
                {
                    return Err("Không mở phiên này để nghiên cứu".into());
                }
                let file = OpenOptions::new()
                    .read(true)
                    .custom_flags(libc::O_NOFOLLOW)
                    .open(path)
                    .map_err(io)?;
                let ms = if op != "archive_replay" {
                    4_200_000
                } else {
                    r["ms"]
                        .as_u64()
                        .filter(|x| *x <= 4_200_000)
                        .ok_or("Sai mốc")?
                };
                let data = trace_domain::market::journal::replay(file, ms)?;
                if data["frame"]["mask"] != items[i]["mask"] {
                    return Err("Sai kênh lưu".into());
                }
                if op == "archive_liquidity" {
                    let prefs = self.get("bench-pref-BTCUSDT")?;
                    let standard = prefs["standard_s"].as_u64().unwrap_or(300);
                    let profile = self.response_profile("BTCUSDT")?;
                    let rule = trace_domain::evaluation::eligibility::lock(r, &profile)?;
                    return Ok(trace_domain::market::journal::liquidity::study(
                        &data, r, standard, &rule,
                    )?);
                }
                if op == "archive_readiness" {
                    return Ok(trace_domain::market::journal::readiness(&data)?);
                }
                return Ok(data);
            }
            "archive_delete" if r["confirm"] == true && items[i]["pin"] == false => {
                let meta = path.with_extension("m3cov");
                fs::remove_file(path).map_err(io)?;
                match fs::remove_file(meta) {
                    Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(io(e)),
                    _ => (),
                }
                items.remove(i);
            }
            "archive_pin" if r["expected"] == items[i]["pin"] => {
                items[i]["pin"] = json!(items[i]["pin"] != true);
            }
            _ => return Err("Hãy bỏ ghim và kiểm tra lại phiên đã chọn".into()),
        }
        self.put("m3-journals", &json!(items))?;
        Ok(json!({"items":items}))
    }
}
