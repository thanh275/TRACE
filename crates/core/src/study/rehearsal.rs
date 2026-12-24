// This path constructs a fresh indicator engine for each frame. It never
// reads the live strategy, sends alerts, or writes into the workspace.
use super::{id, json, App, Res, V};
use crate::workspace::{market_key, pair};
use trace_domain::advisor::adaptive::Adaptive;

const DAY: u64 = 86_400;
impl App {
    pub(super) fn rehearse(&self, tab: &V, config: &V, r: &V) -> Res<V> {
        if r["scope"] != id(tab)? || r["revision"] != config["config"]["revision"] {
            return Err("Đã thay đổi tab. Mở lại kiểm thử.".into());
        }
        let frame = r["frame"]
            .as_u64()
            .filter(|n| matches!(n, 60 | 180 | 300 | 900 | 1800 | 3600 | 14400))
            .ok_or("Chọn khung từ M1 tới H4")?;
        let days = r["days"]
            .as_u64()
            .filter(|n| matches!(n, 1 | 3 | 7))
            .ok_or("Chọn 1, 3 hoặc 7 ngày")?;
        let csv = &config["history"][pair(tab["key"].as_str().ok_or("Thiếu mã")?)];
        let online_source = tab["next"].is_u64();
        let upper = if online_source {
            let stored = tab["download"]["segments"][0]
                .get("last")
                .filter(|_| tab["download"]["segments"][0]["step"] == 60)
                .and_then(V::as_u64)
                .map_or(0, |n| n + 60);
            stored.max(tab["latestBar"].as_u64().unwrap_or(0))
        } else {
            csv.as_array()
                .and_then(|a| a.last())
                .and_then(|x| x[0].as_u64())
                .map_or(0, |n| n + 60)
        };
        let end = r["end"]
            .as_u64()
            .filter(|n| *n <= upper && n.is_multiple_of(60))
            .ok_or("Mốc cuối vượt phần M1 đã lưu")?
            / frame
            * frame;
        let cut = end.saturating_sub(days * DAY);
        if cut == 0 {
            return Err("Không đủ lịch sử".into());
        }
        let start = cut.saturating_sub((128 * frame).min(14 * DAY));
        let mut rows = Vec::new();
        if online_source {
            let src = market_key(tab)?;
            let mut pos = start;
            while pos < end {
                let to = (pos + DAY).min(end);
                rows.extend(self.store.minute_range(&src, pos, to)?);
                pos = to;
            }
        } else {
            rows.extend(
                csv.as_array()
                    .ok_or("Chưa có M1")?
                    .iter()
                    .filter(|x| x[0].as_u64().is_some_and(|t| (start..end).contains(&t)))
                    .cloned(),
            );
        }
        let mut settings = tab.clone();
        settings["frame"] = json!(frame);
        Adaptive::rehearse(&settings, &rows, start, cut, end, frame)
    }
}
