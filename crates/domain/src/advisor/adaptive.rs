// Causal indicator research. No I/O and no order transport. Replay selects
// methods, but can never create a pending order or a forward observation.
use super::{charges, json, Bar, Pair, Res, V};
use serde::{Deserialize, Serialize};
use std::collections::VecDeque;

const METHODS: [&str; 12] = [
    "sma8",
    "sma20",
    "roc5",
    "roc12",
    "rsi7",
    "rsi14",
    "bb20",
    "channel20",
    "flow20",
    "trend_momentum",
    "reversal",
    "trend_flow",
];
const DEPTH: usize = 128;
const MIN_SEEN: usize = 48;
const MIN_VOTES: u32 = 16;

#[derive(Default, Serialize, Deserialize)]
struct Score {
    // -1,0,+1 for incorrect, abstain and correct. Abstentions stay in denominator.
    window: VecDeque<i8>,
    hits: u32,
    misses: u32,
}
impl Score {
    fn record(&mut self, vote: i8, direction: i8) {
        if self.window.len() == DEPTH {
            match self.window.pop_front() {
                Some(1) => self.hits -= 1,
                Some(-1) => self.misses -= 1,
                _ => {}
            }
        }
        let result = vote * direction;
        self.hits += u32::from(result == 1);
        self.misses += u32::from(result == -1);
        self.window.push_back(result);
    }
    fn value(&self) -> i64 {
        if self.window.len() < MIN_SEEN || self.hits + self.misses < MIN_VOTES {
            return 0;
        }
        i64::from(self.hits) - i64::from(self.misses)
    }
}
#[derive(Default, Serialize, Deserialize)]
struct Metrics {
    observed: u64,
    abstained: u64,
    right: u64,
    flat: u64,
    baseline: u64,
    predicted: u64,
    breaks: u64,
}
impl Metrics {
    fn record(&mut self, direction: i8, prediction: i8, baseline: i8) {
        self.observed += 1;
        if direction == 0 {
            self.flat += 1;
            return;
        }
        if prediction == 0 {
            self.abstained += 1;
            return;
        }
        self.predicted += 1;
        self.right += u64::from(direction == prediction);
        self.baseline += u64::from(direction == baseline);
    }
}
#[derive(Default, Serialize, Deserialize)]
struct Forecast {
    votes: [i8; 12],
    method: Option<usize>,
    baseline: i8,
    live: bool,
}
impl Forecast {
    fn side(&self) -> i8 {
        self.method.map_or(0, |i| self.votes[i])
    }
}
#[derive(Default, Serialize, Deserialize)]
pub struct Adaptive {
    pub frame: u64,
    pub start: u64,
    pub cursor: u64,
    pub cutoff: u64,
    pub minute: u64,
    bars: u64,
    incomplete: u64,
    gaps: u64,
    changes: u64,
    history: Metrics,
    forward: Metrics,
    window: VecDeque<Bar>,
    scores: [Score; 12],
    forecast: Option<Forecast>,
    last_method: Option<usize>,
    plan: V,
    book: Pair,
    log: VecDeque<V>,
    #[serde(default)]
    pub pages: u64,
    #[serde(skip)]
    pub delta: Vec<V>,
}
fn sign(x: f64) -> i8 {
    i8::from(x > 0.) - i8::from(x < 0.)
}
fn votes(w: &VecDeque<Bar>) -> [i8; 12] {
    let b = w[19];
    let sma = |n: usize| w.iter().rev().take(n).map(|x| x.c).sum::<f64>() / n as f64;
    let mean = sma(20);
    let sd = (w.iter().map(|x| (x.c - mean).powi(2)).sum::<f64>() / 20.).sqrt();
    let reversal = |n: usize| {
        let (mut plus, mut minus) = (0., 0.);
        for i in 20 - n..20 {
            let dif = w[i].c - w[i - 1].c;
            plus += dif.max(0.);
            minus += (-dif).max(0.);
        }
        if plus + minus <= 0. {
            return 0;
        }
        let r = plus / (plus + minus);
        i8::from(r < 0.3) - i8::from(r > 0.7)
    };
    let high = w.iter().take(19).map(|x| x.h).fold(0., f64::max);
    let low = w.iter().take(19).map(|x| x.l).fold(f64::INFINITY, f64::min);
    let flow = sign(w.iter().map(|x| 2. * x.buy - x.vol).sum());
    let fast = sign(b.c - sma(8));
    let trend = sign(b.c - mean);
    let mom = sign(b.c - w[14].c);
    let rsi = reversal(14);
    let bb = if (b.c - mean).abs() > 2. * sd {
        -trend
    } else {
        0
    };
    let agree = |a, b| if a == b { a } else { 0 };
    [
        fast,
        trend,
        mom,
        sign(b.c - w[7].c),
        reversal(7),
        rsi,
        bb,
        i8::from(b.c > high) - i8::from(b.c < low),
        flow,
        agree(trend, mom),
        agree(bb, rsi),
        agree(fast, flow),
    ]
}
impl Adaptive {
    pub fn new(frame: u64, start: u64) -> Self {
        Self {
            frame,
            start,
            cursor: start,
            ..Self::default()
        }
    }
    pub fn ready(&self) -> bool {
        self.cutoff != 0
    }
    // Evaluate completed frames in chronological order. Tick exits before
    // forming a new proposal, so a bar can never fill its own closing plan.
    pub fn rehearse(t: &V, rows: &[V], start: u64, cut: u64, end: u64, frame: u64) -> Res<V> {
        if frame < 60
            || !frame.is_multiple_of(60)
            || start >= cut
            || cut >= end
            || ![start, cut, end].iter().all(|n| n.is_multiple_of(frame))
        {
            return Err("Sai khoảng diễn tập".into());
        }
        let mut m = Self::new(frame, start);
        let fee = (t["feeBp"].as_f64().unwrap_or_default()
            + t["slipBp"].as_f64().unwrap_or_default()
            + t["spreadCost"].as_f64().unwrap_or_default())
            / 10000.;
        let mut counts = std::collections::BTreeMap::<String, u64>::new();
        let mut methods = std::collections::BTreeMap::<String, [u64; 3]>::new();
        let (mut pos, mut warm, mut changes, mut minutes, mut full) = (0, 0, 0, 0, 0);
        for at in (start..end).step_by(frame as usize) {
            if at == cut {
                warm = m.bars;
                changes = m.changes;
                m.freeze(cut);
            }
            let mut bar: Option<Bar> = None;
            let mut expected = at;
            let mut whole = true;
            while let Some(raw) = rows.get(pos) {
                let time = raw[0].as_u64().ok_or("Thiếu mốc M1")?;
                if time >= at + frame {
                    break;
                }
                if time < expected || !time.is_multiple_of(60) {
                    return Err("Nến M1 sai thứ tự".into());
                }
                whole &= time == expected;
                expected = time + 60;
                if at >= cut {
                    minutes += 1;
                    m.tick(raw, t, fee)?;
                }
                let b = Bar::parse(raw)?;
                if let Some(v) = bar.as_mut() {
                    v.h = v.h.max(b.h);
                    v.l = v.l.min(b.l);
                    v.c = b.c;
                    v.vol += b.vol;
                    v.buy += b.buy;
                } else {
                    bar = Some(b)
                }
                pos += 1;
            }
            m.cursor = at + frame;
            if let Some(b) = bar.filter(|_| whole && expected == at + frame) {
                if at >= cut {
                    full += 1;
                }
                m.close(b, t, at >= cut);
            } else {
                m.break_series();
                m.incomplete += 1;
            }
            for event in m.delta.drain(..) {
                if event["kind"] == "proposal" {
                    let reason = event["decision"]["status"].as_str().unwrap_or("watch");
                    *counts.entry(reason.into()).or_default() += 1;
                }
                if event["kind"] == "score" {
                    if let Some(method) = event["method"].as_str() {
                        let col = methods.entry(method.into()).or_default();
                        col[0] += 1;
                        if event["side"] != 0 && event["actual"] != 0 {
                            col[1] += 1;
                            col[2] += u64::from(event["side"] == event["actual"]);
                        }
                    }
                }
            }
        }
        if minutes == 0 {
            return Err("Không có M1 trong khoảng thử".into());
        }
        Ok(
            json!({"frame":frame,"start":cut,"end":end,"warm":warm,"minutes":minutes,
            "full":full,"expected":(end-cut)/frame,"changes":m.changes-changes,
            "metrics":m.forward,"methods":methods,"reasons":counts,"book":m.book,
            "log":m.log,"pendingDirection":m.forecast.is_some_and(|p|p.live)}),
        )
    }
    pub fn freeze(&mut self, minute: u64) {
        self.cutoff = self.cursor;
        self.minute = minute;
    }
    fn record(&mut self, item: V) {
        if self.log.len() >= 64 {
            self.log.pop_front();
        }
        self.delta.push(item.clone());
        self.log.push_back(item)
    }
    fn break_series(&mut self) {
        if !self.window.is_empty() {
            self.gaps += 1;
        }
        if let Some(p) = self.forecast.take() {
            if p.live {
                self.forward.breaks += 1;
                self.record(
                    json!({"kind":"break","at":self.plan["time"],"method":self.plan["method"]}),
                );
            } else if !self.ready() {
                self.history.breaks += 1;
            }
        }
        self.window.clear();
        self.plan = V::Null;
        if self.book.pending.take().is_some() {
            self.book.skipped += 1;
        }
        self.book.blocked |= self.book.position.is_some();
    }
    pub fn tick(&mut self, row: &V, tab: &V, fee: f64) -> Res<()> {
        let b = Bar::parse(row)?;
        if b.t < self.minute {
            return Ok(());
        }
        if b.t != self.minute {
            self.break_series();
        }
        self.minute = b.t + 60;
        if tab["paper"] == true {
            let prev = self.book.settled;
            self.book.tick(b, tab, fee, row);
            if self.book.settled > prev {
                self.record(json!({"kind":"exit","result":self.book.last_trade}));
            }
        }
        Ok(())
    }
    pub fn ingest(&mut self, page: &V, end: u64, tab: &V, fresh: bool) -> Res<()> {
        let partial = page["partial"].as_array().ok_or("Thiếu độ phủ")?;
        let mut missing = partial.iter().peekable();
        for row in page["bars"].as_array().ok_or("Thiếu nến nghiên cứu")? {
            let b = Bar::parse(row)?;
            if b.t < self.cursor || b.t + self.frame > end {
                return Err("Sai thứ tự nến nghiên cứu".into());
            }
            if b.t != self.cursor {
                self.break_series();
            }
            self.cursor = b.t + self.frame;
            if missing.peek().is_some_and(|n| n.as_u64() == Some(b.t)) {
                missing.next();
                self.incomplete += 1;
                self.break_series();
                continue;
            }
            self.close(b, tab, fresh && self.ready() && self.cursor == end);
        }
        if self.cursor < end {
            self.break_series();
            self.cursor = end;
        }
        Ok(())
    }
    fn close(&mut self, b: Bar, tab: &V, live: bool) {
        self.bars += 1;
        if let (Some(p), Some(prev)) = (self.forecast.take(), self.window.back()) {
            let dir = sign(b.c - prev.c);
            let side = p.side();
            if p.live {
                self.forward.record(dir, side, p.baseline);
                self.record(json!({"kind":"score","at":b.t,"end":self.cursor,"method":p.method.map(|i|METHODS[i]),"side":side,"actual":dir}));
            } else if !self.ready() {
                self.history.record(dir, side, p.baseline);
            }
            if dir != 0 {
                for (s, vote) in self.scores.iter_mut().zip(p.votes) {
                    s.record(vote, dir)
                }
            }
        }
        if self.window.len() == 20 {
            self.window.pop_front();
        }
        self.window.push_back(b);
        if self.window.len() < 20 {
            return;
        }
        let mut p = Forecast {
            votes: votes(&self.window),
            baseline: sign(b.c - self.window[18].c),
            live,
            ..Default::default()
        };
        // Rank on already settled observations. Never substitute a runner-up
        // because a method chooses to abstain at this point.
        let mut best = 0;
        for (i, s) in self.scores.iter().enumerate() {
            let quality = s.value();
            if quality > best || (quality > 0 && quality == best && Some(i) == self.last_method) {
                best = quality;
                p.method = Some(i);
            }
        }
        if let Some(i) = p.method {
            if self.last_method.is_some() && self.last_method != Some(i) {
                self.changes += 1;
            }
            self.last_method = Some(i);
        }
        if live {
            let side = p.side();
            let plan = self.proposal(tab, b, &p);
            if tab["paper"] == true && !self.book.blocked {
                self.book.decide(&plan, side, b.c)
            }
            self.record(json!({"kind":"proposal","decision":plan}));
            self.plan = plan;
        } else {
            self.plan = V::Null;
        }
        self.forecast = Some(p);
    }
    fn proposal(&self, t: &V, b: Bar, p: &Forecast) -> V {
        let direction = p.side();
        let mut plan = json!({"time":self.cursor,"valid_until":self.cursor+self.frame,"price":b.c,
            "method":p.method.map(|i|METHODS[i]),"direction":direction,"side":0,"status":"watch"});
        let mut reason = "watch";
        if direction != 0 {
            reason = "cost";
            if direction < 0 && t["short"] != true {
                reason = "spot";
            } else if self.book.blocked {
                reason = "gap";
            } else if t["slipBp"].is_number()
                && (t["feeBp"].is_number() || t["flatFee"].is_number())
                && (t["venue"] != "Exness" || t["spreadCost"].is_number())
            {
                let side = direction as f64;
                let mut width = 0.;
                for i in 6..20 {
                    let bar = self.window[i];
                    let prev = self.window[i - 1].c;
                    width += bar.h.max(prev) - bar.l.min(prev);
                }
                let distance = width / 14.;
                let high = self.window.iter().map(|x| x.h).fold(0., f64::max);
                let low = self
                    .window
                    .iter()
                    .map(|x| x.l)
                    .fold(f64::INFINITY, f64::min);
                let requested = t["rr"].as_f64().unwrap_or(0.) / 100.;
                let rr = if t["rrMode"] == "fixed" {
                    requested
                } else if distance > 0. {
                    (high - low) / distance
                } else {
                    0.
                };
                let target = b.c + side * distance * rr;
                let stop = b.c - side * distance;
                let rate = (t["feeBp"].as_f64().unwrap_or(0.)
                    + t["slipBp"].as_f64().unwrap_or(0.)
                    + t["spreadCost"].as_f64().unwrap_or(0.))
                    / 10000.;
                let (buy, sell, flat) = charges(t, side, rate);
                let capital = (t["capital"].as_f64().unwrap_or(0.) / 100.
                    + self.book.fixed.min(self.book.managed).min(0.))
                .max(0.);
                let risk = capital * t["risk"].as_f64().unwrap_or(0.) / 10000.;
                let qty = (risk / (distance + b.c * buy + stop * sell + 2. * flat))
                    .min(capital / (b.c * (super::margin_fraction(t) + buy) + flat));
                reason = "risk";
                if rr > 0.
                    && rr >= requested
                    && distance > 0.
                    && target > 0.
                    && stop > 0.
                    && qty > 0.
                    && qty.is_finite()
                    && distance * rr > b.c * buy + target * sell + 2. * flat
                {
                    plan["side"] = json!(direction);
                    plan["qty"] = json!(qty);
                    plan["rr"] = json!(rr);
                    plan["stop"] = json!(stop);
                    plan["target"] = json!(target);
                    plan["distance"] = json!(distance);
                    reason = "experiment";
                }
            }
        }
        plan["status"] = json!(reason);
        plan
    }
    pub fn packet(&self) -> V {
        let method = self.forecast.as_ref().and_then(|p| p.method);
        json!({"method":method.map(|i|METHODS[i]),"votes":self.forecast.as_ref().map(|p|p.side()),
            "priorHitsMisses":method.map(|i|[self.scores[i].hits,self.scores[i].misses]),"bars":self.bars,"asOf":self.cursor})
    }
    pub fn view(&self) -> V {
        let scores:Vec<_>=self.scores.iter().enumerate().map(|(i,s)|json!({"method":METHODS[i],"hits":s.hits,"misses":s.misses,"window":s.window.len(),"vote":self.forecast.as_ref().map(|p|p.votes[i])})).collect();
        json!({"frame":self.frame,"from":self.start,"through":self.cursor,"cutoff":self.cutoff,"bars":self.bars,
            "incomplete":self.incomplete,"gaps":self.gaps,"changes":self.changes,"history":self.history,"forward":self.forward,
            "scores":scores,"selection":self.packet(),"plan":self.plan,"book":self.book,"log":self.log,"pages":self.pages})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn row(i: u64) -> V {
        let p = 100. + i as f64;
        json!([i * 60, p, p + 1.1, p - 0.1, p + 1., 20, 15])
    }
    fn settings() -> V {
        json!({"paper":true,"capital":1000000,"risk":100,"rrMode":"fixed","rr":200,
            "feeBp":0,"sellBp":0,"slipBp":0,"venue":"Binance","short":false})
    }
    fn seed() -> Adaptive {
        let mut m = Adaptive::new(60, 60);
        m.ingest(
            &json!({"bars":(1..101).map(row).collect::<Vec<_>>(),"partial":[]}),
            6060,
            &settings(),
            false,
        )
        .unwrap();
        m.freeze(6060);
        m
    }
    fn push(m: &mut Adaptive, i: u64, tab: &V, live: bool) {
        m.tick(&row(i), tab, 0.).unwrap();
        m.ingest(
            &json!({"bars":[row(i)],"partial":[]}),
            60 * (i + 1),
            tab,
            live,
        )
        .unwrap()
    }
    #[test]
    fn strict_forward_and_restore() {
        let mut a = seed();
        let t = settings();
        let past = json!(a.history);
        assert!(a.book.pending.is_none());
        push(&mut a, 101, &t, true);
        let plan = a.plan.clone();
        assert_eq!(plan["side"], 1);
        assert_eq!(a.forward.observed, 0);
        let mut a: Adaptive = serde_json::from_value(json!(a)).unwrap();
        push(&mut a, 102, &t, true);
        assert_eq!(a.forward.right, 1);
        let pos = a.book.position.as_ref().unwrap();
        assert_eq!(pos.plan, plan);
        assert_eq!(pos.issued, 6120);
        assert!((pos.entry - pos.initial) * pos.qty <= 100.);
        assert!(pos.managed.stop >= pos.initial);
        push(&mut a, 103, &t, true);
        push(&mut a, 104, &t, true);
        assert_eq!(a.book.settled, 1);
        assert_eq!(a.book.last_trade["trade"]["fixed"]["reason"], "TP");
        assert_eq!(past, json!(a.history));
        assert_eq!(a.log[0]["decision"], plan);
    }
    #[test]
    fn costs_gaps_and_missing_observations() {
        let mut a = seed();
        let mut t = settings();
        t["slipBp"] = V::Null;
        push(&mut a, 101, &t, true);
        assert_eq!(a.plan["status"], "cost");
        assert!(a.book.pending.is_none());
        push(&mut a, 103, &t, true);
        assert_eq!(a.forward.breaks, 1);
        assert_eq!(a.forward.observed, 0);
        assert!(a.plan.is_null());
        let mut a = seed();
        push(&mut a, 101, &settings(), true);
        push(&mut a, 102, &settings(), true);
        push(&mut a, 104, &settings(), true);
        assert!(a.book.blocked);
        assert_eq!(a.book.settled, 0);
        let mut a = seed();
        push(&mut a, 101, &settings(), false);
        assert!(a.plan.is_null() && a.log.is_empty());
        let bar = row(102);
        a.ingest(
            &json!({"bars":[bar],"partial":[6120]}),
            6180,
            &settings(),
            true,
        )
        .unwrap();
        assert_eq!(a.incomplete, 1);
        assert_eq!(a.packet()["method"], V::Null);
    }
}
