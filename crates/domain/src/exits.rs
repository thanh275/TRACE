//! Paired buy-only counterfactuals. No writes, network, live accounts or future observations.
use crate::{
    paper::Book,
    session::{prices, quote, terms},
    Res, Tape,
};
use serde_json::{json, Value as V};

#[derive(Clone, Copy)]
struct Tick {
    at: u64,
    bid: u64,
    ask: u64,
}

#[derive(Clone, Copy)]
struct Rule {
    name: &'static str,
    stop: u64,
    target: Option<u64>,
}

struct Trial {
    book: Book,
    fee: u64,
    budget: u64,
    start: u64,
    end: u64,
    n: usize,
    vol: u64,
    trigger: u64,
    gap: u64,
    fixed: Rule,
}

fn param(v: &V, key: &str, min: u64, max: u64) -> Res<u64> {
    v[key]
        .as_u64()
        .filter(|n| (min..=max).contains(n))
        .ok_or_else(|| {
            "Kiểm tra giá, số báo giá và hệ số (tối đa 100, hai chữ số thập phân).".into()
        })
}

// Keep only fields used to reproduce this experiment.
pub fn lock(t: &Tape, start: u64, v: &V) -> Res<V> {
    let (bid, ask) = prices(t, start).ok_or("Cần kênh Bid/Ask tại mốc phát")?;
    let seconds = param(v, "seconds", 1, 300)?;
    if ![1, 3, 5, 10, 15, 30, 60, 180, 300].contains(&seconds)
        || start + seconds * 1000 > t.duration
    {
        return Err("Thời hạn vượt phiên hoặc không được hỗ trợ".into());
    }
    if seconds <= 1 {
        return Err("Cần thời hạn dài hơn độ trễ 1 giây".into());
    }
    let stop = param(v, "stop", 1, 1_000_000_000)?;
    let target = param(v, "target", 1, 1_000_000_000)?;
    if stop >= bid || target <= ask {
        return Err("Cắt lỗ phải dưới Bid và chốt lời trên Ask".into());
    }
    Ok(json!({"stop":stop,"target":target,"seconds":seconds,
        "window":param(v,"window",3,10000)?,"multiple":param(v,"multiple",1,10000)?,
        "activate":param(v,"activate",0,10000)?,"gap":param(v,"gap",1,10000)?}))
}

impl Trial {
    // Both adaptive methods use the same strictly pre-entry interval.
    fn rules(&self, history: &[Tick], entry: Tick) -> Vec<(&'static str, Option<Rule>)> {
        let mut vol = None;
        let mut pivots = None;
        if history.len() >= self.n {
            let w = &history[history.len() - self.n..];
            let total: u64 = w.windows(2).map(|ab| ab[0].bid.abs_diff(ab[1].bid)).sum();
            let width = (total * self.vol).div_ceil((self.n as u64 - 1) * 100);
            if width > 0 && width < entry.bid {
                vol = Some(Rule {
                    name: "vol",
                    stop: entry.bid - width,
                    target: Some(entry.ask + width),
                });
            }
            let mut low = None;
            let mut high = None;
            for p in w.windows(3) {
                let (a, b, c) = (p[0].bid, p[1].bid, p[2].bid);
                if a > b && b < c {
                    low = Some(low.unwrap_or(b).min(b))
                }
                if a < b && b > c {
                    high = Some(high.unwrap_or(b).max(b))
                }
            }
            if let (Some(stop), Some(target)) = (low, high) {
                if stop < entry.bid && target > entry.ask {
                    pivots = Some(Rule {
                        name: "pivots",
                        stop,
                        target: Some(target),
                    })
                }
            }
        }
        let valid = self.fixed.stop < entry.bid && self.fixed.target.is_some_and(|x| x > entry.ask);
        vec![
            (
                "time",
                Some(Rule {
                    name: "time",
                    target: None,
                    ..self.fixed
                }),
            ),
            ("fixed", valid.then_some(self.fixed)),
            ("vol", vol),
            ("pivots", pivots),
            (
                "trail",
                Some(Rule {
                    name: "trail",
                    target: None,
                    ..self.fixed
                }),
            ),
        ]
    }

    fn simulate(&self, rule: Rule, ticks: &[Tick], cutoff: u64) -> V {
        let entry = ticks[0];
        let risk = entry.ask - rule.stop + self.fee * 2;
        let steps = u64::from(self.book.capacity_steps(risk, entry.ask + self.fee));
        if steps == 0 {
            return json!({"kind":rule.name,"status":"capacity","risk":risk});
        }
        let mut stop = rule.stop;
        let mut changes = Vec::new();
        let mut closed = None;
        let mut peak = entry.bid;
        let mut worst = entry.bid;
        let time = rule.name == "time";
        for tick in &ticks[1..] {
            worst = worst.min(tick.bid);
            let reason = if !time && tick.bid <= stop {
                Some(if stop > rule.stop { "trail" } else { "stop" })
            } else if rule.target.is_some_and(|x| tick.bid >= x) {
                Some("target")
            } else {
                None
            };
            if let Some(reason) = reason {
                closed = Some((reason, *tick));
                break;
            }
            if rule.name == "trail" && tick.bid > peak {
                peak = tick.bid;
                // Activation uses net profit, after both fees. Stop applies from the next tick.
                if peak >= entry.ask + 2 * self.fee + (risk * self.trigger).div_ceil(100) {
                    let next = peak.saturating_sub((risk * self.gap).div_ceil(100));
                    if next > stop {
                        stop = next;
                        changes.push(json!({"at":tick.at,"peak":peak,"stop":stop}));
                    }
                }
            }
        }
        if closed.is_none() && cutoff == self.end {
            closed = Some(("time", *ticks.last().unwrap()));
        }
        let mut row = json!({"kind":rule.name,"status":"open","risk":risk,"max_steps":steps,
            "stop":(!time).then_some(rule.stop),"target":rule.target,"last_stop":(!time).then_some(stop),
            "changes":changes,"adverse":entry.ask-worst+2*self.fee});
        if let Some((reason, tick)) = closed {
            row["status"] = json!("closed");
            row["exit"] = json!({"reason":reason,"at":if reason=="time"{self.end}else{tick.at},
                "known":tick.at,"bid":tick.bid,"net_step":tick.bid as i64-entry.ask as i64-2*self.fee as i64});
        }
        row
    }

