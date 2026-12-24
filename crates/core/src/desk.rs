use super::*;
use trace_domain::events::{snapshot, Fact, Gap, Record, Series};

fn calendar(t: &Tape, now: u64, options: &V) -> V {
    if options["calendar"] != true {
        return V::Null;
    }
    let mut items = vec![];
    for (event, ms, unit) in [
        ("CPI", 30000, "bp"),
        ("NFP", 60000, "k"),
        ("FOMC", 90000, "text"),
    ] {
        let series = Series {
            symbol: &t.symbol,
            release_id: event,
            measure: event,
            period: "SIM",
            unit,
        };
        let mut records = vec![];
        let mut add = |published, delay, kind| {
            records.push(Record {
                series,
                source: "SIM_NEWS",
                published,
                received: published + delay,
                verified: Some(published + delay + 250),
                fact: kind,
            });
        };
        if options["official"] == true {
            match event {
                "FOMC" => add(ms, 250, Fact::Statement("Kịch bản giữ nguyên lãi suất")),
                "NFP" => {
                    add(ms - 3000, 100, Fact::Model(135));
                    add(
                        ms,
                        500,
                        Fact::Number {
                            actual: 140,
                            prior: Some(128),
                            revised_prior: Some(125),
                        },
                    );
                }
                _ => {
                    add(ms - 3000, 100, Fact::Survey(20));
                    add(
                        ms,
                        250,
                        Fact::Number {
                            actual: 25,
                            prior: Some(15),
                            revised_prior: None,
                        },
                    );
                    add(
                        ms + 10000,
                        500,
                        Fact::Number {
                            actual: 23,
                            prior: Some(15),
                            revised_prior: Some(14),
                        },
                    );
                }
            }
        }
        if options["rumors"] == true {
            add(ms - 1000, 100, Fact::Unconfirmed("Tin sớm chưa kiểm chứng"))
        }
        let s = snapshot(Some(series), now, options["rumors"] == true, &records);
        let fact = |r: Option<Record>| match r {
            Some(v) => match v.fact {
                Fact::Number {
                    actual,
                    prior,
                    revised_prior,
                } => {
                    json!({"actual":actual,"previous":prior,"revised":revised_prior,"known":v.verified})
                }
                Fact::Statement(text) => json!({"text":text,"known":v.verified}),
                _ => V::Null,
            },
            None => V::Null,
        };
        let reference = match s.reference.map(|v| v.fact) {
            Some(Fact::Survey(n)) => json!({"kind":"survey","value":n}),
            Some(Fact::Model(n)) => json!({"kind":"model","value":n}),
            _ => V::Null,
        };
        let gap = s.original_gap.map(|v| match v {
            Gap::Survey(n) | Gap::Model(n) => n,
        });
        items.push(json!({"name":event,"at":ms,"unit":unit,"original":fact(s.original),
            "latest":fact(s.latest),"reference":reference,"gap":gap,"unverified":!s.notices.is_empty(),
            "phase":if now<ms{"before"}else if s.original.is_none(){"waiting"}else if now<ms+5000{"during"}else{"after"}}));
    }
    json!({"source":"SIM_NEWS","symbol":t.symbol,"items":items,"rank":false})
}

