//! Read-only M5 study. All input times are knowledge times, never exchange times.
//! The schedule is part of the offline test, not a production strategy.
pub mod series;
use super::*;
use crate::evaluation::HORIZONS_S;
use std::collections::VecDeque;

// seconds after lock, suggested horizon (0 = silence), mid/trade signs, candidate sign
const SCHEDULE: [(u64, u64, i8, i8, i8); 10] = [
    (0, 15, 1, 1, -1),
    (3, 5, 1, 1, 1),
    (6, 5, -1, -1, -1),
    (9, 5, 1, 1, 1),
    (15, 10, 1, -1, 1),
    (27, 10, -1, 1, -1),
    (39, 0, 1, 1, 1),
    (45, 15, 1, 1, 1),
    (48, 5, 1, 1, 1),
    (51, 5, -1, -1, -1),
];
const ROLES: [&str; 8] = [
    "personal",
    "main",
    "candidate",
    "stress",
    "mid",
    "trade",
    "early",
    "silent",
];

#[derive(Clone, Copy)]
struct Point {
    at: u64,
    bid: u64,
    ask: u64,
    trade: Option<u64>,
    day: u32,
}
impl Point {
    fn mid(self) -> u64 {
        self.bid + self.ask
    }
}
#[derive(Clone, Copy)]
struct Vote {
    mid: i8,
    trade: Option<i8>,
}
impl Vote {
    fn side(self, role: &str) -> Option<i8> {
        match role {
            "mid" => Some(self.mid),
            "trade" => self.trade,
            _ if self.trade.is_some_and(|v| v != self.mid) => None,
            _ => Some(self.mid),
        }
    }
    fn data(self) -> V {
        json!({"mid":self.mid,"trade":self.trade})
    }
}
struct Signal {
    p: Point,
    h: u64,
    base: Vote,
    candidate: Vote,
}
impl Signal {
    // Explicit test rule. Uses only the candidate vote known on issue.
    fn candidate_h(&self) -> u64 {
        if self.h == 0 {
            0
        } else if self.candidate.mid > 0 {
            10
        } else {
            3
        }
    }
}
fn sign(x: u64, y: u64) -> i8 {
    (x as i64 - y as i64).signum() as i8
}
fn trend(now: Point, old: Point) -> Vote {
    Vote {
        mid: sign(now.mid(), old.mid()),
        trade: now.trade.zip(old.trade).map(|(a, b)| sign(a, b)),
    }
}
fn at_or_before(ticks: &[Point], at: u64) -> Option<Point> {
    ticks
        .partition_point(|x| x.at <= at)
        .checked_sub(1)
        .map(|i| ticks[i])
}
fn schedule(ticks: &[Point], start: u64, fixture: bool) -> Res<Vec<Signal>> {
    let mut rows = Vec::new();
    for (offset, h, mid, trade, candidate) in SCHEDULE {
        let issue = start + offset * 1000;
        let Some(&p) = ticks.get(ticks.partition_point(|x| x.at < issue)) else {
            break;
        };
        let (base, challenger) = if fixture {
            (
                Vote {
                    mid,
                    trade: p.trade.map(|_| trade),
                },
                Vote {
                    mid: candidate,
                    trade: p.trade.map(|_| candidate),
                },
            )
        } else {
            let past = |ms| {
                p.at.checked_sub(ms)
                    .and_then(|a| at_or_before(ticks, a))
                    .ok_or("Cần ít nhất 3 giây báo giá trước lượt thử".to_string())
            };
            (trend(p, past(1000)?), trend(p, past(3000)?))
        };
        rows.push(Signal {
            p,
            h,
            base,
            candidate: challenger,
        })
    }
    Ok(rows)
}
pub fn lock(t: &Tape, start: u64, p: &V) -> Res<V> {
    if t.symbol == "BTCUSDT" && !market_mask(&t.id).is_some_and(|m| m & 3 == 3) {
        return Err("Mẫu BTC cần cả Khớp lệnh và Bid/Ask. TRACE không tự bật thêm kênh.".into());
    }
    if start > t.duration || t.duration - start < 60000 {
        return Err("Cần ít nhất 60 giây còn lại trong mẫu".into());
    }
    let mode = p["mode"]
        .as_str()
        .filter(|s| matches!(*s, "fixture" | "trend"))
        .ok_or("Chọn nguồn tín hiệu thử")?;
    if prices(t, start).is_none()
        || (mode == "trend" && (start < 3000 || prices(t, start - 3000).is_none()))
    {
        return Err("Thiếu lịch sử giá trước mốc bắt đầu".into());
    }
    let steps = number(&p["steps"])?;
    let distance = number(&p["distance"])?;
    let extra = number(&p["extra"])?;
    if steps > 1_000_000 || distance >= 1_000_000_000 || extra > 1_000_000_000 {
        return Err("Thông số nghiên cứu ngoài giới hạn mẫu".into());
    }
    Ok(json!({"mode":mode,"steps":steps,"distance":distance,"extra":extra}))
}

