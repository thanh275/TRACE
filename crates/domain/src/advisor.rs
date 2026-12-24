pub mod adaptive;
mod financing;
// Experimental, causal paper analysis. No IO, executable formulas or order API.
use super::{json, Res, V};
use serde::{Deserialize, Serialize};
use std::collections::VecDeque;
pub type Recipe = [i8; 4];
pub fn recipe(v: &V) -> Res<Recipe> {
    let w: Recipe = serde_json::from_value(v.clone()).map_err(|_| "Cần bốn trọng số nguyên")?;
    if w == [0; 4] || w.iter().any(|x| !(-4..=4).contains(x)) {
        return Err("Công thức ngoài phạm vi thử".into());
    }
    Ok(w)
}
#[derive(Default, Clone, Copy, Serialize, Deserialize)]
struct Bar {
    t: u64,
    o: f64,
    h: f64,
    l: f64,
    c: f64,
    vol: f64,
    buy: f64,
}
impl Bar {
    fn parse(r: &V) -> Res<Self> {
        let val = |i: usize| {
            r[i].as_f64()
                .filter(|p| *p > 0.0 && *p < 1e20)
                .ok_or("Sai giá")
        };
        Ok(Self {
            t: r[0].as_u64().ok_or("Thiếu giờ")?,
            o: val(1)?,
            h: val(2)?,
            l: val(3)?,
            c: val(4)?,
            vol: r[5].as_f64().unwrap_or_default(),
            buy: r[6].as_f64().unwrap_or_default(),
        })
    }
}
#[derive(Default, Serialize, Deserialize)]
struct Candidate {
    weights: Recipe,
    prior: i8,
    evaluated: u64,
    credit: f64,
    activity: f64,
    hits: u64,
}
impl Candidate {
    fn direction(&self, x: [f64; 4]) -> i8 {
        let v: f64 = self.weights.iter().zip(x).map(|(&w, v)| w as f64 * v).sum();
        if v > 0.0 {
            1
        } else if v < 0.0 {
            -1
        } else {
            0
        }
    }
}
#[derive(Default, Serialize, Deserialize)]
#[serde(default)]
struct Exit {
    carry: f64,
    units: u64,
    maintenance: f64,
    warned: bool,
    stop: f64,
    price: Option<f64>,
    reason: String,
    when: u64,
}
impl Exit {
    fn tick(&mut self, b: Bar, side: f64, target: f64, early: bool) -> bool {
        if self.price.is_some() {
            return true;
        }
        let high = if side > 0.0 { b.h } else { b.l };
        let low = if side > 0.0 { b.l } else { b.h };
        let stopped = (low - self.stop) * side <= 0.0;
        let won = (high - target) * side >= 0.0;
        let (price, reason) = if (b.o - self.stop) * side <= 0.0 {
            (b.o, "SL")
        } else if (b.o - target) * side >= 0.0 {
            (target, "TP")
        } else if early {
            (b.o, "Đảo hướng")
        } else if stopped && won {
            return false;
        } else if stopped {
            (self.stop, "SL")
        } else if won {
            (target, "TP")
        } else {
            return true;
        };
        self.price = Some(price);
        self.reason = reason.into();
        self.when = b.t + 60;
        true
    }
}
#[derive(Default, Serialize, Deserialize)]
struct Position {
    #[serde(default)]
    margin: f64,
    #[serde(default)]
    collateral: f64,
    #[serde(default)]
    plan: V,
    issued: u64,
    entry: f64,
    qty: f64,
    initial: f64,
    target: f64,
    side: f64,
    fee: f64,
    #[serde(default)]
    exit_fee: Option<f64>,
    #[serde(default)]
    flat: f64,
    fixed: Exit,
    managed: Exit,
    early: bool,
}
#[derive(Default, Serialize, Deserialize)]
struct Pair {
    position: Option<Position>,
    pending: Option<V>,
    blocked: bool,
    #[serde(default)]
    hold_reason: String,
    settled: u64,
    // Counts start on upgrade. Never infer earlier win rates from net P/L.
    #[serde(default)]
    outcomes: [[u64; 3]; 2],
    fixed: f64,
    managed: f64,
    last_trade: V,
    #[serde(default)]
    peaks: [f64; 2],
    #[serde(default)]
    drawdowns: [f64; 2],
    skipped: u64,
}
// Reserve initial margin plus entry costs. Risk sizing and commission use
// full notional regardless of leverage. Legacy studies remain at 1x.
fn margin_fraction(t: &V) -> f64 {
    match t["product"].as_str() {
        Some("futures" | "metal" | "forex") => 1. / t["leverage"].as_u64().unwrap_or(1).max(1) as f64,
        _ => 1.,
    }
}

