// Read immutable evidence in bounded chunks. The cursor points into the snapshot
// captured by study_read, so later candles cannot shift the pages being read.
use super::{id, json, App, Res, V};
use crate::workspace::FRAMES;

impl App {
    pub(crate) fn overview(&self) -> Res<V> {
        let workspace = self.store.get("workspace-v1")?;
        let mut entries = vec![];
        for tab in workspace["config"]["tabs"].as_array().into_iter().flatten() {
            let saved = self.store.get(&id(tab)?)?;
            let main = &saved["frames"][0];
            let a = self.adaptive_view(tab).unwrap_or(V::Null);
            let research = if a.is_null() {
                V::Null
            } else {
                json!({"ready":a["ready"],"bars":a["bars"],"predicted":a["forward"]["predicted"],"through":a["through"],"partialArchive":a["partialArchive"]})
            };
            entries.push(
                json!({"tab":tab,"research":research,"last":main["last"],"count":main["count"],
               "gaps":main["gaps"],"closed":main["closed"],"blocked":main["blocked"],
               "fixed":main["fixed"],"managed":main["managed"]}),
            );
        }
        Ok(json!({"revision":workspace["config"]["revision"],"entries":entries,"used":self.store.used()?,"quota":self.quota}))
    }

    // Replay cannot import data or see later candles than the chosen journal snapshot.
    // Resolve venue, account slot and product exclusively from the saved tab.
    pub(super) fn study_window(&self, t: &V, name: &str, config: &V, r: &V) -> Res<V> {
        use crate::workspace::{market_key, pair};
        if r["scope"] != name {
            return Err("Sổ đã đổi. Hãy mở lại nhật ký.".into());
        }
        let latest = self.store.get(name)?["seq"].as_u64().unwrap_or(0);
        let seq = r["seq"]
            .as_u64()
            .filter(|&n| n > 0 && n <= latest)
            .ok_or("Không có phiên đối chứng")?;
        let limit = self.store.get(&format!("{name}-page-{seq}"))?["to"]
            .as_u64()
            .ok_or("Thiếu mốc chốt")?;
        let start = r["start"]
            .as_u64()
            .filter(|s| s.is_multiple_of(60))
            .ok_or("Sai phút đầu")?;
        let end = r["end"]
            .as_u64()
            .filter(|e| e.is_multiple_of(60) && *e > start && *e - start <= 604800 && *e <= limit)
            .ok_or("Khoảng yêu cầu vượt dữ liệu đã chốt")?;
        let bars = if t["next"].is_u64() {
            let code = market_key(t)?;
            let mut data = Vec::new();
            let mut from = start;
            while from < end {
                let to = (from / 86400 * 86400 + 86400).min(end);
                data.extend(self.store.minute_range(&code, from, to)?);
                from = to;
            }
            data
        } else {
            let code = pair(t["key"].as_str().ok_or("Thiếu mã")?);
            config["history"][code]
                .as_array()
                .ok_or("Chưa có CSV")?
                .iter()
                .filter(|r| r[0].as_u64().is_some_and(|s| (start..end).contains(&s)))
                .cloned()
                .collect()
        };
        Ok(json!({"bars":bars,"limit":limit}))
    }

    // Immutable backwards links skip all batches without forecasts. A request
    // cannot cross into another study or read newer records after the first page.
    pub(super) fn scores(&self, name: &str, r: &V) -> Res<V> {
        if r["scope"] != name {
            return Err("Đã đổi sổ. Mở lại so sánh.".into());
        }
        let latest = self.store.get(name)?["scoreHead"].as_u64().unwrap_or(0);
        let mut page = r["page"].as_u64().filter(|&n| n <= latest)
            .ok_or("Mốc dự báo không hợp lệ")?;
        let mut records = vec![];
        for _ in 0..64 {
            if page == 0 || records.len() >= 128 { break; }
            let batch = self.store.get(&format!("{name}-page-{page}"))?;
            let list = batch["scores"].as_array().filter(|v| !v.is_empty())
                .ok_or("Thiếu chứng từ dự báo")?;
            records.extend(list.iter().cloned());
            page = batch["prevScore"].as_u64().filter(|&p| p < page)
                .ok_or("Chuỗi dự báo bị gián đoạn")?;
        }
        Ok(json!({"records":records,"next":page}))
    }

