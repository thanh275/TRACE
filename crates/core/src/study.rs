// One study per configuration. Only inert numeric formulae cross scopes.
use super::{json, App, Res, V};
mod journal;
mod rehearsal;
mod adaptive;
use trace_domain::advisor::{recipe, Memory, Recipe};
const LIB: &str = "study-library-v1";
fn id(tab: &V) -> Res<String> {
    Ok(format!(
        "study-{}-{}",
        tab["key"].as_str().ok_or("Thiếu mã")?,
        tab["study"].as_u64().unwrap_or(0)
    ))
}
fn load(v: &V, t: &V) -> Res<Memory> {
    if v.is_null() {
        Ok(Memory::new(t["frame"].as_u64().ok_or("Sai khung")?))
    } else {
        serde_json::from_value(v["memory"].clone()).map_err(|_| "Không đọc được trí nhớ".into())
    }
}
impl App {
    fn library_key(t: &V) -> String {
        match t["account"].as_u64().unwrap_or(1) {
            1 => LIB.to_owned(),
            n => format!("{LIB}-{n}"),
        }
    }
    fn library(&self, t: &V) -> Res<Vec<Recipe>> {
        let v = self.store.get(&Self::library_key(t))?;
        if v.is_null() {
            return Ok(vec![]);
        }
        serde_json::from_value(v).map_err(|_| "Lỗi thư viện".into())
    }
    fn research_alerts(&self, t: &V, now: u64) -> Res<Vec<V>> {
        let name = id(t)?;
        let saved = self.store.get(&name)?;
        let mut alerts = vec![];
        for frame in saved["frames"].as_array().into_iter().flatten() {
            let d = &frame["decision"];
            if frame["blocked"] == false
                && (frame["frame"] == t["frame"] || frame["frame"].as_u64().unwrap_or(0) > 300)
                && d["time"] == now
                && d["status"] == "experiment"
                && d["qty"].as_f64().unwrap_or(0.) > 0.
            {
                alerts.push(json!({"frame":frame["frame"],"at":now,"side":d["side"],"price":d["price"],"stop":d["stop"],"target":d["target"],"qty":d["qty"],"rr":d["rr"],"validUntil":d["valid_until"],"primary":frame["frame"]==t["frame"]}));
            }
        }
        if !alerts.is_empty() {
            self.record_alerts(&name, &alerts)?;
        }
        Ok(alerts)
    }
    // Never seed the regular paper book with the moving end of a
    // partially downloaded archive. The separate adaptive reader owns it.
    pub(super) fn study_tail(&self,t:&V)->Res<V>{
        let pending=t["venue"]=="Binance" && t["download"].is_object()
            && (t["download"]["done"]!=true || !t["latestBar"].is_u64());
        if pending && !t["latestBar"].is_u64(){return Ok(json!([]))}
        let mut rows=self.store.minute_tail(&super::workspace::market_key(t)?)?;
        if pending {
            let join=t["download"]["segments"][0]["end"].as_u64().ok_or("Thiếu mốc nối")?;
            if let Some(list)=rows.as_array_mut(){list.retain(|r| r[0].as_u64().is_some_and(|at|at>=join))}
        }
        Ok(rows)
    }
    pub(super) fn learn(&self, t: &V, rows: &V) -> Res<()> {
        self.learn_batch(t, rows, None).map(|_| ())
    }
    pub(super) fn learn_batch(&self, t: &V, rows: &V, live: Option<u64>) -> Res<Vec<V>> {
        let name = id(t)?;
        let saved = self.store.get(&name)?;
        let mut m = load(&saved, t)?;
        let before = m.last;
        let mut events = vec![];
        let fee = (t["feeBp"].as_f64().unwrap_or(0.)
            + t["slipBp"].as_f64().unwrap_or(0.)
            + t["spreadCost"].as_f64().unwrap_or(0.))
            / 10000.;
        let library = self.library(t)?;
        for &w in &library {
            m.add(w)
        }
        let mut others: Vec<Memory> = if saved["others"].is_array() {
            serde_json::from_value(saved["others"].clone())
                .map_err(|_| "Không đọc được các sổ phụ")?
        } else {
            super::workspace::FRAMES
                .iter()
                .copied()
                .filter(|x| *x >= 60 && *x != t["frame"].as_u64().unwrap_or(0))
                .map(Memory::new)
                .collect()
        };
        for other in &mut others {
            for &w in &library {
                other.add(w)
            }
        }
        let rows = rows.as_array().ok_or("Thiếu nến")?;
        let first = rows.partition_point(|row| row[0].as_u64().unwrap_or(0) < before);
        for row in &rows[first..] {
            let fresh = live.is_some_and(|end| row[0].as_u64() == end.checked_sub(60));
            m.push(row, t, fee, fresh)?;
            for other in &mut others {
                other.push(row, t, fee, fresh)?;
                if let Some(mut event) = other.event() {
                    event["frame"] = json!(other.frame());
                    events.push(event)
                }
            }
            if let Some(event) = m.event() {
                events.push(event)
            }
        }
        if before == m.last {
            return Ok(vec![]);
        }
        let mut frames = vec![m.summary()];
        frames.extend(others.iter().map(Memory::summary));
        let seq = saved["seq"].as_u64().unwrap_or(0) + 1;
        let mut tail = saved["events"].as_array().cloned().unwrap_or_default();
        tail.extend(events.iter().cloned());
        if tail.len() > 24 {
            tail.drain(..tail.len() - 24);
        }
        let batch = format!("{name}-page-{seq}");
        let scores = m.resolved(&saved);
        let prev = saved["scoreHead"].as_u64().unwrap_or(0);
        let head = if scores.is_empty() { prev } else { seq };
        let page = json!({"scope":t,"events":events,"to":m.last,"from":before,"scores":scores,"prevScore":prev});
        let bytes = page.to_string().len() as u64;
        if self.store.used()?.saturating_add(bytes * 2 + 65536) > self.quota {
            return Err("Thiếu chỗ lưu bằng chứng nghiên cứu".into());
        }
        self.store.put(&batch, &page)?;
        self.store.put(
            &name,
            &json!({"seq":seq,"scoreHead":head,"memory":m,"others":others,"frames":frames,"events":tail,"provider":saved["provider"]}),
        )?;
        if let Some(now) = live.filter(|_| t["researchAlerts"] == true) {
            return self.research_alerts(t, now);
        }
        Ok(vec![])
    }
    pub(super) fn study(&self, r: &V) -> Res<V> {
        let config = self.store.get("workspace-v1")?;
        let t = config["config"]["tabs"]
            .as_array()
            .and_then(|a| a.iter().find(|t| t["key"] == r["key"]))
            .ok_or("Tab đã đóng")?;
        let name = id(t)?;
        if r["op"] == "study_archive_log" {return self.adaptive_log(t,r);}
        if r["op"] == "study_rehearse" {return self.rehearse(t,&config,r);}
        if r["op"] == "study_scores" { return self.scores(&name, r); }
        if r["op"] == "study_window" {
            return self.study_window(t,&name,&config,r);
        }
        if r["op"] == "study_journal" {
            return self.journal(t, &name, r);
        }
        let mut saved = self.store.get(&name)?;
        // Conversation is a read-only projection. Never initialize or replay a study here.
        if matches!(r["op"].as_str(), Some("chat_snapshot" | "chat_ticket")) {
            let mode = t["advisor"].as_str().unwrap_or("off");
            let session = json!([name, mode, t["epoch"]]);
            if r["op"] == "chat_ticket" {
                if r["session"] != session {
                    return Err("Tab hoặc AI đã thay đổi".into());
                }
                let model = match mode {
                    "cloud" => "deepseek-flash",
                    "openai" => "gpt-5-mini",
                    "anthropic" => "claude-haiku-4-5-20251001",
                    _ => return Err("Tab chưa dùng API trả phí".into()),
                };
                return self.debit_model(r, &self.budget()?, model);
            }
            let m = load(&saved, t)?;
            let summary = m.summary();
            let d = &summary["decision"];
            let views: Vec<V> = saved["frames"]
                .as_array()
                .into_iter()
                .flatten()
                .map(|x| json!([x["frame"], x["decision"]["side"], x["count"]]))
                .collect();
            let context = json!({"pair":t["symbol"],"product":t["product"],"frameSec":t["frame"],"synced":t["online"],"historyReplay":t["reviewFrom"].is_u64(),
             "paper":t["paper"],"riskBp":t["risk"],"rrX100":t["rr"],"rrMode":t["rrMode"],
             "leverage":t["leverage"].as_u64().unwrap_or(1),"feeOrigin":t["feeOrigin"],"buyFeeBp":t["feeBp"],"sellFeeBp":t["sellBp"].as_f64().or(t["feeBp"].as_f64()),"flatFee":t["flatFee"],"slipBp":t["slipBp"],"spreadCostBp":t["spreadCost"],
             "lastUTC":m.last,"gaps":summary["gaps"],"signal":[d["status"],d["side"],d["price"],d["stop"],d["target"]],
             "closedBarsUtcOHLC":m.chat_bars(),"analysis":self.enriched(&m,t),"frames":views,"layers":t["indicators"],"closed":summary["closed"],"blocked":summary["blocked"]});
            return Ok(json!({"mode":mode,"session":session,"context":context}));
        }
        if t["reviewFrom"].is_u64()
            && !matches!(r["op"].as_str(), Some("study_read" | "study_page"))
        {
            return Err("Đang đọc lịch sử. Chờ tới nến hiện tại trước khi thử AI".into());
        }
        if saved.is_null() && !t["reviewFrom"].is_u64() {
            let data = if t["next"].is_u64() {
                self.study_tail(t)?
            } else {
                config["history"][super::workspace::pair(r["key"].as_str().ok_or("Sai mã")?)]
                    .clone()
            };
            if data.is_array() {
                self.store.transaction(|| self.learn(t, &data))?;
                saved = self.store.get(&name)?
            }
        }
        let mut m = load(&saved, t)?;
        let mut lib = self.library(t)?;
        let stamp = json!([name, m.last, t["epoch"]]);
        let mode = t["advisor"].as_str().unwrap_or("off");
        match r["op"].as_str() {
            Some("study_read" | "study_snapshot") => Ok(
                json!({"online":t["online"],"autoLocal":t["autoLocal"],"frames":saved["frames"],"state":m.view(),"scope":name,"stamp":stamp,"mode":mode,"provider":saved["provider"],"events":saved["events"],"personal":self.store.get(&format!("{name}-personal"))?,"library":lib,"packet":self.enriched(&m,t),"adaptive":self.adaptive_view(t).unwrap_or_else(|_|json!({"error":true})),"scoreHead":saved["scoreHead"],"seq":saved["seq"]}),
            ),
            Some("study_picks") => {
                let k = format!("{name}-personal");
                let old = self.store.get(&k)?;
                if r.get("picks").is_none() {
                    return Ok(old);
                }
                if stamp != r["stamp"] || r["version"] != old["version"].as_u64().unwrap_or(0) {
                    return Err("Sổ đã thay đổi. Mở lại cặp để cập nhật.".into());
                }
                let picks = r["picks"]
                    .as_array()
                    .filter(|a| a.len() <= 50000)
                    .ok_or("Sai số mốc")?;
                let mut prev = 0;
                for x in picks {
                    prev = x
                        .as_u64()
                        .filter(|n| *n > prev && *n <= m.last && n % 60 == 0)
                        .ok_or("Sai mốc cá nhân")?;
                }
                let next = json!({"picks":picks,"version":old["version"].as_u64().unwrap_or(0)+1});
                if self
                    .store
                    .used()?
                    .saturating_add(next.to_string().len() as u64 + 65536)
                    > self.quota
                {
                    return Err("Không đủ chỗ lưu sổ".into());
                }
                self.store.put(&k, &next)?;
                Ok(next)
            }
            Some("study_page") => {
                if r["scope"] != name {
                    return Err("Phiên nghiên cứu đã thay đổi".into());
                }
                let index = r["index"]
                    .as_u64()
                    .filter(|i| *i > 0 && *i <= saved["seq"].as_u64().unwrap_or(0))
                    .ok_or("Sai trang")?;
                self.store.get(&format!("{name}-page-{index}"))
            }
            Some("study_ticket") => {
                if !matches!(mode, "cloud" | "hybrid" | "openai" | "anthropic")
                    || stamp != r["stamp"]
                    || m.packet()["ready"] != true
                    || lib.len() >= 24
                    || r["packet"] != self.enriched(&m,t)
                {
                    return Err("Mốc hoặc quyền AI đã đổi".into());
                }
                let model = match mode {
                    "openai" => "gpt-5-mini",
                    "anthropic" => "claude-haiku-4-5-20251001",
                    _ => "deepseek-flash",
                };
                self.debit_model(r, &self.budget()?, model)
            }
            Some("study_manual") => {
                if !matches!(mode, "chatgpt" | "claude" | "antigravity")
                    || r["mode"] != mode
                    || r["stamp"] != stamp
                    || r["packet"] != self.enriched(&m,t)
                {
                    return Err("Gói dữ liệu hoặc lựa chọn đã thay đổi".into());
                }
                self.study(&json!({"op":"study_propose","key":t["key"],"stamp":stamp,"engine":mode,"model":mode,"weights":r["weights"]}))
            }
            Some("study_propose") => {
                let weights = recipe(&r["weights"])?;
                if stamp != r["stamp"] && r["stamp"] != V::Null {
                    return Err("Dữ liệu đã đổi".into());
                }
                if !lib.contains(&weights) {
                    if lib.len() >= 24 {
                        return Err("Đã đủ 24 giả thuyết bổ sung".into());
                    }
                    lib.push(weights)
                }
                if let Some(engine) = r["engine"].as_str() {
                    if r["stamp"] != stamp
                        || !matches!(
                            (mode, engine),
                            ("local" | "hybrid", "local")
                                | ("cloud", "cloud")
                                | ("hybrid", "hybrid")
                                | ("openai", "openai")
                                | ("anthropic", "anthropic")
                                | ("codex", "codex")
                                | ("chatgpt", "chatgpt")
                                | ("claude", "claude")
                                | ("antigravity", "antigravity")
                        )
                    {
                        return Err("Mốc đề xuất đã thay đổi".into());
                    }
                    let packet=self.enriched(&m,t);
                    if r.get("packet").is_some() && r["packet"]!=packet {
                        return Err("Bằng chứng nghiên cứu vừa đổi. Hãy dùng mốc mới.".into())
                    }
                    m.propose(
                        engine,
                        weights,
                        r["ms"].as_u64().unwrap_or(0),
                        r["charge"].as_u64().unwrap_or(0),
                        &packet,
                        r["model"].as_str(),
                    )?;
                    let received = std::time::SystemTime::now()
                        .duration_since(std::time::UNIX_EPOCH).map_err(|_| "Sai giờ máy")?.as_secs();
                    m.seal_forecast(engine,t,received);
                    m.add(weights);
                    saved["memory"] = json!(m);
                    saved["provider"] = json!({"at":m.last,"engine":engine,"weights":weights,"ms":r["ms"].as_u64(),"model":r["model"].as_str(),"localProposal":r["localProposal"]});
                }
                self.store.transaction(|| {
                    self.store.put(&Self::library_key(t), &json!(lib))?;
                    if !saved.is_null() {
                        self.store.put(&name, &saved)?
                    }
                    Ok(())
                })?;
                Ok(json!({"accepted":true,"weights":weights}))
            }
            _ => Err("Sai thao tác nghiên cứu".into()),
        }
    }
}

