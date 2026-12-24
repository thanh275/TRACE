// User-selected instruments only. A tab never starts a feed or authorises orders.
use super::{json, App, Res, V};

const KEY: &str = "workspace-v1";
pub(super) const FRAMES: &[u64] = &[
    1, 3, 5, 10, 15, 30, 60, 180, 300, 900, 1800, 3600, 14400, 43200, 86400, 259200, 604800,
];

pub(super) fn pair(key: &str) -> &str {
    key.split_once('~').map_or(key, |v| v.0)
}
fn instrument(t: &V) -> &str {
    pair(t["key"].as_str().unwrap_or(""))
}
fn block_key(key: &str) -> Option<String> {
    let key = pair(key);
    key.strip_prefix("spot-")
        .map(String::from)
        .or_else(|| key.strip_prefix("futures-").map(|s| format!("um_{s}")))
        .or_else(|| key.strip_prefix("metal-").map(|s| format!("exm_{s}")))
        .or_else(|| key.strip_prefix("forex-").map(|s| format!("exf_{s}")))
}
// Old workspaces used slot 1. Binance quotes stay public across profiles.
fn source_slot(t: &V) -> u64 {
    if t["venue"] == "Exness" {
        t["apiSlot"].as_u64().unwrap_or(1)
    } else {
        0
    }
}
fn same_feed(a: &V, b: &V) -> bool {
    instrument(a) == instrument(b) && source_slot(a) == source_slot(b)
}
pub(super) fn market_key(t: &V) -> Res<String> {
    let key = t["key"]
        .as_str()
        .and_then(block_key)
        .ok_or("Mã không có nguồn nến")?;
    let slot = source_slot(t);
    Ok(if slot > 1 {
        format!("{key}_{slot}")
    } else {
        key
    })
}

