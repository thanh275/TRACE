use super::*;
use trace_domain::evaluation::HORIZONS_S;

fn compatible(p: &V, q: &V) -> bool {
    let (a, b) = (&p["registration"], &q["registration"]);
    [
        "tick_e8",
        "standard_s",
        "sizing",
        "policy",
        "method",
        "scoring",
    ]
    .iter()
    .all(|&k| a[k] == b[k])
        && ["fees", "slippage"]
            .iter()
            .all(|&k| a["costs"][k] == b["costs"][k])
        && ["delays", "required"]
            .iter()
            .all(|&k| p["execution"][k] == q["execution"][k])
}

fn personal_current(plan: &V, prefs: &V) -> bool {
    plan["registration"]["personal_s"] == prefs["personal_s"]
        && plan["personal_revision"] == prefs["personal_revision"]
}
impl Store {
    pub(super) fn compare_options(&self, mask: u64, now: u64) -> Res<Vec<V>> {
        let mut options = vec![];
        for h in HORIZONS_S {
            let state = self.get(&format!("coverage-BTCUSDT-{mask}-{h}-display"))?;
            for basis in ["mid", "trade"] {
                let mut v = state[basis].clone();
                if valid_at(&v, now) {
                    v.as_object_mut().unwrap().remove("previous");
                    v["horizon_s"] = json!(h);
                    v["basis"] = json!(basis);
                    options.push(v)
                }
            }
        }
        Ok(options)
    }
    pub(super) fn active_frames(&self, mask: u64) -> Res<V> {
        let prefix = format!("compare-BTCUSDT-{mask}");
        let Some(version) = self.get(&prefix)?.as_u64() else {
            return Ok(V::Null);
        };
        let key = format!("{prefix}-{version}");
        let plan = self.get(&key)?;
        if !personal_current(&plan, &self.get("bench-pref-BTCUSDT")?) {
            return Ok(V::Null);
        }
        let options = self.compare_options(mask, now_ms()?)?;
        let members = plan["members"].as_array().ok_or("Thiếu danh sách")?;
        if !members.iter().all(|m| options.contains(m)) {
            return Ok(V::Null);
        }
        let receipt = self.get(&format!("{key}-receipt"))?;
        if receipt["state"] != "complete" {
            return Ok(V::Null);
        }
        Ok(json!({"key":key,"mask":mask,"personal_s":plan["registration"]["personal_s"],"registration":plan["registration"],"frames":receipt["frames"],"execution":plan["execution"]}))
    }
    pub(super) fn compare(&self, items: &[V], r: &V, quota: u64) -> Res<V> {
        let mask = r["mask"]
            .as_u64()
            .filter(|m| (1..=7).contains(m))
            .ok_or("Sai kênh")?;
        let now = now_ms()?;
        let options = self.compare_options(mask, now)?;
        let prefix = format!("compare-BTCUSDT-{mask}");
        let latest = self.get(&prefix)?.as_u64().unwrap_or(0);
        let pref_key = "bench-pref-BTCUSDT";
        let mut prefs = self.get(pref_key)?;
        if prefs.is_null() {
            prefs = json!({"standard_s":300,"revision":0,"personal_s":null})
        }
        if r["action"] == "personal" {
            if r["expected"] != prefs || r["ack"] != "SET_PERSONAL" || r.get("seconds").is_none() {
                return Err("Kiểm tra lại khung cá nhân".into());
            }
            crate::benchmark::update_pref(&mut prefs, "personal_s", &r["seconds"])?;
            self.put(pref_key, &prefs)?;
            return Ok(json!({"prefs":prefs}));
        }
        let selected = if r["action"] == "read" {
            r["version"].as_u64().unwrap_or(latest)
        } else {
            latest
        };
        if selected > latest || selected == 0 && latest > 0 {
            return Err("Sai phiên bản".into());
        }
        let key = format!("{prefix}-{selected}");
        let mut last = self.get(&key)?;
        let receipt = self.get(&format!("{key}-receipt"))?;
        let mut current = false;
        if latest > 0 {
            last["technical"] = self.checkpoint(items, &last, now)?;
            current = last["members"]
                .as_array()
                .is_some_and(|a| a.iter().all(|m| options.contains(m)));
        }
        match r["action"].as_str() {
            Some("read") => {
                return Ok(
                    json!({"prefs":prefs,"latest":latest,"personal_current":personal_current(&last,&prefs),"options":options,"plan":last,"receipt":receipt,"current":current}),
                )
            }

            Some("open") if current => return self.open_group(items, &last, r, quota),
            Some("preview" | "lock") => {}
            _ => return Err("Lượt không còn hiệu lực".into()),
        }
        if current
            && personal_current(&last, &prefs)
            && receipt.is_null()
            && last["technical"]["state"] != "insufficient"
        {
            return Err("Còn lượt đã khóa chưa kết thúc".into());
        }
        let hs = r["horizons"]
            .as_array()
            .filter(|v| {
                v.len() >= 2
                    && v.len() <= HORIZONS_S.len()
                    && v.windows(2).all(|w| w[0].as_u64() < w[1].as_u64())
            })
            .ok_or("Chọn ít nhất hai khung khác nhau theo thứ tự")?;
        let bases = r["bases"]
            .as_array()
            .filter(|v| matches!(v.len(), 1 | 2) && v.first() != v.get(1))
            .ok_or("Chọn cơ sở giá")?;
        let members: Vec<_> = options
            .iter()
            .filter(|x| hs.contains(&x["horizon_s"]) && bases.contains(&x["basis"]))
            .collect();
        if members.len() != hs.len() * bases.len() {
            return Err("Thiếu quy tắc còn hiệu lực cho khung đã chọn".into());
        }
        let version = latest + 1;
        let key = format!("{prefix}-{version}");
        let h = hs.last().unwrap().as_u64().ok_or("Sai khung")?;
        let mut plan = json!({"source":"BINANCE_SPOT","symbol":"BTCUSDT","mask":mask,"key":key,"version":version,"purpose":"compare","status":"preview","members":members,"horizon_s":h,"configurations":members.len(),"deadlines":r["deadlines"]});
        let mut candidates = vec![];
        for (i, m) in members.iter().enumerate() {
            let p = self.get(m["key"].as_str().ok_or("Thiếu lượt gốc")?)?;
            let g = &p["registration"];
            if p["purpose"] != "shadow"
                || p["source"] != plan["source"]
                || p["symbol"] != plan["symbol"]
                || p["mask"] != mask
                || p["horizon_s"] != m["horizon_s"]
                || g["direction_only"] != false
                || !g["candidates"]
                    .as_array()
                    .is_some_and(|cs| cs.contains(&m["rule"]))
            {
                return Err("Sai phạm vi duyệt".into());
            }
            if i == 0 {
                plan["registration"] = json!({});
                for k in [
                    "tick_e8",
                    "standard_s",
                    "sizing",
                    "costs",
                    "policy",
                    "method",
                    "scoring",
                    "direction_only",
                ] {
                    plan["registration"][k] = g[k].clone()
                }
                plan["execution"] = p["execution"].clone();
            } else if !compatible(&plan, &p) {
                return Err("Khác chuẩn, rủi ro, chi phí hoặc độ trễ".into());
            }
            for k in ["min_sessions", "coverage_ppm", "margin_milli_r", "alpha_bp"] {
                let n = p[k].as_u64().ok_or("Thiếu tiêu chí")?;
                let old = plan[k].as_u64().unwrap_or(n);
                plan[k] = json!(if k == "alpha_bp" {
                    old.min(n)
                } else {
                    old.max(n)
                });
            }
            for k in ["main_bp", "standard_bp"] {
                let n = p["execution"][k].as_u64().ok_or("Thiếu ngưỡng")?;
                plan["execution"][k] = json!(n.max(plan["execution"][k].as_u64().unwrap_or(0)));
            }
            plan["registration"]["block_sessions"] = json!(g["block_sessions"]
                .as_u64()
                .ok_or("Thiếu cỡ khối")?
                .max(plan["registration"]["block_sessions"].as_u64().unwrap_or(0)));
            candidates.push(&m["rule"]);
        }
        let span = h.max(
            plan["registration"]["standard_s"]
                .as_u64()
                .ok_or("Thiếu chuẩn")?,
        );
        let personal = prefs["personal_s"].as_u64();
        plan["registration"]["personal_s"] = prefs["personal_s"].clone();
        plan["personal_revision"] = prefs["personal_revision"].clone();
        let extra = members
            .iter()
            .filter(|m| personal.is_some() && m["horizon_s"] != prefs["personal_s"])
            .count();
        let span = span.max(personal.unwrap_or(0));
        plan["registration"]["coverage_span_s"] = json!(span);
        plan["registration"]["candidates"] = json!(candidates);
        plan["comparisons"] = json!(
            (members.len() * (hs.len() - 1) + extra)
                * 4
                * plan["execution"]["delays"]
                    .as_array()
                    .ok_or("Thiếu trễ")?
                    .len()
        );
        let mut prev = now;
        for d in r["deadlines"]
            .as_array()
            .filter(|a| (1..=2).contains(&a.len()))
            .ok_or("Thiếu lịch")?
        {
            prev = d
                .as_u64()
                .filter(|t| {
                    *t > prev && members.iter().all(|m| Some(*t) < m["expires_ms"].as_u64())
                })
                .ok_or("Hạn phải tăng dần, ở tương lai và trước khi quy tắc hết hạn")?;
        }
        if r["action"] == "preview" {
            return Ok(json!({"plan":plan}));
        }
        if r["preview"] != plan || r["ack"] != "LOCK_COMPARE" {
            return Err("Xem lại danh sách và lịch trước khi khóa".into());
        }
        let mut keys: Vec<_> = self
            .schedules(items)?
            .into_iter()
            .map(|v| v["key"].clone())
            .collect();
        keys.retain(|k| *k != last["key"]);
        keys.push(json!(key));
        plan["locked_ms"] = json!(now_ms()?);
        plan["status"] = json!("locked");
        if plan["locked_ms"].as_u64() >= plan["deadlines"][0].as_u64()
            || self
                .used()?
                .saturating_add(plan.to_string().len() as u64 + 32768)
                > quota
        {
            return Err("Quá hạn hoặc thiếu dung lượng".into());
        }
        self.transaction(|| {
            self.put(&key, &plan)?;
            self.put(&prefix, &json!(version))?;
            self.put("m3-schedules", &json!(keys))
        })?;
        Ok(json!({"plan":plan}))
    }
}
