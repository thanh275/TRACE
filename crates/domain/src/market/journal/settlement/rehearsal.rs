// Independent historical paper accounts. Reconstruction from sealed research
// files only. Never infer a fill from a price without displayed size.
use super::*;
pub mod checkpoint;
use crate::{
    calendar::Zone,
    market::journal::signals::Signals,
    paper::{Action, Book},
    Res,
};

#[derive(serde::Serialize, serde::Deserialize)]
struct Open {
    order: u64,
    qty: i64,
    stop: i64,
    paid: i128,
    end: u64,
    entered: u64,
    ask: i64,
    due: Option<(u64, bool)>,
}
#[derive(serde::Serialize, serde::Deserialize)]
struct Lane {
    role: String,
    delay: u64,
    primary: bool,
    small: bool,
    scenario: usize,
    book: Book,
    seq: u64,
    open: Option<Open>,
    pending: Option<(u64, u64)>,
    blocked: bool,
    counts: V,
    fills: Vec<V>,
    day: u32,
    streak: u64,
    unwon: u64,
}
impl Lane {
    fn count(&mut self, k: &str) {
        self.counts[k] = json!(self.counts[k].as_u64().unwrap_or(0) + 1)
    }
    fn gap(&mut self) {
        if self.pending.take().is_some() {
            self.count("lost_entry")
        }
        if self.open.is_some() {
            self.blocked = true
        }
    }
    fn apply(&mut self, a: Action) -> Res<()> {
        self.seq += 1;
        self.book
            .replay_step(self.seq, a)
            .map_err(|_| "Không thể cập nhật sổ mô phỏng".into())
    }
    fn quote(&mut self, ms: u64, q: [i64; 4], day: u32, t: &Terms, daily: Option<u64>) -> Res<()> {
        if self.blocked {
            return Ok(());
        }
        if self.open.is_none() && self.day == day {
            return Ok(());
        }
        let bid = t.price(q[0], self.scenario, false);
        let floating = self
            .open
            .as_ref()
            .map_or(0, |p| cost(bid, p.qty, t.fee[1], false) - p.paid);
        self.book
            .replay_mark(
                day,
                floating.try_into().map_err(|_| "Số tiền ngoài giới hạn")?,
            )
            .map_err(|_| "Sai ngày")?;
        if day != self.day {
            self.day = day;
            if let Some(n) = daily {
                self.book.set_day_limit(n)
            }
        }
        let Some(p) = self.open.as_mut() else {
            return Ok(());
        };
        if p.due.is_none() && (q[0] <= p.stop || ms >= p.end) {
            p.due = Some((ms, q[0] <= p.stop))
        }
        let Some((due, stop)) = p.due else {
            return Ok(());
        };
        if q[1] < p.qty {
            return Ok(());
        }
        let p = self.open.take().unwrap();
        self.apply(Action::Close {
            order: p.order,
            steps: 1,
            gross: floating.try_into().map_err(|_| "Sai tiền")?,
            fee: 0,
        })?;
        self.streak = if floating < 0 { self.streak + 1 } else { 0 };
        self.unwon = if floating > 0 {
            0
        } else {
            self.unwon + u64::from(floating < 0)
        };
        self.count(if due == ms { "on_time" } else { "delayed" });
        self.fills.push(json!({"entered":p.entered,"entry_e8":p.ask.to_string(),"qty_e8":p.qty.to_string(),"due":due,"exit":ms,"wait_ms":ms-due,"stop":stop,"price_e8":bid.to_string(),"net_e8":floating.to_string(),"on_time":ms==due}));
        Ok(())
    }
    fn enter(&mut self, ms: u64, end: u64, q: [i64; 4], t: &Terms, step: i64) -> Res<()> {
        let ask = t.price(q[2], self.scenario, true);
        let normal = i128::from(t.price(q[2], 0, true));
        let tick = i128::from(t.tick);
        let stop = (normal * (PPM - i128::from(t.stop)) / PPM / tick * tick) as i64;
        if stop <= 0 {
            self.count("risk");
            return Ok(());
        }
        let scenario = self.scenario;
        let values = |qty| {
            let paid = cost(ask, qty, t.fee[0], true);
            let risk = paid - cost(t.price(stop, scenario, false), qty, t.fee[1], false);
            (paid, risk)
        };
        let fits = |qty| {
            let (a, r) = values(qty);
            r > 0
                && a <= i128::from(u64::MAX)
                && r <= i128::from(u64::MAX)
                && self.book.capacity_steps(r as u64, a as u64) > 0
        };
        let mut qty = t.qty;
        if !fits(qty) {
            if !self.small {
                self.count("risk");
                return Ok(());
            }
            let (mut lo, mut hi) = (0, qty / step);
            while lo < hi {
                let mid = (lo + hi + 1) / 2;
                if fits(mid * step) {
                    lo = mid
                } else {
                    hi = mid - 1
                }
            }
            if lo == 0 {
                self.count("risk");
                return Ok(());
            }
            qty = lo * step;
            self.count("reduced")
        }
        if q[3] < qty {
            self.count("short_entry");
            return Ok(());
        }
        let (paid, risk) = values(qty);
        self.apply(Action::Reserve {
            symbol: 1,
            steps: 1,
            risk_per_step: risk as u64,
            collateral_per_step: paid as u64,
        })?;
        let order = self.seq;
        self.apply(Action::Fill {
            order,
            steps: 1,
            fee: 0,
        })?;
        self.open = Some(Open {
            order,
            qty,
            stop,
            paid,
            end,
            entered: ms,
            ask,
            due: None,
        });
        self.count("bought");
        Ok(())
    }
    fn view(&self, threshold: Option<u64>) -> V {
        let p=self.open.as_ref().map(|x|json!({"entered":x.entered,"end":x.end,"due":x.due,"qty_e8":x.qty.to_string(),"entry_e8":x.ask.to_string(),"stop_e8":x.stop.to_string()}));
        json!({"role":self.role,"delay":self.delay,"primary":self.primary,"counts":self.counts,"blocked":self.blocked,
       "open":p,"pending":self.pending,"balance_e8":self.book.balance().to_string(),"fills":self.fills,"streak":self.streak,"unwon":self.unwon,
       "warning":threshold.is_some_and(|n|self.streak>=n),"risk_locked":self.book.reduce_only()})
    }
}

