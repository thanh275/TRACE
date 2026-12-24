// Download-only cursor, independent of the latest closed minute and of the research books.
use super::{json, App, Res, V};
use crate::workspace::market_key;
const DAY: u64 = 86400;
pub(super) fn plan(ex: bool, until: u64, join: u64) -> V {
    let ranges = if ex {
        // Start just inside the rolling boundary. Coarser ranges cover the earlier dates.
        let m1 = (until - 365 * DAY + 180).div_ceil(300) * 300;
        let m5 = (until - 729 * DAY).div_ceil(900) * 900;
        let m15 = (until - 1094 * DAY).div_ceil(3600) * 3600;
        vec![
            (60, m1, join),
            (300, m5, m1.min(join)),
            (900, m15, m5.min(join)),
            (3600, 3600, m15.min(join)),
        ]
    } else {
        vec![(60, 60, join)]
    };
    let segments: Vec<_> = ranges
        .into_iter()
        .filter(|(_, lo, hi)| lo < hi)
        .map(|(step, lo, hi)| json!({"step":step,"cursor":lo,"end":hi,"rows":0}))
        .collect();
    json!({"segments":segments,"part":0,"rows":0,"done":false})
}
pub(super) fn job(t: &V, revision: u64, until: u64) -> Option<V> {
    let d = &t["download"];
    if t["online"] != true
        || d["error"].is_string()
        || t["reviewFrom"].is_u64()
    {
        return None;
    }
    // Before the very first live bar, the original join may be days old.
    // Reopen only complete UTC days on the selected BTCUSDT perpetual.
    // Do not advance the durable join here. A failed download must be a no-op.
    let midnight = until / DAY * DAY;
    let first = &d["segments"][0];
    let rolling = t["product"] == "futures" && t["symbol"] == "BTCUSDT"
        && !t["latestBar"].is_u64() && first["first"].is_u64()
        && first["step"] == 60 && first["end"] == t["next"]
        && first["end"].as_u64()? < midnight;
    if d["done"] == true && !rolling { return None; }
    let seg = if rolling { first } else { &d["segments"][d["part"].as_u64()? as usize] };
    let at = seg["cursor"].as_u64()?;
    let step = seg["step"].as_u64()?;
    let mut job = json!({"download":t["key"],"product":t["product"],"symbol":t["symbol"],"start":at,"step":step,"revision":revision,"limit":seg["end"]});
    if rolling {
        job["roll"] = json!(true);
        job["limit"] = json!(midnight);
    }
    if t["venue"] == "Exness" {
        job["end"] = json!(seg["end"].as_u64()?.min(at + 500 * step));
        job["apiSlot"] = json!(t["apiSlot"].as_u64().unwrap_or(1));
    }
    Some(job)
}
impl App {
    pub(super) fn write_history(&self, t: &mut V, r: &V) -> Res<V> {
        let j = &r["job"];
        let symbol = market_key(t)?;
        let ex = t["venue"] == "Exness";
        let lo = j["start"].as_u64().ok_or("Sai mốc đầu")?;
        let hi = j["limit"].as_u64().ok_or("Sai mốc cuối")?;
        let step = j["step"].as_u64().ok_or("Sai khung")?;
        let mut bars = r["bars"].as_array().ok_or("Thiếu nến")?.clone();
        let end = if ex {
            r["through"]
                .as_u64()
                .filter(|&n| n > lo && n <= j["end"].as_u64().unwrap_or(0) && n % step == 0)
                .ok_or("Sai khoảng lịch sử")?
        } else {
            if bars.is_empty() {
                return Err("Thiếu dữ liệu Binance".into());
            }
            bars.retain(|b| b[0].as_u64().is_none_or(|at| at < hi));
            hi
        };
        let mut rejected = Vec::new();
        let mut last = None;
        if !ex {
            for row in &bars {
                let at = row[0]
                    .as_u64()
                    .filter(|&n| {
                        n >= lo && n < hi && n % 60 == 0 && last.is_none_or(|prior| n > prior)
                    })
                    .ok_or("Sai mốc Binance")?;
                last = Some(at);
                if row.as_array().is_some_and(|a| a.len() == 2) {
                    if row[1][0] != at * 1000 || !row[1].as_array().is_some_and(|a| a.len() == 12) {
                        return Err("Sai nến cách ly".into());
                    }
                    rejected.push(row[1].clone());
                }
            }
            bars.retain(|row| !row.as_array().is_some_and(|a| a.len() == 2));
        }
        let mut through = end;
        if !bars.is_empty() {
            let stored = self.store.write_candles(
                &symbol,
                lo..end,
                &bars,
                self.quota,
                self.id(),
                Some(step),
            )?;
            if !ex {
                through = stored
            }
        }
        if !rejected.is_empty() {
            self.store
                .save_rejected(&symbol, lo, &rejected, self.quota, self.id())?;
            through = last.ok_or("Thiếu mốc")? + 60;
        }
        if j["roll"] == true {
            let boundary = t["next"].as_u64().ok_or("Thiếu mốc nối")?.max(through);
            let d = &mut t["download"];
            d["segments"][0]["end"] = json!(boundary);
            d["part"] = json!(0);
            d["done"] = json!(false);
            t["next"] = json!(boundary);
        }
        let d = &mut t["download"];
        if symbol=="um_BTCUSDT" && lo==60 && bars.first().and_then(|r|r[0].as_u64()).is_some_and(|t| t>=1577836800) {
            d["missing"]=json!(true);
            d["prefixMissing"]=json!(true);
        }
        if !rejected.is_empty() {
            d["rejected"] = json!(d["rejected"].as_u64().unwrap_or(0) + rejected.len() as u64)
        }
        let part = d["part"].as_u64().ok_or("Sai tiến độ")? as usize;
        let seg = &mut d["segments"][part];
        if seg["first"].is_null() && !bars.is_empty() {
            seg["first"] = bars[0][0].clone()
        }
        if let Some(last) = bars.last() {
            seg["last"] = last[0].clone()
        }
        seg["rows"] = json!(seg["rows"].as_u64().unwrap_or(0) + bars.len() as u64);
        seg["cursor"] = json!(through);
        let empty = seg["rows"] == 0;
        d["rows"] = json!(d["rows"].as_u64().unwrap_or(0) + bars.len() as u64);
        if through >= hi {
            d["part"] = json!(part + 1);
            if empty {
                d["missing"] = json!(true)
            }
            if d["segments"]
                .as_array()
                .is_some_and(|a| a.len() == part + 1)
            {
                d["done"] = json!(true);
            }
        }
        Ok(
            json!({"stored":true,"end":through,"alerts":[],"consult":false,"targets":[{"key":j["download"],"download":d}]}),
        )
    }
}