// This path never opens a tab, changes the shared library or writes to disk.
pub(super) fn probe(r: &V) -> Res<V> {
    let case = r["case"].as_u64().filter(|v| *v < 3).ok_or("Sai mẫu")?;
    let mut m = Memory::new(60);
    let tab = json!({"paper":false,"rrMode":"fixed","rr":200,"short":false});
    let bar = |i: u64| {
        let price = |n: u64| match case {
            0 => 100. + n as f64,
            1 => 200. - n as f64,
            _ => 100. + (n % 3) as f64,
        };
        let (o, c) = (price(i), price(i + 1));
        json!([
            (i + 1) * 60,
            o,
            c.max(o) + 0.3,
            c.min(o) - 0.3,
            c,
            10,
            if c > o { 8 } else { 2 }
        ])
    };
    for i in 0..60 {
        m.push(&bar(i), &tab, 0., false)?
    }
    if r.get("weights").is_none() {
        return Ok(m.packet());
    }
    let w = recipe(&r["weights"])?;
    m.propose("local", w, 0, 0, &m.packet(), None)?;
    m.add(w);
    m.push(&bar(60), &tab, 0., false)?;
    let v = m.view();
    let trial = &v["trials"]["local"];
    Ok(json!({"checked":trial["tested"]==1||trial["skipped"]==1}))
}
