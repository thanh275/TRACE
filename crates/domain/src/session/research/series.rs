//! Comparative replay. Every result is derived from the original frozen plan.
//! Each delay and role owns its cash path. No path can fund another one.
use super::*;
use std::collections::BTreeMap;

const SPAN: u64 = 30_000;
type Paths = BTreeMap<&'static str, Book>;

fn closed(a: &Account, initial: u64) -> Vec<V> {
    let mut positions = vec![];
    let mut balance = i128::from(initial);
    let mut entry = None;
    for e in &a.events {
        match e["kind"].as_str() {
            Some("buy") => entry = Some(e),
            Some("early" | "time" | "stop") => {
                if let Some(b) = entry.take() {
                    let after = i128::from(e["balance"].as_i64().unwrap());
                    positions.push(
                        json!({"issue":b["issue"],"at":b["at"],"ask":b["ask"],"steps":b["steps"],
                        "out":e["at"],"bid":e["bid"],"kind":e["kind"],"net":after-balance}),
                    );
                    balance = after;
                }
            }
            _ => {}
        }
    }
    positions
}

fn pair(main: &[V], early: &[V]) -> V {
    let mut matches = vec![];
    let mut delta = 0_i64;
    for b in main {
        if let Some(e) = early.iter().find(|e| {
            ["issue", "at", "ask", "steps"]
                .iter()
                .all(|k| b[*k] == e[*k])
        }) {
            let diff = e["net"].as_i64().unwrap() - b["net"].as_i64().unwrap();
            delta += diff;
            matches.push(json!({"main":b,"early":e,"delta":diff}));
        }
    }
    json!({"main_only":main.len()-matches.len(),"early_only":early.len()-matches.len(),
           "delta":if matches.is_empty(){None}else{Some(delta)},"positions":matches})
}

struct Experiment<'a> {
    tape: &'a Tape,
    cfg: &'a V,
    day: u32,
    window: Window<'a>,
}
impl Experiment<'_> {
    fn compare(&self, mut chain: Option<&mut Paths>) -> Res<V> {
        let mut rows = json!({});
        let mut main = vec![];
        let mut early = vec![];
        let w = &self.window;
        let last = w.ticks.last().ok_or("Thiếu giá trong phiên")?;
        for role in ROLES.into_iter().chain(["adaptive", "reduced"]) {
            if last.trade.is_none() && matches!(role, "mid" | "trade") {
                continue;
            }
            let prior = chain.as_ref().and_then(|books| books.get(role));
            let mut cfg = self.cfg.clone();
            if let Some(prev) = prior {
                cfg["capital"] = json!(prev.balance());
            }
            let (capital, limits, fee) = match terms(self.tape, &cfg) {
                Ok(values) => values,
                Err(_) if prior.is_some() => {
                    rows[role] = json!({"status":"no_capital"});
                    continue;
                }
                Err(e) => return Err(e),
            };
            let cost = fee
                + if role == "stress" {
                    w.plan["extra"].as_u64().unwrap()
                } else {
                    0
                };
            let mut a = Account::new(role, capital, self.day, limits, cost, &cfg, w.start)?;
            if let Some(prev) = prior {
                a.w.book.carry_day(prev);
            }
            a.play(w)?;
            let book = &a.w.book;
            let mut reductions = vec![];
            let mut rejected = 0;
            let mut buys = 0;
            let mut locked = 0;
            let mut expired = if w.end < self.tape.duration {
                a.queue.len()
            } else {
                0
            };
            for e in &a.events {
                match e["kind"].as_str() {
                    Some("buy") => {
                        buys += 1;
                        if e.get("requested").is_some() {
                            reductions.push(e)
                        }
                    }
                    Some("capacity") => rejected += 1,
                    Some("locked") => locked += 1,
                    Some("expired") => expired += 1,
                    _ => {}
                }
            }
            if role == "main" {
                main = closed(&a, capital)
            }
            if role == "early" {
                early = closed(&a, capital)
            }
            // A reaction after a closed window cannot enter an expired signal.
            // Positions still awaiting an exit, however, cannot be carried as cash.
            let active = a.open.is_some() || (w.end == self.tape.duration && !a.queue.is_empty());
            let status = if role == "personal" && w.personal.is_none() {
                "unset"
            } else if active {
                "pending"
            } else if !a.events.is_empty() && a.events.iter().all(|e| e["kind"] == "outside") {
                "outside"
            } else {
                "ok"
            };
            rows[role] = json!({"start":capital,"end":book.equity(),"net":book.equity()-i128::from(capital),
                "fees":book.fees(),"buys":buys,"rejected":rejected,"reduced":reductions,"locked":locked,"expired":expired,
                "day_lock":book.daily_locked(),"session_lock":book.session_locked(),"drawdown":book.max_drawdown(),"status":status});
            if let Some(paths) = chain.as_deref_mut() {
                if active {
                    return Err("Không nối vốn khi vị thế hoặc tín hiệu còn chờ".into());
                }
                paths.insert(role, a.w.book);
            }
        }
        let delta = rows["early"]["net"]
            .as_i64()
            .zip(rows["main"]["net"].as_i64())
            .map(|(a, b)| a - b);
        Ok(json!({"accounts":rows,"delta":delta,"paired":pair(&main,&early)}))
    }
}