fn tab(value: &V) -> Res<V> {
    let o = value.as_object().ok_or("Thiếu cấu hình")?;
    if o.keys().any(|k| {
        !matches!(
            k.as_str(),
            "product"
                | "symbol"
                | "account"
                | "apiSlot"
                | "capital"
                | "fundCurrency"
                | "fundAmount"
                | "fx"
                | "sellBp"
                | "flatFee"
                | "feeOrigin"
                | "leverage"
                | "swapLong"
                | "swapShort"
                | "maintenancePct"
                | "spreadCost"
                | "sampleMs"
                | "sampleTime"
                | "sampleWindow"
                | "sampleN"
                | "spreadBp"
                | "feeBp"
                | "slipBp"
                | "researchAlerts"
                | "risk"
                | "shared"
                | "frame"
                | "rrMode"
                | "rr"
                | "notify"
                | "paper"
        )
    }) {
        return Err("Cấu hình ngoài phạm vi".into());
    }
    for k in [
        "feeBp",
        "sellBp",
        "slipBp",
        "spreadCost",
        "spreadBp",
        "flatFee",
    ] {
        if !value[k].is_null()
            && !value[k]
                .as_f64()
                .is_some_and(|v| (0.0..=10000.0).contains(&v))
        {
            return Err("Phí hoặc trượt giá ngoài phạm vi".into());
        }
    }
    if (!value["feeOrigin"].is_null()
        && !matches!(
            value["feeOrigin"].as_str(),
            Some("manual" | "account" | "proSchedule" | "spotSchedule" | "umSchedule")
        ))
        || (!value["flatFee"].is_null()
            && (!value["feeBp"].is_null() || !value["sellBp"].is_null()))
        || value["feeBp"].is_null() && !value["sellBp"].is_null()
        || ["sampleMs", "sampleWindow", "sampleTime", "sampleN"]
            .iter()
            .any(|k| !value[*k].is_null() && value[*k].as_u64().is_none())
    {
        return Err("Chi phí không hợp lệ".into());
    }
    if !value["researchAlerts"].is_null() && !value["researchAlerts"].is_boolean() {
        return Err("Sai cài đặt nhắc".into());
    }
    let product = value["product"].as_str().ok_or("Thiếu sản phẩm")?;
    let symbol = value["symbol"].as_str().ok_or("Thiếu mã")?;
    let (market, currency, venue) = match product {
        "spot" | "futures" => ("crypto", "USDT", "Binance"),
        "metal" if matches!(symbol, "XAUUSD" | "XAGUSD" | "XPTUSD" | "XPDUSD") => {
            ("metal", "USD", "Exness")
        }
        "forex" if symbol.len() == 6 && !symbol.starts_with('X') => {
            ("forex", symbol.get(3..).ok_or("Sai mã Forex")?, "Exness")
        }
        _ => return Err("Sản phẩm chưa được hỗ trợ".into()),
    };
    if !symbol.ends_with(currency)
        || symbol.len() <= currency.len()
        || symbol.len() > 22
        || !symbol
            .bytes()
            .all(|x| x.is_ascii_uppercase() || (market == "crypto" && x.is_ascii_digit()))
        || symbol.strip_suffix(currency) == Some(currency)
    {
        return Err("Kiểm tra mã và đồng định giá".into());
    }
    if ["fundCurrency", "fundAmount", "fx"]
        .iter()
        .any(|k| o.contains_key(*k))
    {
        let unit = value["fundCurrency"]
            .as_str()
            .ok_or("Thiếu đồng tiền vốn")?;
        let fx = value["fx"]
            .as_f64()
            .filter(|v| *v > 0. && *v <= 1e12)
            .ok_or("Thiếu tỷ giá quy đổi")?;
        let amount = value["fundAmount"]
            .as_u64()
            .filter(|v| *v > 0 && *v <= 9_000_000_000_000_000)
            .ok_or("Sai vốn gốc")?;
        if !(3..=4).contains(&unit.len())
            || !unit.bytes().all(|x| x.is_ascii_uppercase())
            || (unit == currency && fx != 1.)
            || (amount as f64 / fx).round() as u64 != value["capital"].as_u64().unwrap_or(0)
        {
            return Err("Vốn quy đổi không khớp".into());
        }
    }
    if !matches!(value["capital"].as_u64(), Some(1..=100_000_000_000))
        || !matches!(value["risk"].as_u64(), Some(1..=10000))
        || !FRAMES.contains(&value["frame"].as_u64().unwrap_or(0))
        || !["shared", "paper", "notify"]
            .iter()
            .all(|k| value[k].is_boolean())
    {
        return Err("Kiểm tra vốn, rủi ro và khung thời gian".into());
    }
    match value["rrMode"].as_str() {
        Some("fixed" | "minimum") if matches!(value["rr"].as_u64(), Some(1..=100000)) => (),
        Some("auto") if value["rr"].is_null() => (),
        _ => return Err("Kiểm tra RR".into()),
    }
    let account = match o.get("account") {
        None => 1,
        Some(v) => v
            .as_u64()
            .filter(|n| (1..=99).contains(n))
            .ok_or("Sai tài khoản mô phỏng")?,
    };
    let slot = match o.get("apiSlot") {
        None => 1,
        Some(v) => v.as_u64().filter(|x| *x <= 99).ok_or("Sai hồ sơ API")?,
    };
    // Simulation ceilings only. No account leverage is requested or changed.
    let leverage = match o.get("leverage") {
        None => 1,
        Some(v) => v.as_u64().ok_or("Đòn bẩy phải là số nguyên")?,
    };
    for key in ["swapLong","swapShort"] {
        if !value[key].is_null() && (!matches!(product,"metal"|"forex") || !value[key].as_f64().is_some_and(|n|n.abs()<=100000.)) {
            return Err("Sai mức swap".into())
        }
    }
    if !value["maintenancePct"].is_null() && (product!="futures" || !value["maintenancePct"].as_f64().is_some_and(|p| p>0. && p<100./leverage.max(1) as f64)) {
        return Err("Tỷ lệ duy trì cần dương và thấp hơn tỷ lệ ký quỹ ban đầu".into())
    }
    let ceiling = match product {
        "spot" => 1,
        "futures" => 125,
        _ if currency != "USD" => 2000,
        _ => match value["capital"].as_u64().unwrap_or(0) {
            10_000_000.. => 500,
            3_000_000.. => 1000,
            _ => 2000,
        },
    };
    if leverage == 0 || leverage > ceiling {
        return Err(format!("Giới hạn đòn bẩy mô phỏng là {ceiling}×"));
    }
    for (name, instrument, bp) in [("spotSchedule","spot",10.), ("umSchedule","futures",5.)] {
        if value["feeOrigin"] == name && (product != instrument
            || value["feeBp"].as_f64() != Some(bp) || value["sellBp"].as_f64() != Some(bp)) {
            return Err("Sai biểu phí Binance".into());
        }
    }
    if value["feeOrigin"] == "proSchedule"
        && (venue != "Exness"
            || slot == 0
            || value["feeBp"].as_f64() != Some(0.)
            || value["sellBp"].as_f64() != Some(0.))
    {
        return Err("Sai biểu phí Pro".into());
    }
    if slot == 0 && value["feeOrigin"] == "account" {
        return Err("Chưa gắn tài khoản sàn".into());
    }
    let suffix = if account == 1 {
        String::new()
    } else {
        format!("~{account}")
    };
    let key = format!("{product}-{symbol}{suffix}");
    let wallet = if value["shared"] == true {
        format!("shared-{currency}{suffix}")
    } else {
        key.clone()
    };
    let mut result = value.clone();
    result["account"] = json!(account);
    result["apiSlot"] = json!(slot);
    result["key"] = json!(key);
    result["wallet"] = json!(wallet);
    result["currency"] = json!(currency);
    result["venue"] = json!(venue);
    result["market"] = json!(market);
    result["short"] = json!(product != "spot");
    Ok(result)
}