struct Pending {
    issue: u64,
    ready: u64,
    end: u64,
    side: i8,
    held: Option<u64>,
}
struct Account {
    role: &'static str,
    w: Wallet,
    fee: u64,
    open: Option<(u64, u64)>,
    queue: VecDeque<Pending>,
    events: Vec<V>,
}
struct Window<'a> {
    ticks: &'a [Point],
    signals: &'a [Signal],
    start: u64,
    end: u64,
    personal: Option<u64>,
    delay: u64,
    daily: Option<u64>,
    plan: &'a V,
}

impl Account {
    fn new(
        role: &'static str,
        capital: u64,
        day: u32,
        limits: crate::paper::Limits,
        cost: u64,
        cfg: &V,
        start: u64,
    ) -> Res<Self> {
        let w = Wallet {
            book: Book::new(capital, day, limits)
                .map_err(|_| "Sai vốn")?
                .with_drawdown(cfg["drawdown_bps"].as_u64()),
            guard: Protection::new(capital, cfg["loss_streak"].as_u64(), start),
            seq: 0,
            order: 0,
            paid: 0,
            ceiling: 0,
            day,
            stop: 0,
            target: 0,
        };
        Ok(Self {
            role,
            w,
            fee: cost,
            open: None,
            queue: VecDeque::new(),
            events: vec![],
        })
    }
    fn play(&mut self, window: &Window<'_>) -> Res<()> {
        let Window {
            ticks,
            signals,
            start,
            end,
            personal,
            delay,
            daily,
            plan,
        } = *window;
        let cost = self.fee;
        let mut cursor = 0;
        for &p in ticks.iter().filter(|x| x.at >= start) {
            if self.w.tick(p.at, p.bid, p.day, daily, cost)?.is_some() {
                self.close(p, "stop", None)?
            } else if self.open.is_some_and(|(_, end)| end <= p.at) {
                self.close(p, "time", None)?
            }
            while self.queue.front().is_some_and(|q| q.ready <= p.at) {
                let q = self.queue.pop_front().unwrap();
                self.react(
                    p,
                    q,
                    plan["steps"].as_u64().unwrap(),
                    plan["distance"].as_u64().unwrap(),
                )?;
            }
            while signals.get(cursor).is_some_and(|s| s.p.at <= p.at) {
                self.issue(&signals[cursor], personal, delay, end);
                cursor += 1;
            }
        }
        Ok(())
    }