// Fee is the all-in buy rate. Legacy tabs have equal rates on both sides.
fn charges(tab: &V, side: f64, buy: f64) -> (f64, f64, f64) {
    let delta = tab["sellBp"].as_f64().map_or(0., |sell| {
        (sell - tab["feeBp"].as_f64().unwrap_or(0.)) / 10000.
    });
    let flat = tab["flatFee"].as_f64().unwrap_or(0.);
    let sell = (buy + delta).max(0.);
    if side > 0. {
        (buy, sell, flat)
    } else {
        (sell, buy, flat)
    }
}
impl Pair {
    fn tick(&mut self, b: Bar, tab: &V, fee: f64, row:&V) {
        if self.blocked {
            return;
        }
        if let Some(d) = self.pending.take() {
            let side = d["side"].as_f64().unwrap_or(0.);
            let distance = d["distance"].as_f64().unwrap_or_default();
            let target = b.o + side * distance * d["rr"].as_f64().unwrap_or_default();
            let stop = b.o - side * distance;
            let capital = (tab["capital"].as_f64().unwrap_or_default() / 100.0
                + self.fixed.min(self.managed).min(0.))
            .max(0.);
            let risk = capital * tab["risk"].as_f64().unwrap_or_default() / 10000.;
            let (fee, exit_fee, flat) = charges(tab, side, fee);
            let qty = (risk / (distance + b.o * fee + stop * exit_fee + 2. * flat))
                .min(capital / (b.o * (margin_fraction(tab) + fee) + flat));
            if d["time"] == b.t
                && target > 0.
                && stop > 0.
                && qty > 0.
                && qty.is_finite()
                && (side == 1. || side == -1. && tab["short"] == true)
            {
                self.position = Some(Position {
                    plan: d,
                    margin: b.o*qty*margin_fraction(tab),
                    collateral: if tab["product"]=="futures" {b.o*qty*margin_fraction(tab)} else {capital-qty*(b.o*fee+flat)},
                    issued: b.t,
                    entry: b.o,
                    qty,
                    initial: stop,
                    target,
                    side,
                    fee,
                    exit_fee: Some(exit_fee),
                    flat,
                    fixed: Exit {
                        stop,
                        ..Default::default()
                    },
                    managed: Exit {
                        stop,
                        ..Default::default()
                    },
                    early: false,
                })
            } else {
                self.skipped += 1
            }
        }
        let Some(p) = self.position.as_mut() else {
            return;
        };
        if let Err(reason)=financing::advance(p,tab,b,row){
            self.hold_reason=reason.into();
            self.blocked=true;
            return
        }
        if !p.fixed.tick(b, p.side, p.target, false)
            || !p.managed.tick(b, p.side, p.target, p.early)
        {
            self.blocked = true;
            return;
        }
        if let (Some(a), Some(m)) = (p.fixed.price, p.managed.price) {
            let net = |x: f64| {
                ((x - p.entry) * p.side
                    - p.entry * p.fee
                    - x * p.exit_fee.unwrap_or(p.fee)
                    - 2. * p.flat)
                    * p.qty
            };
            let fixed=net(a)+p.fixed.carry;
            let managed=net(m)+p.managed.carry;
            for (i, result) in [fixed, managed].into_iter().enumerate() {
                self.outcomes[i][if result > 0. {
                    0
                } else if result < 0. {
                    1
                } else {
                    2
                }] += 1;
            }
            self.fixed += fixed;
            self.managed += managed;
            for (i, pnl) in [self.fixed, self.managed].into_iter().enumerate() {
                self.peaks[i] = self.peaks[i].max(pnl);
                self.drawdowns[i] = self.drawdowns[i].max(self.peaks[i] - pnl);
            }
            self.settled += 1;
            self.last_trade = json!({"at":b.t+60,"trade":p,"fixed":fixed,"managed":managed});
            self.position = None
        }
    }
    fn decide(&mut self, d: &V, raw: i8, price: f64) {
        if self.blocked {
            return;
        }
        if let Some(p) = &mut self.position {
            if p.managed.price.is_none() {
                p.early = (raw as f64) * p.side < 0.;
                // A trailing stop takes effect only on a later bar.
                let next = price - p.side * (p.initial - p.entry).abs();
                if (next - p.managed.stop) * p.side > 0. {
                    p.managed.stop = next
                }
            }
        } else if d["side"] != 0 {
            self.pending = Some(d.clone())
        }
    }
}
#[derive(Default, Serialize, Deserialize)]
struct Trial {
    attempts: u64,
    total_ms: u64,
    nano_usd: u64,
    pending: Option<(u64, i8)>,
    tested: u64,
    correct: u64,
    skipped: u64,
}
#[derive(Default, Serialize, Deserialize)]
pub struct Memory {
    pub last: u64,
    count: u64,
    gaps: u64,
    frame: u64,
    partial: Option<Bar>,
    window: VecDeque<Bar>,
    candidates: Vec<Candidate>,
    pair: Pair,
    decision: V,
    features: [f64; 4],
    #[serde(default)]
    recent: VecDeque<[i8; 4]>,
    moves: u64,
    changes: u64,
    #[serde(default)]
    trials: std::collections::BTreeMap<String, Trial>,
    #[serde(default)]
    forecasts: VecDeque<V>,
    #[serde(default)]
    matched: std::collections::BTreeMap<String, [u64; 4]>,
}
impl Memory {
    pub fn new(frame: u64) -> Self {
        let mut state = Self {
            frame,
            decision: json!({"side":0,"status":"warmup"}),
            ..Default::default()
        };
        for w in [
            [1, 0, 0, 0],
            [0, -1, 0, 0],
            [0, 0, 1, 0],
            [0, 0, 0, 1],
            [1, 1, 0, 1],
            [1, 0, 1, 0],
            [-1, -1, 0, 0],
        ] {
            state.add(w)
        }
        state
    }
    pub fn add(&mut self, w: Recipe) {
        if self.candidates.len() < 32 && !self.candidates.iter().any(|c| c.weights == w) {
            self.candidates.push(Candidate {
                weights: w,
                ..Default::default()
            })
        }
    }
    // Extract only newly resolved predictions. On upgrade, preserve the old
    // rolling window once. Provider inputs stay out of the comparison log.
    pub fn resolved(&self, old: &V) -> Vec<V> {
        let pending = |f: &&V| f.get("outcome").is_none();
        let prior = old["memory"]["forecasts"].as_array();
        self.forecasts.iter().filter(|f| f.get("outcome").is_some()
            && (old.get("scoreHead").is_none() || prior.is_some_and(|list|
                list.iter().filter(pending).any(|p| p["at"] == f["at"] && p["engine"] == f["engine"]))))
            .map(|f| {
                let mut row = f.clone();
                if let Some(o) = row.as_object_mut() { o.remove("packet"); }
                row
            }).collect()
    }
    pub fn propose(&mut self, engine: &str, weights: Recipe, ms: u64, charge: u64, packet: &V, model: Option<&str>) -> Res<()> {
        if self.window.len() < 20 || self.frame < 60 {
            return Err("Cần chuỗi 20 nến hoàn chỉnh".into());
        }
        let side = Candidate {
            weights,
            ..Default::default()
        }
        .direction(self.features);
        let t = self.trials.entry(engine.to_owned()).or_default();
        t.attempts += 1;
        t.total_ms = t.total_ms.saturating_add(ms);
        t.nano_usd = t.nano_usd.saturating_add(charge);
        // Freeze the first forecast per mode. Repeated calls incur cost but cannot rewrite it.
        if t.pending.is_none() {
            t.pending = Some((self.last, side));
            if self.forecasts.len() >= 128 {
                self.forecasts.pop_front();
            }
            self.forecasts.push_back(json!({"at":self.last,"engine":engine,"side":side,"weights":weights,"ms":ms,"charge":charge,"model":model,"packet":packet}))
        }
        Ok(())
    }
    // Seal terms once, with the core clock, independently of the strategy book.
    // The response cannot fill at a minute open that has already passed.
    pub fn seal_forecast(&mut self, engine: &str, t: &V, received: u64) {
        let Some(f) = self.forecasts.back_mut().filter(|f| f["engine"] == engine
            && f["at"] == self.last && f.get("trial").is_none()) else { return };
        let Some(bar) = self.window.back() else { return };
        let close = bar.t + self.frame;
        let live = t["next"].is_u64();
        let entry = if live { received / 60 * 60 + 60 } else { self.last };
        let distance = self.window.iter().map(|b| b.h-b.l).sum::<f64>() / 20.;
        let high = self.window.iter().map(|b| b.h).fold(bar.h, f64::max);
        let low = self.window.iter().map(|b| b.l).fold(bar.l, f64::min);
        let requested = t["rr"].as_f64().unwrap_or(0.) / 100.;
        let rr = if t["rrMode"] == "fixed" { requested }
            else if distance > 0. { (high-low)/distance } else { 0. };
        let reason = if live && (t["online"]!=true || t["latestBar"]!=self.last
            || received < self.last || received >= close+self.frame) { "stale" }
            else if f["side"] == 0 { "neutral" }
            else if f["side"] == -1 && t["short"] != true { "spot" }
            else if t["paper"] != true { "off" }
            else if !(t["feeBp"].is_number() || t["flatFee"].is_number()) || !t["slipBp"].is_number()
                || (t["venue"]=="Exness" && !t["spreadCost"].is_number()) { "cost" }
            else if distance<=0. || !rr.is_finite() || rr<=0. || rr<requested { "risk" }
            else { "ready" };
        f["trial"]=json!({"origin":if live {"current"} else {"csv"},
            "received":received,"close":close,"time":entry,"reason":reason,
            "distance":distance,"rr":rr,"reference":bar.c});
    }
    // Only fully closed candles on this frame. A gap clears this window.
    pub fn chat_bars(&self) -> Vec<V> {
        self.window
            .iter()
            .skip(self.window.len().saturating_sub(3))
            .map(|b| json!([b.t, b.o, b.h, b.l, b.c]))
            .collect()
    }
    // Normalized statistics for the advisory packet. Use the existing contiguous
    // window so no partial candle, drawing or user-selected date can leak into it.
    fn technical(&self) -> V {
        if self.window.len() != 20 {
            return V::Null;
        }
        let close = self.window[19].c;
        let mean = self.window.iter().map(|b| b.c).sum::<f64>() / 20.;
        let sigma = (self.window.iter().map(|b| (b.c - mean).powi(2)).sum::<f64>() / 20.).sqrt();
        let (mut up, mut down, mut ranges) = (0., 0., 0.);
        for i in 6..20 {
            let bar = self.window[i];
            let prev = self.window[i - 1].c;
            up += (bar.c - prev).max(0.);
            down += (prev - bar.c).max(0.);
            ranges += bar.h.max(prev) - bar.l.min(prev);
        }
        let rsi = if up + down == 0. { 50. } else { 100. * up / (up + down) };
        let z = if sigma > mean * 1e-12 { (close - mean) / sigma } else { 0. };
        // Use integers across the WebView round trip. JSON.stringify(100.0)
        // yields 100, and packet equality is intentionally strict.
        json!({
            "cutlerRSI14x10": (rsi * 10.).round() as i64,
            "closeVsSMA20Bp": ((close / mean - 1.) * 10000.).round() as i64,
            "meanTrueRange14Bp": (ranges / 14. / close * 10000.).round() as i64,
            "closeZ20x100": (z * 100.).round() as i64
        })
    }
    pub fn packet(&self) -> V {
        // Count only completed comparisons. A missing or neutral feature casts no vote.
        let mut results = [[0u8; 2]; 4];
        for sample in &self.recent {
            for (i, &vote) in sample.iter().enumerate() {
                if vote != 0 {
                    results[i][usize::from(vote < 0)] += 1;
                }
            }
        }
        json!({"frame":self.frame,"ready":self.window.len()==20,"features":self.features.map(|x|(x*1000.).round() as i64),"bars":self.count,
    "technical":self.technical(),"selected":self.decision["weights"],"samples":self.decision["samples"],"recent_hits_misses":results})
    }
    pub fn view(&self) -> V {
        let mut v = serde_json::to_value(self).unwrap_or_default();
        v.as_object_mut().unwrap().remove("window");
        v.as_object_mut().unwrap().remove("recent");
        v.as_object_mut().unwrap().remove("partial");
        v
    }
    pub fn frame(&self) -> u64 {
        self.frame
    }
    pub fn summary(&self) -> V {
        json!({"frame":self.frame,"count":self.count,"last":self.last,"decision":self.decision,"gaps":self.gaps,
            "fixed":self.pair.fixed,"managed":self.pair.managed,"closed":self.pair.settled,"blocked":self.pair.blocked,"holdReason":self.pair.hold_reason,
            "drawdowns":self.pair.drawdowns,"outcomes":self.pair.outcomes,
            "skipped":self.pair.skipped,"position":self.pair.position,"pending":self.pair.pending})
    }
    fn close(&mut self, b: Bar, tab: &V, fee: f64, fresh: bool) {
        self.count += 1;
        // Compare only predictions made on exactly the same input timestamp.
        let mut due = Vec::new();
        for (engine, t) in &self.trials {
            if let Some((at, side)) = t.pending {
                if at <= b.t {
                    let hit = (b.c - b.o) * side as f64 > 0.;
                    if let Some(record) = self
                        .forecasts
                        .iter_mut()
                        .rev()
                        .find(|f| f["at"] == at && f["engine"] == *engine)
                    {
                        record["end"] = json!(b.t + self.frame);
                        record["outcome"] = json!(if side == 0 {
                            "skip"
                        } else if hit {
                            "hit"
                        } else {
                            "miss"
                        });
                    }
                    if side != 0 {
                        due.push((engine, at, hit));
                    }
                }
            }
        }
        for (i, &(a, at, hit)) in due.iter().enumerate() {
            for &(b, bt, other) in &due[i + 1..] {
                if at == bt {
                    let matched = self.matched.entry(format!("{a}/{b}")).or_default();
                    matched[0] += 1;
                    matched[1] += u64::from(hit);
                    matched[2] += u64::from(other);
                    matched[3] += u64::from(hit != other);
                }
            }
        }
        for t in self.trials.values_mut() {
            if let Some((at, side)) = t.pending {
                if at <= b.t {
                    t.pending = None;
                    if side == 0 {
                        t.skipped += 1
                    } else {
                        t.tested += 1;
                        t.correct += u64::from((b.c - b.o) * side as f64 > 0.);
                    }
                }
            }
        }
        if let Some(prev) = self.window.back() {
            let change = (b.c / prev.c - 1.).clamp(-1., 1.);
            if self.window.len() == 20 {
                if self.recent.len() >= 64 {
                    self.recent.pop_front();
                }
                self.recent.push_back(self.features.map(|x| {
                    let signal = x * change;
                    i8::from(signal > 0.) - i8::from(signal < 0.)
                }));
            }
            for c in &mut self.candidates {
                if c.prior == 0 {
                    continue;
                }
                let (entry, exit, flat) = charges(tab, c.prior as f64, fee);
                let gain = change * c.prior as f64 - entry - exit - 2. * flat / b.c;
                c.credit = c.credit * 0.97 + gain;
                c.activity = c.activity * 0.97 + gain.abs();
                c.evaluated += 1;
                c.hits += u64::from(gain > 0.);
            }
        }
        self.window.push_back(b);
        if self.window.len() < 20 {
            return;
        }
        if self.window.len() > 20 {
            self.window.pop_front();
        }
        let w = &self.window;
        let mut width = 0.;
        let mut net = 0.;
        let mut movement = 0.;
        let mut total = 0.;
        let mut buy = 0.;
        let mut high = b.h;
        let mut low = b.l;
        for (i, x) in w.iter().enumerate() {
            let delta = x.c - if i > 0 { w[i - 1].c } else { x.o };
            net += delta;
            movement += delta.abs();
            width += x.h - x.l;
            high = high.max(x.h);
            low = low.min(x.l);
            total += x.vol;
            buy += x.buy;
        }
        let ratio = |a: f64, d: f64| if d > 0. { a / d } else { 0. };
        self.features = [
            ratio(net, width),
            ratio(net, movement),
            ratio(2. * b.c - low - high, high - low),
            ratio(2. * buy - total, total),
        ];
        // Candidate proposals never inherit performance. Evaluate against subsequent closes.
        let mut best = 0.;
        let mut chosen = None;
        for c in &mut self.candidates {
            c.prior = c.direction(self.features);
            if c.evaluated < 24 || c.prior == 0 {
                continue;
            }
            let quality = ratio(c.credit, c.activity);
            if quality > best {
                best = quality;
                chosen = Some(c)
            }
        }
        let distance = width / 20.;
        let estimate = ratio(high - low, distance);
        let requested = tab["rr"].as_f64().unwrap_or_default() / 100.;
        let rr = if tab["rrMode"] == "fixed" {
            requested
        } else {
            estimate
        };
        let mut raw = 0;
        let mut d = json!({"time":b.t+self.frame,"side":0,"status":"watch","price":b.c});
        if let Some(c) = chosen {
            raw = c.prior;
            if self.decision["weights"] != json!(c.weights) {
                self.changes += 1
            }
            d["weights"] = json!(c.weights);
            d["samples"] = json!(c.evaluated);
            d["score"] = json!(best);
            if (raw > 0 || tab["short"] == true)
                && distance > 0.
                && rr >= requested
                && rr > 0.
                && b.c - distance > 0.
                && b.c + raw as f64 * distance * rr > 0.
            {
                d["side"] = json!(raw);
                d["origin"] = json!(if fresh {
                    "current"
                } else if tab["next"].is_u64() {
                    "history"
                } else {
                    "csv"
                });
                d["mode"] = json!(tab["advisor"].as_str().unwrap_or("off"));
                d["rr"] = json!(rr);
                d["distance"] = json!(distance);
                d["stop"] = json!(b.c - raw as f64 * distance);
                d["target"] = json!(b.c + raw as f64 * distance * rr);
                d["valid_until"] = json!(b.t + self.frame * 2);
                let capital = (tab["capital"].as_f64().unwrap_or(0.) / 100.
                    + self.pair.fixed.min(self.pair.managed).min(0.))
                .max(0.);
                let risk = capital * tab["risk"].as_f64().unwrap_or(0.) / 10000.;
                let (entry, exit, flat) = charges(tab, raw as f64, fee);
                d["qty"] = json!((risk
                    / (distance + b.c * entry + (b.c - raw as f64 * distance) * exit + 2. * flat))
                    .min(capital / (b.c * (margin_fraction(tab) + entry) + flat)));
                d["status"] = json!("experiment");
                self.moves += 1
            }
        }
        self.decision = d;
        if tab["paper"] == true {
            self.pair.decide(&self.decision, raw, b.c)
        }
    }
    pub fn push(&mut self, row: &V, tab: &V, fee: f64, fresh: bool) -> Res<()> {
        let b = Bar::parse(row)?;
        if b.t < self.last {
            return Ok(());
        }
        if self.last > 0 && b.t != self.last {
            self.gaps += 1;
            self.partial = None;
            self.window.clear();
            self.features = [0.; 4];
            self.recent.clear();
            for f in &mut self.forecasts {
                if f.get("outcome").is_none() {
                    f["outcome"] = json!("gap")
                }
            }
            for t in self.trials.values_mut() {
                if t.pending.take().is_some() {
                    t.skipped += 1
                }
            }
            if self.pair.pending.take().is_some() {
                self.pair.skipped += 1;
            }
            self.pair.blocked |= self.pair.position.is_some();
            for c in &mut self.candidates {
                c.prior = 0
            }
            self.decision = json!({"side":0,"status":"gap"})
        }
        self.last = b.t + 60;
        if self.frame < 60 {
            self.decision = json!({"side":0,"status":"resolution"});
            return Ok(());
        }
        self.pair.tick(b, tab, fee,row);
        let shift = if self.frame == 604800 { 345600 } else { 0 };
        if (b.t + self.frame - shift).is_multiple_of(self.frame) {
            self.partial = Some(b)
        } else if let Some(a) = &mut self.partial {
            a.h = a.h.max(b.h);
            a.l = a.l.min(b.l);
            a.c = b.c;
            a.buy += b.buy;
            a.vol += b.vol;
        }
        if self.partial.is_some_and(|a| a.t + self.frame == self.last) {
            let bar = self.partial.take().unwrap();
            self.close(bar, tab, fee, fresh)
        }
        Ok(())
    }
}