fn set_advisor(t: &mut V, r: &V) -> Res<()> {
    let mode = r["mode"]
        .as_str()
        .filter(|m| {
            matches!(
                *m,
                "off"
                    | "local"
                    | "cloud"
                    | "openai"
                    | "anthropic"
                    | "codex"
                    | "chatgpt"
                    | "claude"
                    | "antigravity"
            )
        })
        .ok_or("Sai chế độ")?;
    if mode != "off" && r["consent"] != "ADVISOR" {
        return Err("Cần chọn nhà cung cấp".into());
    }
    t["advisor"] = json!(mode);
    t["autoLocal"] = json!(matches!(mode, "local") && r["autoLocal"] == true);
    Ok(())
}
impl App {
    pub(super) fn space(&self, r: &V) -> Res<V> {
        let mut saved = self.store.get(KEY)?;
        if saved.is_null() {
            saved =
                json!({"config":{"revision":0,"active":null,"tabs":[],"closed":[]},"history":{}})
        }
        let mut w = saved["config"].clone();
        let revision = w["revision"].as_u64().ok_or("Lỗi phiên bản tab")?;
        if r["op"] == "minute_jobs" || r["op"] == "minute_page" {
            let until = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map_err(|_| "Sai giờ")?
                .as_secs()
                .saturating_sub(3)
                / 60
                * 60;
            let mut current = w["tabs"].take();
            let tabs = current.as_array_mut().ok_or("Không có tab")?;
            let ex_enabled = tabs
                .iter()
                .any(|t| t["venue"] == "Exness" && t["online"] == true);
            let mut jobs = vec![];
            let mut seen = std::collections::HashSet::new();
            for t in tabs.iter().filter(|t| t["online"] == true) {
                let start = t["next"].as_u64().ok_or("Thiếu mốc lịch sử")?;
                if start >= until || !seen.insert(market_key(t)?) {
                    continue;
                }
                let mut job = json!({"product":t["product"],"symbol":t["symbol"],"start":start,"revision":revision});
                if t["venue"] == "Exness" {
                    job["apiSlot"] = json!(source_slot(t));
                    job["end"] = json!(until.min(start + 500 * 60));
                }
                if r["op"] == "minute_page" && r["job"] == job {
                    let end = if t["venue"] == "Exness" {
                        let cap = job["end"].as_u64().ok_or("Thiếu khoảng")?;
                        r["through"]
                            .as_u64()
                            .filter(|n| *n > start && *n <= cap && n % 60 == 0)
                            .ok_or("Sai mốc Exness")?
                    } else {
                        until
                    };
                    let bars = r["bars"].as_array().ok_or("Sai dữ liệu")?;
                    let next = if t["venue"] == "Exness" && bars.is_empty() {
                        end
                    } else {
                        let stored = self.store.append_minutes(
                            &market_key(t)?,
                            start,
                            end,
                            bars,
                            self.quota,
                            self.id(),
                        )?;
                        if t["venue"] == "Exness" {
                            end
                        } else {
                            stored
                        }
                    };
                    let fresh = bars
                        .last()
                        .and_then(|b| b[0].as_u64())
                        .is_some_and(|b| b + 60 == until);
                    let symbol = (instrument(t).to_owned(), source_slot(t));
                    let mut active = vec![];
                    for peer in tabs
                        .iter_mut()
                        .chain(w["closed"].as_array_mut().ok_or("Thiếu lịch sử")?)
                        .filter(|p| instrument(p) == symbol.0 && source_slot(p) == symbol.1)
                    {
                        peer["next"] = json!(next);
                        if let Some(last)=bars.last().and_then(|row|row[0].as_u64()){peer["latestBar"]=json!(last+60);}
                        if peer["online"] == true && !peer["reviewFrom"].is_u64() {
                            active.push(peer.clone());
                        }
                    }
                    w["tabs"] = current;
                    saved["config"] = w;
                    let mut notifications = vec![];
                    self.store.transaction(|| {
                        for tab in &active {
                            notifications.push(if bars.is_empty() {
                                vec![]
                            } else {
                                self.learn_batch(tab, &r["bars"], fresh.then_some(next))?
                            });
                        }
                        self.store.put(KEY, &saved)
                    })?;
                    let mut targets = vec![];
                    for (tab, alerts) in active.into_iter().zip(notifications) {
                        let research_error = self.adaptive_live(&tab,&r["bars"],fresh).is_err();
                        let frame = tab["frame"].as_u64().unwrap_or(0);
                        let due = frame >= 60
                            && fresh
                            && (next + frame - if frame == 604800 { 345600 } else { 0 })
                                .is_multiple_of(frame)
                            && tab["autoLocal"] == true
                            && tab["advisor"] == "local";
                        targets.push(json!({"key":tab["key"],"consult":due,"alerts":alerts,"researchError":research_error}));
                    }
                    return Ok(
                        json!({"stored":true,"consult":targets.first().is_some_and(|v|v["consult"]==true),"end":next,"alerts":targets.first().map(|v|&v["alerts"]),"targets":targets}),
                    );
                }
                jobs.push(job)
            }
            // Live jobs always run first. History never pushes a stale candle into a live book.
            for t in tabs.iter_mut() {
                let Some(job) = super::history_sync::job(t, revision, until) else {
                    continue;
                };
                if r["op"] == "minute_page" && r["job"] == job {
                    let result = if let Some(error) = r["archiveError"].as_str() {
                        let reason = match error {
                            "limit" => "Giới hạn tải lịch sử của sàn.",
                            "disk" => "Không ghi được nến lịch sử. Kiểm tra dữ liệu và dung lượng.",
                            _ => "Nguồn lịch sử chưa phản hồi hợp lệ.",
                        };
                        t["download"]["error"] = json!(reason);
                        json!({"stored":true,"targets":[{"key":t["key"],"download":t["download"]}]})
                    } else {
                        self.write_history(t, r)?
                    };
                    if job["roll"] == true && r.get("archiveError").is_none() {
                        let updated=t.clone();
                        for peer in tabs.iter_mut().chain(w["closed"].as_array_mut().ok_or("Thiếu tab")?)
                            .filter(|p| instrument(p)==instrument(&updated) && p["next"].is_u64()
                                && !p["latestBar"].is_u64() && p["key"]!=updated["key"]) {
                            if peer["next"].as_u64() <= updated["next"].as_u64() {
                                peer["next"]=updated["next"].clone();
                                if peer["download"].is_object(){peer["download"]=updated["download"].clone();}
                            }
                        }
                    }
                    w["tabs"] = current;
                    saved["config"] = w;
                    self.store.put(KEY, &saved)?;
                    return Ok(result);
                }
                jobs.push(job);
            }
            // Live jobs keep priority. A longer lookback has its own research cursor,
            // never rewinds the live cursor or changes any other account's evidence.
            for t in tabs
                .iter_mut()
                .filter(|t| t["online"] == true && t["reviewFrom"].is_u64())
            {
                let from = t["reviewFrom"].as_u64().ok_or("Thiếu mốc phát lại")?;
                let cached = t["cachedFrom"].as_u64().ok_or("Thiếu mốc kho")?;
                let live = t["next"].as_u64().ok_or("Thiếu mốc nến mới")?;
                let local = from >= cached;
                let ex = t["venue"] == "Exness";
                let limit = if local {
                    live.min(from + 86400)
                } else {
                    cached.min(from + if ex { 30000 } else { 60000 })
                };
                if limit <= from {
                    continue;
                }
                let mut job = json!({"product":t["product"],"symbol":t["symbol"],"start":from,
                    "review":t["key"],"cached":local,"limit":limit,"revision":revision});
                if ex {
                    job["apiSlot"] = json!(source_slot(t));
                    job["end"] = json!(limit)
                }
                if r["op"] != "minute_page" || r["job"] != job {
                    jobs.push(job);
                    continue;
                }
                let symbol = market_key(t)?;
                let (rows, through) = if local {
                    (self.store.minute_range(&symbol, from, limit)?, limit)
                } else {
                    let end = if ex {
                        r["through"]
                            .as_u64()
                            .filter(|n| *n > from && *n <= limit && n % 60 == 0)
                            .ok_or("Sai khoảng Bid")?
                    } else {
                        limit
                    };
                    let mut bars = r["bars"].as_array().ok_or("Thiếu dữ liệu")?.clone();
                    if !ex {
                        bars.retain(|v| v[0].as_u64().is_none_or(|at| at < end))
                    }
                    let next = if ex && bars.is_empty() {
                        end
                    } else {
                        let stored = self.store.append_minutes(
                            &symbol,
                            from,
                            end,
                            &bars,
                            self.quota,
                            self.id(),
                        )?;
                        if ex {
                            end
                        } else {
                            stored
                        }
                    };
                    (bars, next)
                };
                let target = t["key"].clone();
                if through >= live {
                    t["reviewFrom"] = V::Null;
                    t["cachedFrom"] = V::Null;
                } else {
                    t["reviewFrom"] = json!(through)
                }
                let tab = t.clone();
                w["tabs"] = current;
                saved["config"] = w;
                self.store.transaction(|| {
                    if !rows.is_empty() {
                        self.learn(&tab, &V::Array(rows))?
                    }
                    self.store.put(KEY, &saved)
                })?;
                return Ok(
                    json!({"stored":true,"end":through,"consult":false,"alerts":[],
                    "targets":[{"key":target,"consult":false,"alerts":[]}]}),
                );
            }
            if r["op"] == "minute_page" {
                return Err("Cặp đã thay đổi".into());
            }
            let slots: Vec<_> = tabs
                .iter()
                .filter(|t| t["venue"] == "Exness" && t["online"] == true)
                .map(source_slot)
                .collect();
            let sources:Vec<_>=tabs.iter().filter(|t|t["online"]==true).map(|t|json!({"key":t["key"],"online":true,"product":t["product"],"symbol":t["symbol"],"apiSlot":source_slot(t)})).collect();
            return Ok(json!({"jobs":jobs,"exEnabled":ex_enabled,"exSlots":slots,"sources":sources}));
        }
        if r["op"] == "minute_stop" {
            let mut stopped = vec![];
            for t in w["tabs"].as_array_mut().ok_or("Thiếu tab")? {
                if t["venue"] == "Exness"
                    && t["online"] == true
                    && (r.get("apiSlot").is_none() || r["apiSlot"] == source_slot(t))
                {
                    t["online"] = json!(false);
                    t["epoch"] = json!(revision + 1);
                    let reason=match r["reason"].as_str().unwrap_or("") {
                        "http401" => "HTTP 401. Kiểm tra xác thực và giờ máy.",
                        "http403" => "HTTP 403. Yêu cầu bị từ chối. Không tự thử lại.",
                        "http451" => "HTTP 451. Dừng theo giới hạn truy cập của sàn.",
                        "http429" => "Exness đang giới hạn lượt đọc. Chờ hết hạn trước khi thử lại.",
                        "http502"|"http503"|"http504" => "Máy chủ chưa sẵn sàng.",
                        "network" => "Không kết nối an toàn được tới nguồn.",
                        "invalid" => "Không xác minh được dữ liệu trả về.",
                        "launch" => "Không mở được TRACE-Vault.",
                        "keychain" => "Chưa mở được hồ sơ trong Keychain.",
                        "channel" => "TRACE-Vault ngừng trả kết quả, chưa rõ mã lỗi. Chọn Thử nhanh → Mở TRACE-Vault → Thử 5 nến Exness.",
                        "store" => "Không thể nối dữ liệu. Kiểm tra kho và nến bị thiếu.",
                        _ => "Kiểm tra kết nối và quyền.",
                    };
                    t["sourceError"]=json!(format!("Đã dừng đồng bộ Exness. {reason} Kiểm tra trong TRACE-Vault trước khi bật lại."));
                    stopped.push(t["key"].clone());
                }
            }
            if !stopped.is_empty() {
                w["revision"] = json!(revision + 1);
                saved["config"] = w;
                self.store.put(KEY, &saved)?;
            }
            return Ok(json!({"keys":stopped}));
        }
        if r["op"] == "space_chart" || r["op"] == "space_coverage" {
            let t = w["tabs"].as_array()
                .and_then(|a| a.iter().find(|t| t["key"] == r["key"] && t["next"].is_u64()))
                .ok_or("Tab chưa có dữ liệu từ sàn")?;
            if r["revision"] != w["revision"] {return Err("Cấu hình đã đổi".into());}
            if r["op"] == "space_coverage" {
                return self.store.minute_coverage(&market_key(t)?, r);
            }
            return self.store.chart_page(&market_key(t)?, r);
        }
        if r["op"] == "space_data" {
            if w["revision"] != r["revision"] {
                return Err("Cấu hình đã đổi".into());
            }
            let key = r["key"].as_str().ok_or("Thiếu mã")?;
            if !w["tabs"]
                .as_array()
                .is_some_and(|tabs| tabs.iter().any(|t| t["key"] == key))
            {
                return Err("Tab đã đóng".into());
            }
            if let Some(t) = w["tabs"]
                .as_array()
                .and_then(|a| a.iter().find(|t| t["key"] == key && t["next"].is_u64()))
            {
                if r["purpose"] == "study" {
                    return Ok(json!({"bars":self.study_tail(t)?}));
                }
                return Ok(json!({"bars":self.store.minute_tail(&market_key(t)?)?}));
            }
            return Ok(json!({"bars":saved["history"][pair(key)]}));
        }
        if r["op"] == "space" {
            if r["revision"] != revision {
                return Err("Danh sách cặp đã đổi. Mở lại để cập nhật.".into());
            }
            let mut tabs = w["tabs"].as_array().ok_or("Lỗi danh sách tab")?.clone();
            let mut closed = w["closed"].as_array().ok_or("Lỗi lịch sử tab")?.clone();
            let key = &r["key"];
            let mut erase = None;
            match r["action"].as_str() {
                Some("chart") => {
                    let t = tabs
                        .iter_mut()
                        .find(|x| x["key"] == *key)
                        .ok_or("Thiếu cặp")?;
                    let entries = r["indicators"]
                        .as_array()
                        .filter(|a| a.len() <= 8)
                        .ok_or("Tối đa 8 chỉ báo trên biểu đồ")?;
                    let mut indicators = Vec::new();
                    for a in entries {
                        let k = a["k"]
                            .as_str()
                            .filter(|s| {
                                !s.is_empty()
                                    && s.len() <= 16
                                    && s.bytes()
                                        .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit())
                            })
                            .ok_or("Sai chỉ báo")?;
                        let n = a["n"]
                            .as_u64()
                            .filter(|v| (2..=200).contains(v))
                            .ok_or("Sai chu kỳ")?;
                        let item = json!({"k":k,"n":n});
                        if indicators.contains(&item) {
                            return Err("Chỉ báo đã có".into());
                        }
                        indicators.push(item)
                    }
                    t["indicators"] = json!(indicators);
                }
                Some("advisor") => {
                    let t = tabs
                        .iter_mut()
                        .find(|x| x["key"] == *key)
                        .ok_or("Thiếu cặp")?;
                    set_advisor(t, r)?;
                }
                Some("online") => {
                    let selected = tabs.iter().find(|t| t["key"] == *key).ok_or("Thiếu tab")?;
                    if r["enabled"] == true
                        && selected["venue"] == "Exness"
                        && source_slot(selected) == 0
                    {
                        return Err("Chọn API Exness trong Cài đặt cặp".into());
                    }
                    if r["extend"] == true
                        && (r["enabled"] != true
                            || r["confirm"] != "NEW_REVIEW"
                            || tabs
                                .iter()
                                .chain(&closed)
                                .any(|x| same_feed(x, selected) && x["reviewFrom"].is_u64()))
                    {
                        return Err(
                            "Cần xác nhận lượt mới hoặc hoàn tất lượt đang tải của cặp này".into(),
                        );
                    }
                    let t = tabs
                        .iter_mut()
                        .find(|t| t["key"] == *key)
                        .ok_or("Không có tab này")?;
                    let on = r["enabled"].as_bool().ok_or("Thiếu lựa chọn")?;
                    if on {
                        let consent = if t["venue"] == "Exness" {
                            "EXNESS_DEMO_BID_M1"
                        } else if t["product"] == "futures" {
                            "PUBLIC_UM_M1"
                        } else {
                            "PUBLIC_M1"
                        };
                        if r["consent"] != consent || t["count"] != 0 {
                            return Err(
                                "Không trộn nến CSV với nến từ sàn. Chỉ bật khi đã cho phép."
                                    .into(),
                            );
                        }
                        if !t["next"].is_u64() || r["extend"] == true {
                            let now = std::time::SystemTime::now()
                                .duration_since(std::time::UNIX_EPOCH)
                                .map_err(|_| "Sai giờ")?
                                .as_secs();
                            let days = r["days"].as_u64().unwrap_or(30);
                            let minutes = r["minutes"].as_u64();
                            if minutes.is_some_and(|n| ![5, 60, 360, 1440].contains(&n))
                                || (t["venue"] == "Exness" && days > 365)
                                || ![7, 30, 90, 180, 365, 730].contains(&days)
                            {
                                return Err("Sai số ngày khởi tạo".into());
                            }
                            let start = (now - 3) / 60 * 60 - minutes.unwrap_or(days * 1440) * 60;
                            if r["extend"] == true {
                                let live = t["next"].as_u64().ok_or("Chưa có dữ liệu")?;
                                let cached = self
                                    .store
                                    .first_minute(&market_key(t)?)?
                                    .unwrap_or(live)
                                    .min(live);
                                if start >= live || t["online"] == true {
                                    return Err("Tắt đồng bộ và chọn khoảng dài hơn".into());
                                }
                                t["reviewFrom"] = json!(start);
                                t["cachedFrom"] = json!(cached);
                            } else {
                                t["next"] = json!(start)
                            }
                            t["study"] = json!(revision + 1);
                        }
                    }
                    if on && r["allHistory"] == true {
                        if t["reviewFrom"].is_u64()
                            || !matches!(
                                (t["product"].as_str(), t["symbol"].as_str()),
                                (Some("spot"), Some("BTCUSDT")) | (Some("futures"), Some(_)) | (Some("metal"), Some("XAUUSD"))
                            )
                        {
                            return Err("Hỗ trợ BTCUSDT Spot, USDⓈ-M và XAUUSD khi không đọc lại sổ".into());
                        }
                        let sym = market_key(t)?;
                        self.store.prepare_market(&sym)?;
                        if t["download"].is_null() {
                            let now = std::time::SystemTime::now()
                                .duration_since(std::time::UNIX_EPOCH)
                                .map_err(|_| "Đồng hồ")?
                                .as_secs()
                                / 60
                                * 60;
                            let next = t["next"].as_u64().ok_or("Thiếu mốc đồng bộ")?;
                            t["download"] = super::history_sync::plan(
                                t["venue"] == "Exness",
                                now,
                                self.store.first_minute(&sym)?.unwrap_or(next).min(next),
                            );
                        }
                    }
                    if on && t["download"].is_object() {
                        t["download"]["error"] = V::Null
                    }
                    t["online"] = json!(on);
                    t["sourceError"] = V::Null;
                    if on {
                        let next = t["next"].clone();
                        let symbol = (instrument(t).to_owned(), source_slot(t));
                        for p in tabs
                            .iter_mut()
                            .chain(&mut closed)
                            .filter(|p| instrument(p) == symbol.0 && source_slot(p) == symbol.1)
                        {
                            p["next"] = next.clone();
                        }
                    }
                }
                Some("focus" | "close") => {
                    let i = tabs
                        .iter()
                        .position(|t| t["key"] == *key)
                        .ok_or("Tab đã đóng")?;
                    if r["action"] == "focus" {
                        w["active"] = key.clone()
                    } else {
                        tabs[i]["online"] = json!(false);
                        tabs[i]["autoLocal"] = json!(false);
                        closed.push(tabs.remove(i));
                        if w["active"] == *key {
                            w["active"] = tabs.last().map(|v| v["key"].clone()).unwrap_or(V::Null)
                        }
                    }
                }
                Some("import") => {
                    let i = tabs
                        .iter()
                        .position(|t| t["key"] == *key)
                        .ok_or("Tab đã đóng")?;
                    if tabs
                        .iter()
                        .chain(&closed)
                        .any(|x| instrument(x) == instrument(&tabs[i]) && x["next"].is_u64())
                    {
                        return Err("Không trộn nến từ sàn và CSV".into());
                    }
                    let id = pair(key.as_str().ok_or("Thiếu mã")?);
                    let incoming = r["bars"]
                        .as_array()
                        .filter(|a| !a.is_empty() && a.len() <= 50000)
                        .ok_or("Nhập từ 1 đến 50.000 nến M1 đã đóng")?;
                    let mut rows = std::collections::BTreeMap::new();
                    for bar in saved["history"][id]
                        .as_array()
                        .into_iter()
                        .flatten()
                        .chain(incoming)
                    {
                        let a = bar
                            .as_array()
                            .filter(|a| a.len() == 5)
                            .ok_or("Sai định dạng nến")?;
                        let at = a[0]
                            .as_u64()
                            .filter(|n| *n > 0 && *n < 100_000_000_000 && *n % 60 == 0)
                            .ok_or("Sai thời gian M1")?;
                        let prices: Vec<_> = a[1..]
                            .iter()
                            .filter_map(|x| x.as_f64().filter(|p| *p > 0.0 && *p < 1e15))
                            .collect();
                        if prices.len() != 4
                            || prices[1] < prices[0].max(prices[3])
                            || prices[2] > prices[0].min(prices[3])
                        {
                            return Err("Sai giá OHLC".into());
                        }
                        if rows.insert(at, bar).is_some_and(|v| v != bar) {
                            return Err("Nến trùng có giá khác. Giữ nguyên lịch sử.".into());
                        }
                    }
                    if rows.len() > 50000 {
                        return Err("Giới hạn bản phát lại CSV là 50.000 nến mỗi cặp".into());
                    }
                    let need = r["bars"].to_string().len() as u64;
                    if self.store.used()?.saturating_add(need * 3 + 65536) > self.quota {
                        return Err("Không đủ chỗ nhập".into());
                    }
                    let previous = &saved["history"][id];
                    let backfill = previous
                        .as_array()
                        .is_some_and(|old| !old.iter().eq(rows.values().copied().take(old.len())));
                    for p in tabs
                        .iter_mut()
                        .chain(&mut closed)
                        .filter(|p| instrument(p) == id)
                    {
                        if backfill {
                            p["study"] = json!(revision + 1);
                        }
                        p["count"] = json!(rows.len());
                    }
                    saved["history"][id] = json!(rows.into_values().collect::<Vec<_>>());
                }
                Some("save") => {
                    let mut t = tab(&r["tab"])?;
                    t["study"] = json!(revision + 1);
                    let id = t["key"].as_str().ok_or("Thiếu mã")?.to_owned();
                    if let Some(prev) = tabs.iter().chain(&closed).find(|x| x["key"] == id) {
                        if r["create"] == true {
                            return Err("Tài khoản đã có tab cho cặp này".into());
                        }
                        if r["tab"].get("apiSlot").is_none() {
                            t["apiSlot"] = json!(prev["apiSlot"].as_u64().unwrap_or(1));
                        }
                        if source_slot(&t) != source_slot(prev) && prev["next"].is_u64() {
                            return Err(
                                "Tab đã có lịch sử Exness. Dùng tab khác để tách nguồn giá.".into(),
                            );
                        }
                        t["download"] = prev["download"].clone();
                        t["latestBar"]=prev["latestBar"].clone();
                        t["advisor"] = prev["advisor"].clone();
                        t["autoLocal"] = prev["autoLocal"].clone();
                        t["indicators"] = prev["indicators"].clone();
                        if [
                            "paper",
                            "shared",
                            "frame",
                            "rr",
                            "rrMode",
                            "risk",
                            "capital",
                            "feeBp",
                            "slipBp",
                            "sellBp",
                            "flatFee",
                            "swapLong",
                            "swapShort",
                            "maintenancePct",
                            "spreadCost",
                        ]
                        .iter()
                        .all(|k| t[k] == prev[k])
                            && t["leverage"].as_u64().unwrap_or(1) == prev["leverage"].as_u64().unwrap_or(1)
                            && t["apiSlot"] == prev["apiSlot"].as_u64().unwrap_or(1)
                        {
                            t["study"] = prev["study"].clone()
                        }
                        if prev["reviewFrom"].is_u64() {
                            if prev["study"] != t["study"] {
                                return Err("Hoàn tất tải lịch sử trước khi đổi cấu hình sổ".into());
                            }
                            t["reviewFrom"] = prev["reviewFrom"].clone();
                            t["cachedFrom"] = prev["cachedFrom"].clone();
                        }
                        t["online"] = prev["online"].clone();
                        t["next"] = prev["next"].clone();
                    }
                    if r.get("mode").is_some() {
                        set_advisor(&mut t, r)?;
                    }
                    if let Some(peer) = tabs
                        .iter()
                        .chain(&closed)
                        .find(|x| same_feed(x, &t) && x["next"].is_u64())
                    {
                        t["next"] = peer["next"].clone();
                        if t["download"].is_null() && peer["download"]["done"] == true {
                            // Share the market manifest only. A second account always builds its own study.
                            t["download"] = peer["download"].clone();
                            t["latestBar"] = peer["latestBar"].clone();
                        }
                    }
                    t["count"] = json!(saved["history"][pair(&id)].as_array().map_or(0, Vec::len));
                    if let Some(remove) = r["replace"].as_str() {
                        if r["confirm"] != "REMOVE_HISTORY"
                            || pair(&id) == pair(remove)
                            || tabs
                                .iter()
                                .chain(&closed)
                                .filter(|x| instrument(x) == pair(remove))
                                .count()
                                != 1
                            || !tabs
                                .iter()
                                .chain(&closed)
                                .any(|x| x["key"] == remove && x["market"] == t["market"])
                        {
                            return Err("Chọn lại cặp muốn thay".into());
                        }
                        erase = tabs
                            .iter()
                            .chain(&closed)
                            .find(|x| x["key"] == remove)
                            .map(market_key)
                            .transpose()?;
                        closed.retain(|x| x["key"] != remove);
                        tabs.retain(|x| x["key"] != remove);
                        saved["history"]
                            .as_object_mut()
                            .ok_or("Sai kho nến")?
                            .remove(pair(remove));
                    }
                    let exists = tabs
                        .iter()
                        .chain(&closed)
                        .any(|x| instrument(x) == instrument(&t));
                    if !exists
                        && !r["replace"].is_string()
                        && tabs
                            .iter()
                            .chain(&closed)
                            .filter(|x| x["market"] == t["market"])
                            .map(instrument)
                            .collect::<std::collections::HashSet<_>>()
                            .len()
                            >= 3
                        && (r["keep"] != true
                            || self.store.used()?.saturating_add(65536) >= self.quota)
                    {
                        return Err("Đã có ba cặp trong thị trường. Kiểm tra chỗ trống và xác nhận giữ thêm.".into());
                    }
                    if tabs.iter().any(|x| {
                        x["key"] != t["key"]
                            && x["wallet"] == t["wallet"]
                            && x["capital"] != t["capital"]
                    }) {
                        return Err(
                            "Vốn chung phải trùng với tài khoản cùng đồng tiền đang mở".into()
                        );
                    }
                    w["active"] = t["key"].clone();
                    closed.retain(|x| x["key"] != t["key"]);
                    if let Some(old) = tabs.iter_mut().find(|x| x["key"] == t["key"]) {
                        *old = t
                    } else {
                        tabs.push(t)
                    }
                }
                Some("forget") if r["confirm"] == "REMOVE_CLOSED" => {
                    let i = closed
                        .iter()
                        .position(|x| x["key"] == *key)
                        .ok_or("Chỉ gỡ cặp đã đóng")?;
                    let old = closed.remove(i);
                    if !tabs.iter().chain(&closed).any(|x| same_feed(x, &old))
                        && old["next"].is_u64()
                    {
                        erase = Some(market_key(&old)?)
                    }
                    if !tabs
                        .iter()
                        .chain(&closed)
                        .any(|x| instrument(x) == instrument(&old))
                    {
                        saved["history"]
                            .as_object_mut()
                            .ok_or("Sai kho nến")?
                            .remove(instrument(&old));
                    }
                }
                _ => return Err("Thao tác tab không hợp lệ".into()),
            }
            // Switching focus or changing another account must not invalidate an in-flight model reply.
            if matches!(r["action"].as_str(), Some("advisor" | "save" | "online")) {
                let changed = if r["action"] == "save" {
                    &w["active"]
                } else {
                    key
                };
                if let Some(t) = tabs.iter_mut().find(|t| t["key"] == *changed) {
                    t["epoch"] = json!(revision + 1);
                }
            }
            w["tabs"] = json!(tabs);
            w["closed"] = json!(closed);
            w["revision"] = json!(revision + 1);
            saved["config"] = w.clone();
            self.store.transaction(|| {
                if matches!(r["action"].as_str(), Some("import" | "save"))
                    || (r["action"] == "online" && r["enabled"] == true)
                {
                    let id = if r["action"] == "save" {
                        &w["active"]
                    } else {
                        key
                    };
                    for t in w["tabs"].as_array().ok_or("Thiếu tab")?.iter().filter(|x| {
                        x["key"] == *id
                            || (r["action"] == "import"
                                && instrument(x) == pair(id.as_str().unwrap_or("")))
                    }) {
                        let rows = &saved["history"][instrument(t)];
                        if rows.is_array() {
                            self.learn(t, rows)?
                        } else if t["next"].is_u64() && !t["reviewFrom"].is_u64() {
                            self.learn(t, &self.study_tail(t)?)?
                        }
                    }
                }
                self.store.put(KEY, &saved)
            })?;
            if let Some(symbol) = erase {
                self.store.erase_minutes(&symbol)?
            }
        }
        Ok(json!({"space":w,"quota":self.quota,"used":self.store.used()?}))
    }
}