fn short(v: &V, max: usize) -> Res<String> {
    let s = v.as_str().unwrap_or_default().trim();
    if s.is_empty() || s.chars().count() > max || s.chars().any(char::is_control) {
        return Err("Văn bản trống, quá dài hoặc sai định dạng".into());
    }
    Ok(s.to_owned())
}
impl App {
    pub(super) fn desk(&self, op: &str, r: &V) -> Res<V> {
        let t = self.tape.as_ref().ok_or("Chưa mở phiên")?;
        if r["id"] != t.id || r["at"] != self.at {
            return Err("Đã đổi mốc. Hãy mở lại bảng.".into());
        }
        let key = format!("desk-{}", t.symbol);
        let mut d = self.store.get(&key)?;
        if d.is_null() {
            d = json!({"rev":0,"layouts":[],"notes":[],"topics":{}})
        }
        if op != "desk_read" {
            if r["rev"] != d["rev"] {
                return Err("Thiết lập đã thay đổi ở cửa sổ khác".into());
            }
            let next = d["rev"]
                .as_u64()
                .and_then(|n| n.checked_add(1))
                .ok_or("Phiên bản không hợp lệ")?;
            let position = |k: &str| -> Res<usize> {
                r["index"]
                    .as_u64()
                    .map(|x| x as usize)
                    .filter(|&i| i < d[k].as_array().map_or(0, Vec::len))
                    .ok_or("Mục đã thay đổi".into())
            };
            let mut restore = None;
            match op {
                "desk_alerts" => {
                    let mut pref = json!({});
                    for k in ["enabled", "system", "sound", "quiet"] {
                        pref[k] = json!(r["alerts"][k].as_bool().ok_or("Thiếu thiết lập nhắc")?);
                    }
                    for k in ["from", "until"] {
                        pref[k] = json!(r["alerts"][k]
                            .as_u64()
                            .filter(|n| *n < 1440)
                            .ok_or("Sai giờ")?);
                    }
                    if pref["quiet"] == true && pref["from"] == pref["until"] {
                        return Err("Giờ yên lặng phải có điểm đầu và cuối khác nhau".into());
                    }
                    d["alerts"] = pref;
                }
                "desk_topics" => {
                    let mut settings = json!({});
                    for k in ["calendar", "official", "rumors"] {
                        settings[k] =
                            json!(r["topics"][k].as_bool().ok_or("Thiếu quyền nguồn tin")?);
                    }
                    d["topics"] = settings;
                }
                "desk_save" => {
                    let name = short(&r["name"], 40)?;
                    let saved = self.store.get(&pref_key(&t.id, self.seconds))?;
                    let list = d["layouts"].as_array_mut().ok_or("Bố cục")?;
                    if list.iter().any(|v| v["name"] == name) {
                        return Err("Tên này đã được sử dụng".into());
                    }
                    list.push(json!({"name":name,"id":t.id,"seconds":self.seconds,"prefs":saved,"engine":if r["engine"]=="lwc"{"lwc"}else{"canvas"}}));
                }
                "desk_restore" => {
                    let item = &d["layouts"][position("layouts")?];
                    if item["id"] != t.id || item["seconds"] != self.seconds {
                        return Err("Chọn lại đúng phiên, kênh và độ dài nến".into());
                    }
                    restore = Some(item["prefs"].clone());
                }
                "desk_drop" => {
                    let i = position("layouts")?;
                    d["layouts"].as_array_mut().unwrap().remove(i);
                }
                "desk_note" => {
                    let text = short(&r["text"], 400)?;
                    if r.get("index").is_some() {
                        let i = position("notes")?;
                        d["notes"][i]["text"] = json!(text);
                    } else {
                        d["notes"].as_array_mut().unwrap().push(json!({"id":t.id,"text":text,"at":self.at,"source":t.source,"seconds":self.seconds}));
                    }
                }
                "desk_forget" => {
                    let i = position("notes")?;
                    d["notes"].as_array_mut().unwrap().remove(i);
                }
                _ => return Err("Sai thao tác".into()),
            }
            d["rev"] = json!(next);
            if !matches!(op, "desk_drop" | "desk_forget")
                && (d.to_string().len() > 256000
                    || self.store.used()?.saturating_add(300000) > self.quota)
            {
                return Err("Không đủ chỗ lưu thiết lập".into());
            }
            self.store.transaction(|| {
                if let Some(p) = restore {
                    self.store.put(&pref_key(&t.id, self.seconds), &p)?;
                }
                self.store.put(&key, &d)
            })?;
        }
        let events = calendar(t, self.at, &d["topics"]);
        // Hidden layout contents and later notes must not leak into a replay.
        for item in d["layouts"].as_array_mut().unwrap() {
            item.as_object_mut().unwrap().remove("prefs");
        }
        for (i, n) in d["notes"].as_array_mut().unwrap().iter_mut().enumerate() {
            n["index"] = json!(i)
        }
        d["notes"]
            .as_array_mut()
            .unwrap()
            .retain(|v| v["id"] == t.id && v["at"].as_u64().is_some_and(|x| x <= self.at));
        Ok(json!({"gen":self.generation,"id":t.id,"at":self.at,"desk":d,"events":events}))
    }
}

impl App {
    // Collect only state changes crossed while moving forward. Coalesce skips
    // to the latest visible phase of each event, never backfill notifications.
    pub(super) fn desk_notices(&self, t: &Tape, at: u64, frame: &V) -> Res<V> {
        if at <= self.at {
            return Ok(V::Null);
        }
        let d = self.store.get(&format!("desk-{}", t.symbol))?;
        let cfg = &d["alerts"];
        if cfg["enabled"] != true {
            return Ok(V::Null);
        }
        let mut pending = vec![];
        let mut emit = |tag: String, when: u64, priority: u8, message: &str| {
            if self.at < when && when <= at {
                pending.push((priority, tag, when, message.to_owned()));
            }
        };
        let incident = &frame["incident"];
        if let Some(ts) = incident["restored"].as_u64() {
            emit(format!("recovered-{ts}"), ts, 2, "Sổ lệnh đã đồng bộ lại")
        } else if let Some(ts) = incident["start"].as_u64() {
            emit(format!("gap-{ts}"), ts, 3, "Mất đồng bộ sổ lệnh")
        }
        if let Some(items) = calendar(t, at, &d["topics"])["items"].as_array() {
            for item in items {
                let name = item["name"].as_str().unwrap();
                let start = item["at"].as_u64().unwrap();
                let (ts, label) = match item["latest"]["known"].as_u64() {
                    Some(n) if n > start + 5000 => (n, "Đã có đính chính"),
                    Some(_) if at >= start + 5000 => (start + 5000, "Sau công bố"),
                    Some(n) => (n, "Đã xác minh công bố"),
                    None if at >= start => (start, "Đến giờ công bố"),
                    None => (start - 5000, "Sắp công bố"),
                };
                emit(format!("{name}-{ts}"), ts, 1, &format!("{name} · {label}"))
            }
        }
        if pending.is_empty() {
            return Ok(V::Null);
        }
        pending.sort_by_key(|v| std::cmp::Reverse(v.0));
        let mut new = vec![];
        self.store.transaction(|| {
            for (priority, tag, when, message) in pending {
                let k = format!("notify-{}-{tag}", t.id);
                if self.store.get(&k)?.is_null() {
                    self.store.put(&k, &json!(when))?;
                    new.push(json!({"at":when,"priority":priority,"message":message}));
                }
            }
            Ok(())
        })?;
        if new.is_empty() {
            return Ok(V::Null);
        }
        Ok(json!({"symbol":t.symbol,"cfg":cfg,"items":new}))
    }
}