impl Memory {
    pub fn event(&self) -> Option<V> {
        if self.decision["time"] == self.last || self.pair.last_trade["at"] == self.last {
            Some(
                json!({"at":self.last,"decision":self.decision,"exit":if self.pair.last_trade["at"]==self.last{self.pair.last_trade.clone()}else{V::Null}}),
            )
        } else {
            None
        }
    }
}

#[cfg(test)]
mod forecast_tests {
    use super::*;

    #[test]
    fn receipt_is_frozen_and_not_backfilled() {
        let t=json!({"next":1260,"latestBar":1260,"online":true,"paper":true,
            "rrMode":"fixed","rr":150,"feeBp":10,"slipBp":2,"short":false});
        let mut m=Memory::new(60);
        for i in 1..=20 {
            m.push(&json!([i*60,100,103,99,101]),&t,0.,true).unwrap();
        }
        m.propose("local",[1,0,0,0],10,0,&m.packet(),None).unwrap();
        m.seal_forecast("local",&t,1270);
        m.seal_forecast("local",&t,1300);
        let trial=&m.forecasts[0]["trial"];
        assert_eq!(trial["reason"],"ready");
        assert_eq!(trial["time"],1320);
        assert_eq!(trial["received"],1270);
        assert_eq!(trial["distance"],4.);
        assert_eq!(trial["rr"],1.5);
        m.propose("other",[1,0,0,0],10,0,&m.packet(),None).unwrap();
        m.seal_forecast("other",&t,1320);
        assert_eq!(m.forecasts[1]["trial"]["reason"],"stale");
        let mut missing=t.clone();
        missing["slipBp"]=V::Null;
        m.propose("unknown",[1,0,0,0],10,0,&m.packet(),None).unwrap();
        m.seal_forecast("unknown",&missing,1261);
        assert_eq!(m.forecasts[2]["trial"]["reason"],"cost");
        assert!(m.pair.position.is_none() && m.pair.pending.is_none());
    }
}