fn signals_summary(rows: &[Signal]) -> Vec<V> {
    rows.iter().map(|s|json!({"at":s.p.at,"h":s.h,"own_h":s.candidate_h(),"base":s.base.data(),"candidate":s.candidate.data()})).collect()
}

pub fn run(t: &Tape, cfg: &V, plan: &V, start: u64, at: u64, personal: Option<u64>) -> Res<V> {
    if start > at || at > t.duration || personal.is_some_and(|h| !HORIZONS_S.contains(&h)) {
        return Err("Sai mốc hoặc khung cá nhân".into());
    }
    let plan = lock(t, start, plan)?;
    let (capital, _, _) = terms(t, cfg)?;
    let zone = crate::calendar::Zone::new(cfg["zone"].as_str().unwrap_or("UTC"))?;
    let origin = crate::calendar::origin(&t.start)?;
    let day_at = |ms| zone.day(origin + ms as i64);
    let daily = if cfg["daily"]["mode"] == "pct" {
        cfg["daily"]["value"].as_u64()
    } else {
        None
    };
    let ticks = points(t, at, &zone, origin)?;
    let fixture = plan["mode"] == "fixture";
    let signals = schedule(&ticks, start, fixture)?;
    let mut cases = vec![];
    for delay in [1, 3, 5, 10] {
        let mut paths = Paths::new();
        let mut sessions = vec![];
        let whole = Experiment {
            tape: t,
            cfg,
            day: day_at(start)?,
            window: Window {
                ticks: &ticks,
                signals: &signals,
                start,
                end: t.duration,
                personal,
                delay,
                daily,
                plan: &plan,
            },
        }
        .compare(None)?;
        for n in 0..(at - start) / SPAN {
            let from = start + n * SPAN;
            let until = from + SPAN;
            // History remains available for trend, but never for trading before the window.
            let prefix = &ticks[..ticks.partition_point(|p| p.at < until)];
            if prefix.last().is_none_or(|p| p.at < from) {
                return Err("Thiếu giá trong phiên, không nối vốn".into());
            }
            let scheduled = schedule(prefix, from, fixture)?;
            let exp = Experiment {
                tape: t,
                cfg,
                day: day_at(from)?,
                window: Window {
                    ticks: prefix,
                    signals: &scheduled,
                    start: from,
                    end: until - 1,
                    personal,
                    delay,
                    daily,
                    plan: &plan,
                },
            };
            let reset = exp.compare(None)?;
            let carry = exp.compare(Some(&mut paths))?;
            sessions.push(json!({"start":from,"until":until,"signals":signals_summary(&scheduled),"reset":reset,"carry":carry}));
        }
        cases.push(json!({"delay":delay,"whole":whole,"sessions":sessions}));
    }
    let family =
        crate::evaluation::stability::books(&mut cases, t.symbol == "BTCUSDT", at == t.duration);
    Ok(
        json!({"version":"M5-series-1","family":family,"synthetic":true,"asset":t.symbol,"tape":t.id,"currency":cfg["currency"],
        "start":start,"as_of":at,"end":t.duration,"span":SPAN,"capital":capital,"personal":personal,
        "signals":signals_summary(&signals),"plan":plan,"cases":cases}),
    )
}