    fn issue(&mut self, s: &Signal, personal: Option<u64>, delay: u64, duration: u64) {
        let at = s.p.at;
        let vote = if matches!(self.role, "candidate" | "adaptive") {
            s.candidate
        } else {
            s.base
        };
        let skip = |account: &mut Self, why: &str| {
            account.events.push(json!({"at":at,"kind":why,"issue":at}))
        };
        if s.h == 0 && self.role == "silent" {
            return skip(self, "silent");
        }
        let Some(h) = (if self.role == "adaptive" && s.h != 0 {
            Some(s.candidate_h())
        } else if self.role == "personal" || s.h == 0 {
            personal
        } else {
            Some(s.h)
        }) else {
            return skip(self, "unset");
        };
        let Some(side) = vote.side(self.role) else {
            return skip(self, "conflict");
        };
        if side == 0 {
            return skip(self, "flat");
        }
        let end = at + 1000 * h;
        if end > duration {
            return skip(self, "outside");
        }
        self.queue.push_back(Pending {
            issue: at,
            ready: at + delay * 1000,
            end,
            side,
            held: self.open.map(|x| x.0),
        });
    }
    fn close(&mut self, p: Point, reason: &str, signal: Option<u64>) -> Res<()> {
        let (issue, end) = self.open.take().ok_or("Thiếu vị thế nghiên cứu")?;
        if reason != "stop" {
            let gross = self.w.value(p.bid);
            let steps = self
                .w
                .book
                .position(self.w.order)
                .ok_or("Vị thế không khớp")?
                .filled;
            self.w
                .step(Action::Close {
                    order: self.w.order,
                    steps,
                    gross,
                    fee: self.fee * u64::from(steps),
                })
                .map_err(|_| "Lỗi thoát mô phỏng")?;
            self.w.paid = 0;
            self.w.guard.closed(&self.w.book, p.at, reason);
            self.w.guard.observe(&self.w.book, p.at, p.day);
        }
        self.events.push(json!({"at":p.at,"kind":reason,"issue":issue,"end":end,"signal":signal,"bid":p.bid,"balance":self.w.book.balance()}));
        Ok(())
    }
    fn react(&mut self, p: Point, r: Pending, steps: u64, distance: u64) -> Res<()> {
        let mut event = json!({"at":p.at,"issue":r.issue,"end":r.end,"side":r.side});
        let kind = if p.at >= r.end {
            "expired"
        } else if r.held.is_some() && r.held != self.open.map(|x| x.0) {
            "stale"
        } else if let Some((origin, until)) = self.open {
            event["held"] = json!(origin);
            event["held_end"] = json!(until);
            if r.side > 0 {
                "same"
            } else if self.role == "early" {
                return self.close(p, "early", Some(r.issue));
            } else {
                "opposite"
            }
        } else if r.side < 0 {
            "no_short"
        } else if self.w.book.reduce_only() {
            "locked"
        } else if distance >= p.ask || p.ask - distance >= p.bid {
            "bad_stop"
        } else {
            let risk = distance + 2 * self.fee;
            let max = u64::from(self.w.book.capacity_steps(risk, p.ask + self.fee));
            let steps = if steps > max && max > 0 && self.role == "reduced" {
                event["requested"] = json!(steps);
                event["max"] = json!(max);
                max
            } else {
                steps
            };
            if steps > max {
                event["max"] = json!(max);
                "capacity"
            } else {
                let stop = p.ask - distance;
                self.w
                    .step(Action::Reserve {
                        symbol: 1,
                        steps: steps as u32,
                        risk_per_step: risk,
                        collateral_per_step: p.ask + self.fee,
                    })
                    .map_err(|_| "Không giữ được vốn nghiên cứu")?;
                self.w.order = self.w.seq;
                self.w.ceiling = p.ask;
                self.w.stop = stop;
                self.w
                    .step(Action::Fill {
                        order: self.w.order,
                        steps: steps as u32,
                        fee: self.fee * steps,
                    })
                    .map_err(|_| "Không khớp được bước nghiên cứu")?;
                self.w.paid = p.ask * steps;
                self.w.mark(p.bid)?;
                self.w.guard.observe(&self.w.book, p.at, p.day);
                self.open = Some((r.issue, r.end));
                event["steps"] = json!(steps);
                event["ask"] = json!(p.ask);
                event["stop"] = json!(stop);
                "buy"
            }
        };
        event["kind"] = json!(kind);
        self.events.push(event);
        Ok(())
    }
    fn finish(self, at: u64, bid: u64, capital: u64) -> V {
        let mut g = self.w.guard.summary(&self.w.book, at);
        g.as_object_mut().unwrap().remove("curve");
        let outstanding = self
            .queue
            .iter()
            .map(|q| json!({"issue":q.issue,"ready":q.ready,"end":q.end}))
            .collect::<Vec<_>>();
        json!({"role":self.role,"fee":self.fee,"wallet":self.w.summary(bid),"net":self.w.book.equity()-i128::from(capital),
        "guard":g,"open":self.open,"waiting":outstanding,"events":self.events})
    }
}