pub struct Replay {
    clock: Clock,
    window: VecDeque<Close>,
    tail: Vec<(u64, [i64; 4])>,
    signals: Signals,
    lanes: Vec<Lane>,
    terms: Terms,
    step: i64,
    zone: Zone,
    mask: u8,
    config: V,
    daily: Option<u64>,
    warning: Option<u64>,
    gaps: u64,
}
impl Replay {
    pub fn new(config: &V, group: &V) -> Res<Self> {
        let (capital, limits, _) = crate::session::group_limits("USDT", group)?;
        let zone = Zone::new(group["zone"].as_str().ok_or("Thiếu múi giờ")?)?;
        let g = &config["registration"];
        let tick = g["tick_e8"]
            .as_i64()
            .filter(|n| *n > 0)
            .ok_or("Thiếu bước giá")?;
        let terms = Terms::new(g, tick)?;
        let step = crate::market::fixed(&group["step"], false)?;
        if terms.qty % step != 0 {
            return Err("Khối lượng đã khóa không chia hết cho bước".into());
        }
        let limits = crate::paper::Limits {
            position: limits.position * 10000,
            portfolio: limits.portfolio * 10000,
            daily_loss: limits.daily_loss * 10000,
        };
        let mut lanes = vec![];
        let e = &config["execution"];
        eligibility::validate(e)?;
        let primary = e["required"]
            .as_array()
            .and_then(|a| a.iter().filter_map(V::as_u64).max());
        for role in ["main", "personal", "mid", "trade", "stress", "reduced"] {
            for d in e["delays"].as_array().ok_or("Thiếu độ trễ")? {
                let delay = num(d)?;
                lanes.push(Lane {
                    role: role.into(),
                    delay,
                    primary: Some(delay) == primary && role == "main" && e["measured"] == true,
                    small: role == "reduced",
                    scenario: usize::from(role == "stress"),
                    book: Book::new(capital * 10000, 0, limits)
                        .map_err(|_| "Sai vốn")?
                        .with_drawdown(group["drawdown_bps"].as_u64()),
                    seq: 0,
                    open: None,
                    pending: None,
                    blocked: false,
                    counts: json!({}),
                    fills: vec![],
                    day: 0,
                    streak: 0,
                    unwon: 0,
                });
            }
        }
        let daily = (group["daily"]["mode"] == "pct")
            .then(|| group["daily"]["value"].as_u64())
            .flatten();
        Ok(Self {
            clock: Clock::default(),
            window: VecDeque::new(),
            tail: vec![],
            signals: Signals::default(),
            lanes,
            terms,
            step,
            zone,
            mask: num(&config["mask"])? as u8,
            config: config.clone(),
            daily,
            warning: group["loss_streak"].as_u64(),
            gaps: 0,
        })
    }
    fn gap(&mut self) {
        self.gaps += 1;
        self.window.clear();
        self.tail.clear();
        for l in &mut self.lanes {
            l.gap()
        }
    }
    pub fn push(&mut self, s: Segment, separate: bool) -> Res<()> {
        self.process(s, separate, false)
    }
    fn process(&mut self, mut s: Segment, separate: bool, within_stream: bool) -> Res<()> {
        if !s.usable || s.mask != self.mask || s.tick != self.terms.tick {
            return Err("Sai phạm vi phiên diễn tập".into());
        }
        if !within_stream && (separate || !self.clock.follows(&s)) {
            if self.clock.previous.is_some() || !self.window.is_empty() || !self.tail.is_empty() {
                self.gap()
            }
            self.clock = Clock::default();
        }
        for (t, point) in self.clock.read(&s) {
            let Some(close) = point else {
                self.gap();
                continue;
            };
            let now = (t + 1) * 1000;
            let mut events = std::mem::take(&mut self.tail);
            events.extend(s.events.remove(&t).unwrap_or_default());
            let day = self.zone.day(now as i64)?;
            for (ms, q) in events {
                let date = if now % 60000 == 0 {
                    self.zone.day(ms as i64)?
                } else {
                    day
                };
                for l in &mut self.lanes {
                    l.quote(ms, q, date, &self.terms, self.daily)?
                }
            }
            self.window.push_back(close);
            if self.window.len() > HISTORY + 1 {
                self.window.pop_front();
            }
            if self.window.len() <= HISTORY {
                continue;
            }
            let mut tags = [(0, 0); 12];
            for i in 0..2 {
                if self.mask & (1 << i) != 0 {
                    tags[i * 6..i * 6 + 6].copy_from_slice(&classifications(
                        &self.window,
                        0,
                        0,
                        i == 1,
                        self.terms.tick,
                    )?)
                }
            }
            let live = self.config["live"] == true;
            let visible=self.config["rules"].as_array().ok_or("Thiếu quy tắc")?.iter().filter(|r|!live||r["expires_ms"].as_u64().is_some_and(|end|now<end)).map(|r|{
            let id=r["id"].as_u64().unwrap_or(12) as usize;
            json!({"basis":r["basis"],"horizon_s":r["horizon_s"],"participate":tags.get(id).is_some_and(|x|x.0>0)})
        }).collect::<Vec<_>>();
            let signals = self.signals.update(&self.config, &visible, now);
            let q = close.quote.ok_or("Thiếu Bid/Ask")?;
            for l in &mut self.lanes {
                if l.blocked {
                    continue;
                }
                l.quote(now, q, day, &self.terms, self.daily)?;
                let name = if l.small || l.scenario == 1 {
                    "main"
                } else {
                    &l.role
                };
                let expired = live
                    && self.config["rules"].as_array().unwrap().iter().any(|r| {
                        let relevant = match name {
                            "mid" | "trade" => {
                                r["basis"] == name
                                    && (self.config["frames"][name]["leader"].is_null()
                                        || r["horizon_s"] == self.config["frames"][name]["leader"])
                            }
                            "personal" => r["horizon_s"] == self.config["personal_s"],
                            _ => {
                                self.config["frames"][r["basis"].as_str().unwrap_or("")]["frames"]
                                    .as_array()
                                    .is_some_and(|hs| hs.contains(&r["horizon_s"]))
                                    || r["horizon_s"] == self.config["personal_s"]
                            }
                        };
                        relevant && r["expires_ms"].as_u64().is_none_or(|end| now >= end)
                    });
                if expired || self.config["exit_only"] == true {
                    if l.pending.take().is_some() {
                        l.count("cancelled_expiry")
                    }
                    if l.open.is_some() {
                        l.count("exit_only")
                    } else {
                        l.count("rule_expired")
                    }
                    continue;
                }
                if let Some((ready, end)) = l.pending {
                    if now >= ready {
                        l.pending = None;
                        if now == ready && now < end {
                            l.enter(now, end, q, &self.terms, self.step)?;
                            l.quote(now, q, day, &self.terms, self.daily)?;
                        } else {
                            l.count("expired")
                        }
                    }
                }
                let name = if l.small || l.scenario == 1 {
                    "main"
                } else {
                    &l.role
                };
                let row = signals["rows"]
                    .as_array()
                    .and_then(|a| {
                        a.iter()
                            .find(|r| r["book"] == name && r["delay_s"] == l.delay)
                    })
                    .ok_or("Thiếu sổ")?;
                let status = row["status"].as_str().ok_or("Thiếu trạng thái")?;
                if l.open.is_some() || l.pending.is_some() {
                    l.count("occupied");
                    continue;
                }
                if status == "buy" {
                    l.pending = Some((now + l.delay * 1000, now + num(&row["horizon_s"])? * 1000))
                } else {
                    l.count(status)
                }
            }
        }
        if let Some(extra) = s.events.remove(&(s.end / 1000)) {
            self.tail.extend(extra)
        }
        Ok(())
    }
    pub fn view(&self) -> V {
        json!({"books":self.lanes.iter().map(|l|l.view(self.warning)).collect::<Vec<_>>(),"gaps":self.gaps,"live":false,"research_only":true})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn downsizing_is_isolated_and_a_gap_cannot_unlock_a_position() {
        let profile = json!({"symbol":"BTCUSDT","source":"simulated_notification","decisions":1,"shown":1,"opened":1,"unanswered":0,"suggested":[1]});
        let rule=eligibility::lock(&json!({"main_bp":5000,"standard_bp":5000,"response":{"action":"lock_observed","minimum":1,"profile":profile}}),&profile).unwrap();
        let config = json!({"mask":2,"execution":rule,"registration":{"tick_e8":1000000,
        "sizing":{"quantity_e8":"50000000","stop_ppm":10000},"costs":{"fees":[0,0],"slippage":{"normal":[0,0],"adverse":[100,100]}}}});
        let lim = json!({"mode":"amount","value":10000});
        let group = json!({"zone":"UTC","step":"0.1","capital":300000,"currency":"USDT","fee":0,"position":lim,"portfolio":lim,"daily":lim});
        let mut replay = Replay::new(&config, &group).unwrap();
        for l in &mut replay.lanes {
            let q = [9_999_000_000, 100_000_000, 10_000_000_000, 100_000_000];
            l.quote(1000, q, 1, &replay.terms, None).unwrap();
            l.enter(1000, 5000, q, &replay.terms, replay.step).unwrap();
            if l.small {
                assert_eq!(l.open.as_ref().unwrap().qty, 30_000_000);
                l.gap();
                l.quote(6000, q, 1, &replay.terms, None).unwrap();
                assert!(l.blocked && l.open.is_some() && l.fills.is_empty());
            } else {
                assert!(l.open.is_none());
                assert_eq!(l.counts["risk"], 1)
            }
        }
    }
}
