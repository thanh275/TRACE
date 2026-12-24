// One bounded checkpoint per tab configuration. The native worker may only
// advance through locally stored, closed bars from the configured market.
use super::{id, json, App, Memory, Res, V};
use crate::workspace::market_key;
use trace_domain::advisor::adaptive::Adaptive;

fn key(t: &V) -> Res<String> {
    Ok(format!("{}-adaptive-v1", id(t)?))
}
fn floor(at: u64, frame: u64) -> u64 {
    let shift = if frame == 604800 { 345600 } else { 0 };
    at.saturating_sub(shift) / frame * frame + shift
}
// Binance downloads a single forward-only M1 segment. Consume its
// committed prefix without looking at newer live rows across the gap.
// Exness backfills earlier resolutions in reverse order, so it must wait.
fn joined(t: &V) -> bool {
    t["download"]["done"] == true
        && t["latestBar"].as_u64().is_some_and(|last| {
            t["venue"] != "Binance"
                || t["download"]["segments"][0]["end"]
                    .as_u64()
                    .is_some_and(|end| last >= end)
        })
}
fn bounds(t: &V) -> Option<(u64, u64, u64)> {
    let frame = t["frame"].as_u64().filter(|n| *n >= 60)?;
    if t["reviewFrom"].is_u64() {
        return None;
    }
    let first = t["download"]["segments"]
        .as_array()?
        .iter()
        .filter(|seg| {
            seg["step"]
                .as_u64()
                .is_some_and(|step| step > 0 && frame.is_multiple_of(step))
        })
        .filter_map(|seg| seg["first"].as_u64())
        .min()?;
    let end = if joined(t) {
        floor(t["latestBar"].as_u64()?, frame)
    } else {
        let parts = t["download"]["segments"].as_array()?;
        if t["venue"] != "Binance" || parts.len() != 1 || parts[0]["step"] != 60 {
            return None;
        }
        let upper = (parts[0]["last"].as_u64()? + 60).min(parts[0]["cursor"].as_u64()?);
        floor(upper, frame)
    };
    let start = floor(first, frame);
    (end > start).then_some((frame, start, end))
}
impl App {
    fn read_adaptive(&self, t: &V) -> Res<Option<Adaptive>> {
        let value = self.store.get(&key(t)?)?;
        if value.is_null() {
            return Ok(None);
        }
        let a: Adaptive =
            serde_json::from_value(value).map_err(|_| "Không đọc được bộ nhớ chỉ báo")?;
        if a.frame != t["frame"].as_u64().unwrap_or(0) {
            return Err("Khung nghiên cứu đã thay đổi".into());
        }
        Ok(Some(a))
    }
    fn save_adaptive(&self, t: &V, a: &Adaptive) -> Res<()> {
        let value = json!(a);
        if value.to_string().len() > 262144
            || self.store.used()?.saturating_add(524288) > self.quota
        {
            return Err("Chưa đủ chỗ lưu nghiên cứu".into());
        }
        self.store.put(&key(t)?, &value)
    }
    pub(super) fn adaptive_view(&self, t: &V) -> Res<V> {
        let Some((_, _, end)) = bounds(t) else {
            return Ok(V::Null);
        };
        let Some(a) = self.read_adaptive(t)? else {
            return Ok(json!({"waiting":true}));
        };
        let mut view = a.view();
        view["end"] = json!(end);
        view["partialArchive"] = json!(!joined(t));
        view["ready"] = json!(a.ready());
        Ok(view)
    }
    pub(super) fn enriched(&self, m: &Memory, t: &V) -> V {
        let mut packet = m.packet();
        if let Ok(Some(a)) = self.read_adaptive(t) {
            if joined(t)
                && a.ready()
                && a.minute == m.last
                && a.cursor == floor(m.last, a.frame)
                && a.packet()["method"].is_string()
            {
                packet["historyStudy"] = a.packet();
            }
        }
        packet
    }
    pub(crate) fn adaptive_step(&self, r: &V) -> Res<V> {
        let w = self.store.get("workspace-v1")?;
        let mut jobs = vec![];
        for t in w["config"]["tabs"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|t| t["online"] == true)
        {
            let Some((frame, start, end)) = bounds(t) else {
                continue;
            };
            if r["op"] == "adaptive_jobs" {
                if self
                    .read_adaptive(t)
                    .is_ok_and(|a| a.is_none_or(|a| !a.ready() && (a.cursor < end || joined(t))))
                {
                    jobs.push(json!({"key":t["key"],"scope":id(t)?}));
                }
                continue;
            }
            if t["key"] != r["key"] || r["scope"] != id(t)? {
                continue;
            }
            let mut a = self
                .read_adaptive(t)?
                .unwrap_or_else(|| Adaptive::new(frame, start));
            if a.ready() {
                return Ok(json!({"ready":true}));
            }
            let span = frame * 18000_u64.min(120 * 86400 / frame);
            let to = (a.cursor + span).min(end);
            if to < a.cursor || a.start != start {
                return Err("Kho đã thay đổi, chờ đồng bộ".into());
            }
            if to > a.cursor {
                let page = self.store.chart_page(
                    &market_key(t)?,
                    &json!({"frame":frame,"from":a.cursor,"to":to}),
                )?;
                a.ingest(&page, to, t, false)?;
            }
            if to == end && joined(t) {
                a.freeze(t["latestBar"].as_u64().ok_or("Thiếu giờ nến")?);
            }
            self.save_adaptive(t, &a)?;
            let mut result = json!({"ready":a.ready(),"percent":(to-a.start)*100/(end-a.start)});
            if !joined(t) {
                let view = a.view();
                result["progress"] = json!({"partialArchive":true,"ready":false,"bars":view["bars"],"changes":view["changes"],
                    "through":to,"from":a.start,"end":end,"selection":view["selection"],"history":view["history"]});
            }
            return Ok(result);
        }
        if r["op"] == "adaptive_jobs" {
            Ok(json!({"jobs":jobs}))
        } else {
            Err("Tab không còn hoạt động".into())
        }
    }
    // Called only after a successful write to the venue store. Missing M1
    // evidence invalidates pending work, including after an offline interval.
    pub(crate) fn adaptive_live(&self, t: &V, rows: &V, fresh: bool) -> Res<()> {
        if !joined(t) || bounds(t).is_none() {
            return Ok(());
        }
        let Some(mut a) = self.read_adaptive(t)?.filter(|a| a.ready()) else {
            return Ok(());
        };
        let src = market_key(t)?;
        let rate = (t["feeBp"].as_f64().unwrap_or(0.)
            + t["slipBp"].as_f64().unwrap_or(0.)
            + t["spreadCost"].as_f64().unwrap_or(0.))
            / 10000.;
        let batch = rows.as_array().ok_or("Thiếu nến mới")?;
        let initial = a.minute;
        // At most one aggregated read per batch. Positions are managed at
        // minute resolution, and new signals require a fresh frame boundary.
        let Some(last) = batch.last().and_then(|b| b[0].as_u64()) else {
            return Ok(());
        };
        let end = floor(last + 60, a.frame);
        let from = a
            .cursor
            .max(floor(batch[0][0].as_u64().ok_or("Thiếu giờ")?, a.frame));
        let mut closed = if end > from {
            self.store
                .chart_page(&src, &json!({"frame":a.frame,"from":from,"to":end}))?
        } else {
            V::Null
        };
        let mut iter = closed["bars"]
            .take()
            .as_array()
            .cloned()
            .unwrap_or_default()
            .into_iter()
            .peekable();
        for b in batch {
            let time = b[0].as_u64().ok_or("Thiếu giờ nến")?;
            if time < a.minute {
                continue;
            }
            a.tick(b, t, rate)?;
            if a.minute.is_multiple_of(60)
                && floor(a.minute, a.frame) == a.minute
                && a.minute > a.cursor
            {
                let mut page = json!({"bars":[],"partial":[]});
                while iter
                    .peek()
                    .is_some_and(|x| x[0].as_u64().unwrap_or(0) < a.minute)
                {
                    let row = iter.next().ok_or("Thiếu nến đóng")?;
                    if row[0].as_u64() == Some(a.minute - a.frame) {
                        if closed["partial"]
                            .as_array()
                            .is_some_and(|p| p.contains(&row[0]))
                        {
                            page["partial"] = json!([row[0]]);
                        }
                        page["bars"] = json!([row]);
                    }
                }
                a.ingest(&page, a.minute, t, fresh && time == last)?;
            }
        }
        if initial != a.minute {
            self.store.transaction(|| {
                if !a.delta.is_empty() {
                    a.pages += 1;
                    self.store
                        .put(&format!("{}-log-{}", key(t)?, a.pages), &json!(a.delta))?;
                }
                self.save_adaptive(t, &a)
            })?;
        }
        Ok(())
    }
    pub(super) fn adaptive_log(&self, t: &V, r: &V) -> Res<V> {
        if r["scope"] != id(t)? {
            return Err("Cấu hình sổ đã đổi".into());
        }
        let a = self.read_adaptive(t)?.ok_or("Chưa có dữ liệu nghiên cứu")?;
        let mut page = r["page"]
            .as_u64()
            .filter(|v| *v <= a.pages)
            .ok_or("Sai trang")?;
        let mut list = vec![];
        for _ in 0..16 {
            if page == 0 {
                break;
            }
            let batch = self.store.get(&format!("{}-log-{page}", key(t)?))?;
            let rows = batch.as_array().ok_or("Thiếu trang nhật ký nghiên cứu")?;
            list.extend(rows.iter().rev().cloned());
            page -= 1;
        }
        Ok(json!({"records":list,"next":page}))
    }
}