    pub(super) fn journal(&self, t: &V, name: &str, r: &V) -> Res<V> {
        if r["scope"] != name {
            return Err("Sổ đã thay đổi. Mở lại nhật ký.".into());
        }
        let saved = self.store.get(name)?;
        let frame = r["frame"]
            .as_u64()
            .filter(|n| FRAMES.contains(n))
            .ok_or("Sai khung")?;
        let kind = r["kind"]
            .as_str()
            .filter(|s| matches!(*s, "trade" | "signal"))
            .ok_or("Sai loại nhật ký")?;
        let origin = r["origin"]
            .as_str()
            .filter(|s| matches!(*s, "all" | "current" | "csv" | "history" | "unknown"))
            .ok_or("Sai nguồn")?;
        let start = r["start"].as_u64().ok_or("Thiếu mốc đầu")?;
        let end = r["end"]
            .as_u64()
            .filter(|n| *n > start)
            .ok_or("Sai khoảng ngày")?;
        let mut page = r["page"]
            .as_u64()
            .filter(|n| *n <= saved["seq"].as_u64().unwrap_or(0))
            .ok_or("Sai trang")?;
        let mut offset = r["offset"].as_u64().ok_or("Sai vị trí")?;
        let mut records = vec![];
        let mut budget = 64;
        'scan: while page > 0 && budget > 0 {
            budget -= 1;
            let batch = self.store.get(&format!("{name}-page-{page}"))?;
            let events = batch["events"].as_array().ok_or("Thiếu chứng từ của sổ")?;
            if offset > events.len() as u64 {
                return Err("Sai vị trí".into());
            }
            if batch["to"].as_u64().is_some_and(|at| at < start) {
                page = 0;
                break;
            }
            if batch["from"].as_u64().unwrap_or(0) < end {
                for e in events.iter().rev().skip(offset as usize) {
                    offset += 1;
                    if e["frame"].as_u64().or(t["frame"].as_u64()) != Some(frame) {
                        continue;
                    }
                    let (record, plan) = if kind == "trade" {
                        if e["exit"].is_null() {
                            continue;
                        }
                        (&e["exit"], &e["exit"]["trade"]["plan"])
                    } else {
                        let d = &e["decision"];
                        // An exit between frame boundaries may repeat a prior decision.
                        if d["time"] != e["at"] || d["status"] != "experiment" {
                            continue;
                        }
                        (d, d)
                    };
                    let at = e["at"].as_u64().ok_or("Sai mốc")?;
                    if at < start
                        || at >= end
                        || (origin != "all"
                            && plan["origin"].as_str().unwrap_or("unknown") != origin)
                    {
                        continue;
                    }
                    records.push(record.clone());
                    if records.len() == 80 {
                        if offset == events.len() as u64 {
                            page -= 1;
                            offset = 0
                        }
                        break 'scan;
                    }
                }
            }
            page -= 1;
            offset = 0;
        }
        Ok(
            json!({"records":records,"next":if page==0{V::Null}else{json!({"page":page,"offset":offset})}}),
        )
    }

    // One bundle per closed minute, retained separately from the full audit trail.
    pub(super) fn record_alerts(&self, name: &str, alerts: &[V]) -> Res<()> {
        let key = format!("{name}-inbox");
        let mut inbox = self.store.get(&key)?;
        let mut items = inbox["items"].as_array().cloned().unwrap_or_default();
        let at = &alerts[0]["at"];
        if items.last().is_some_and(|b| b["at"] == *at) {
            return Ok(());
        }
        items.push(json!({"at":at,"alerts":alerts}));
        if items.len() > 64 {
            items.drain(..items.len() - 64);
        }
        inbox["items"] = json!(items);
        self.store.put(&key, &inbox)
    }
    pub(crate) fn inbox(&self, r: &V) -> Res<V> {
        let workspace = self.store.get("workspace-v1")?;
        let tabs = &workspace["config"]["tabs"];
        let mut groups = vec![];
        for t in tabs.as_array().into_iter().flatten() {
            let name = id(t)?;
            let key = format!("{name}-inbox");
            let mut inbox = self.store.get(&key)?;
            if inbox.is_null() {
                continue;
            }
            let mut read = inbox["read"].as_u64().unwrap_or(0);
            let items = inbox["items"]
                .as_array()
                .ok_or("Không đọc được thông báo")?;
            if let Some(mark) = r["seen"].get(&name).and_then(V::as_u64) {
                // Do not mark alerts that arrived after the user opened the panel.
                if mark > read && items.iter().any(|b| b["at"] == mark) {
                    read = mark;
                    inbox["read"] = json!(read);
                    self.store.put(&key, &inbox)?;
                }
            }
            groups.push(json!({"key":t["key"],"scope":name,"read":read,"items":inbox["items"]}));
        }
        Ok(json!({"groups":groups}))
    }
}