    fn case(&self, ticks: &[Tick], cutoff: u64, delay: u64) -> V {
        let ready = self.start + delay * 1000;
        let mut result = json!({"delay":delay,"ready":ready,"status":"waiting"});
        if ready >= self.end {
            result["status"] = json!("expired");
            return result;
        }
        let index = ticks.partition_point(|p| p.at < ready);
        let Some(&entry) = ticks.get(index).filter(|t| t.at < self.end) else {
            if cutoff == self.end {
                result["status"] = json!("expired")
            }
            return result;
        };
        result["entry"] = json!({"at":entry.at,"ask":entry.ask,"bid":entry.bid});
        result["history"] = json!({"count":self.n.min(index),"first":ticks[index.saturating_sub(self.n)].at,"last":ticks[index-1].at});
        if entry.bid <= self.fixed.stop {
            result["status"] = json!("invalid_stop");
            return result;
        }
        let mut rows = Vec::new();
        for (name, rule) in self.rules(&ticks[..index], entry) {
            rows.push(match rule{
                Some(r)=>self.simulate(r,&ticks[index..],cutoff),
                None=>json!({"kind":name,"status":if index<self.n && name!="fixed" {"history"}else{"levels"}}),
            });
        }
        // If available capital binds first, reduce the shared risk budget too.
        // Whole steps may leave a small unused remainder in each branch.
        let affordable = u64::from(self.book.capacity_steps(1, entry.ask + self.fee));
        let shared = rows
            .iter()
            .filter(|r| r.get("max_steps").is_some())
            .filter_map(|r| r["risk"].as_u64())
            .min()
            .map_or(0, |min_risk| {
                self.budget.min(affordable.saturating_mul(min_risk))
            });
        result["shared_cap"] = json!(shared);
        let common = rows.iter().filter_map(|r| r["max_steps"].as_u64()).min();
        for row in &mut rows {
            if let Some(n) = row["max_steps"].as_u64() {
                let primary = n.min(shared / row["risk"].as_u64().unwrap());
                for (key, steps) in [("primary", primary), ("control", common.unwrap())] {
                    if steps == 0 {
                        continue;
                    }
                    let mut value = json!({"steps":steps,"planned":steps*row["risk"].as_u64().unwrap(),
                        "fees":steps*2*self.fee, "adverse":steps*row["adverse"].as_u64().unwrap()});
                    if let Some(net) = row["exit"]["net_step"].as_i64() {
                        value["net"] = json!(net * steps as i64);
                    }
                    row[key] = value;
                }
            }
        }
        result["complete"] = json!(rows
            .iter()
            .all(|r| r["status"] == "closed" && r.get("primary").is_some()));
        result["status"] = json!("entered");
        result["common"] = json!(common);
        result["rows"] = json!(rows);
        result
    }
}

pub fn compare(t: &Tape, config: &V, plan: &V, start: u64, as_of: u64) -> Res<V> {
    if start > as_of || as_of > t.duration {
        return Err("Mốc phát lại không hợp lệ".into());
    }
    let p = lock(t, start, plan)?;
    let (capital, limits, fee) = terms(t, config)?;
    let run = Trial {
        book: Book::new(capital, 1, limits).map_err(|_| "Sai giới hạn")?,
        fee,
        budget: limits.position.min(limits.portfolio).min(limits.daily_loss),
        start,
        end: start + 1000 * p["seconds"].as_u64().unwrap(),
        n: p["window"].as_u64().unwrap() as usize,
        vol: p["multiple"].as_u64().unwrap(),
        trigger: p["activate"].as_u64().unwrap(),
        gap: p["gap"].as_u64().unwrap(),
        fixed: Rule {
            name: "fixed",
            stop: p["stop"].as_u64().unwrap(),
            target: p["target"].as_u64(),
        },
    };
    let cutoff = as_of.min(run.end);
    let mut ticks = Vec::new();
    for e in &t.events {
        let at = e["known"].as_u64().ok_or("Thiếu mốc báo giá")?;
        if at > cutoff {
            break;
        }
        let (bid, ask) = quote(t, e).ok_or("Thiếu Bid/Ask, không thể xác minh đường giá")?;
        ticks.push(Tick { at, bid, ask });
    }
    let (bid, ask) = prices(t, start).ok_or("Thiếu mốc đầu")?;
    let cases = [1, 3, 5, 10].map(|delay| run.case(&ticks, cutoff, delay));
    let mut forecast = json!({"side":"buy","mid2":bid+ask});
    if cutoff == run.end {
        let last = ticks.last().ok_or("Thiếu giá cuối")?;
        forecast["end_mid2"] = json!(last.bid + last.ask);
        forecast["known"] = json!(last.at);
    }
    Ok(
        json!({"version":"M5-exit-1","asset":t.symbol,"tape":t.id,"start":start,"end":run.end,
        "as_of":cutoff,"config":config,"plan":p,"risk_cap":run.budget,"forecast":forecast,"cases":cases}),
    )
}