fn points(t: &Tape, at: u64, zone: &crate::calendar::Zone, origin: i64) -> Res<Vec<Point>> {
    let mut ticks = vec![];
    for e in &t.events {
        let time = e["known"].as_u64().ok_or("Thiếu thời điểm giá")?;
        if time > at {
            break;
        }
        let (bid, ask) = quote(t, e).ok_or("Thiếu Bid/Ask")?;
        let trade = if t.symbol == "BTCUSDT" {
            Some(e["a"].as_u64().filter(|n| *n > 0).ok_or("Thiếu giá khớp")?)
        } else {
            None
        };
        ticks.push(Point {
            at: time,
            bid,
            ask,
            trade,
            day: zone.day(origin + time as i64)?,
        });
    }
    Ok(ticks)
}

pub fn run(t: &Tape, cfg: &V, plan: &V, start: u64, at: u64, personal: Option<u64>) -> Res<V> {
    if start > at || at > t.duration || personal.is_some_and(|h| !HORIZONS_S.contains(&h)) {
        return Err("Sai mốc hoặc khung cá nhân".into());
    }
    let plan = lock(t, start, plan)?;
    let (capital, limits, fee) = terms(t, cfg)?;
    let zone = crate::calendar::Zone::new(cfg["zone"].as_str().unwrap_or("UTC"))?;
    let origin = crate::calendar::origin(&t.start)?;
    let day = zone.day(origin + start as i64)?;
    let daily = if cfg["daily"]["mode"] == "pct" {
        cfg["daily"]["value"].as_u64()
    } else {
        None
    };
    let ticks = points(t, at, &zone, origin)?;
    let signals = schedule(&ticks, start, plan["mode"] == "fixture")?;
    let mut cases = vec![];
    let last = ticks.last().ok_or("Thiếu giá")?;
    for delay in [1, 3, 5, 10] {
        let mut books = vec![];
        for role in ROLES {
            if last.trade.is_none() && matches!(role, "mid" | "trade") {
                continue;
            }
            let cost = fee
                + if role == "stress" {
                    plan["extra"].as_u64().unwrap()
                } else {
                    0
                };
            let mut a = Account::new(role, capital, day, limits, cost, cfg, start)?;
            let window = Window {
                ticks: &ticks,
                signals: &signals,
                start,
                end: t.duration,
                personal,
                delay,
                daily,
                plan: &plan,
            };
            a.play(&window)?;
            books.push(a.finish(at, last.bid, capital));
        }
        cases.push(json!({"delay":delay,"accounts":books}))
    }
    let rows=signals.iter().map(|s|{
    let scores=HORIZONS_S.map(|h|{
        let end=s.p.at+h*1000;
        if end>t.duration {return json!({"h":h,"status":"outside"})}
        if end>at{return json!({"h":h,"status":"pending"})}
        let Some(q)=at_or_before(&ticks,end).filter(|p|p.at==end) else{return json!({"h":h,"status":"missing"})};
        let mid=sign(q.mid(),s.p.mid());
        let trade=q.trade.zip(s.p.trade).map(|(a,b)|sign(a,b));
        let score=|v:Vote|json!({"mid":v.mid==mid,"trade":v.trade.zip(trade).map(|(x,y)|x==y)});
        json!({"h":h,"status":"scored","mid":mid,"trade":trade,"base":score(s.base),"candidate":score(s.candidate)})
    });
    json!({"at":s.p.at,"h":s.h,"base":s.base.data(),"candidate":s.candidate.data(),"scores":scores})
 }).collect::<Vec<_>>();
    Ok(
        json!({"version":"M5-research-1","tape":t.id,"asset":t.symbol,"currency":cfg["currency"],"personal":personal,
    "start":start,"as_of":at,"end":t.duration,"plan":plan,"signals":rows,"cases":cases,"synthetic":true}),
    )
}
