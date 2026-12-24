//! One streaming pass over a sealed group. Prices never leave the scorer.
//! Signals are fixed at issue, entries share the same Ask and initial risk.
//! No account balance or live permission can be modified by this module.
use super::{
    coverage::Segment,
    json,
    liquidity::cost,
    registration::{classifications, Clock, Close, HISTORY},
    R, V,
};
use crate::evaluation::{
    eligibility,
    stability::{holm, sign_probability},
    HORIZONS_S,
};
use std::collections::VecDeque;

pub mod rehearsal;
const PPM: i128 = 1_000_000;
fn num(v: &V) -> R<u64> {
    v.as_u64().ok_or("Thiếu tham số đã khóa")
}
fn pair(v: &V) -> R<[u64; 2]> {
    let a = [num(&v[0])?, num(&v[1])?];
    if a.iter().any(|&x| x >= 1_000_000) {
        return Err("Chi phí không hợp lệ");
    }
    Ok(a)
}
struct Terms {
    fee: [u64; 2],
    slip: [[u64; 2]; 2],
    qty: i64,
    stop: u64,
    tick: i64,
}
impl Terms {
    fn new(g: &V, tick: i64) -> R<Self> {
        let a = &g["costs"];
        let s = &g["sizing"];
        let qty = s["quantity_e8"]
            .as_str()
            .and_then(|x| x.parse::<i64>().ok())
            .filter(|q| (1..100_000_000_000_000_000).contains(q))
            .ok_or("Sai lượng BTC")?;
        let stop = num(&s["stop_ppm"])?;
        if !(1..1_000_000).contains(&stop) {
            return Err("Sai khoảng dừng");
        }
        Ok(Self {
            qty,
            stop,
            tick,
            fee: pair(&a["fees"])?,
            slip: [
                pair(&a["slippage"]["normal"])?,
                pair(&a["slippage"]["adverse"])?,
            ],
        })
    }
    fn price(&self, p: i64, scenario: usize, buy: bool) -> i64 {
        let d = i128::from(self.slip[scenario][usize::from(!buy)]);
        let x = i128::from(p);
        if buy {
            ((x * (PPM + d) + PPM - 1) / PPM) as i64
        } else {
            (x * (PPM - d) / PPM) as i64
        }
    }
    fn value(&self, p: i64, scenario: usize, buy: bool) -> i128 {
        cost(
            self.price(p, scenario, buy),
            self.qty,
            self.fee[usize::from(!buy)],
            buy,
        )
    }
}
#[derive(Default, Clone, Copy)]
enum Outcome {
    #[default]
    Pending,
    Expired,
    NoEntry,
    NoExit,
    Filled([i128; 2], bool),
}

#[derive(Default, Clone)]
struct Attempt {
    entry: [i128; 2],
    risk: i128,
    trigger: i64,
    exit: [Outcome; 2],
}
impl Attempt {
    fn advance(
        &mut self,
        age: u64,
        delay: u64,
        ends: [u64; 2],
        q: [i64; 4],
        bids: &[[i64; 2]],
        terms: &Terms,
    ) -> R<()> {
        if age < delay {
            return Ok(());
        }
        if age == delay {
            for (i, h) in ends.iter().enumerate() {
                if delay >= *h {
                    self.exit[i] = Outcome::Expired
                } else if q[3] < terms.qty {
                    self.exit[i] = Outcome::NoEntry
                }
            }
            if !self.exit.iter().any(|v| matches!(v, Outcome::Pending)) {
                return Ok(());
            }
            self.entry = [0, 1].map(|s| terms.value(q[2], s, true));
            let px = i128::from(terms.price(q[2], 0, true));
            let tick = i128::from(terms.tick);
            self.trigger = (px * (PPM - i128::from(terms.stop)) / PPM / tick * tick) as i64;
            self.risk = self.entry[0] - terms.value(self.trigger, 0, false);
            if self.trigger <= 0 || self.risk <= 0 {
                return Err("Không xác định được 1R theo bước giá");
            }
        }
        let hit = if age == delay {
            (q[0] <= self.trigger).then_some([q[0], q[1]])
        } else {
            bids.iter().copied().find(|v| v[0] <= self.trigger)
        };
        for (i, end) in ends.iter().enumerate() {
            if !matches!(self.exit[i], Outcome::Pending) || hit.is_none() && age != *end {
                continue;
            }
            let [price, available] = hit.unwrap_or([q[0], q[1]]);
            if available < terms.qty {
                self.exit[i] = Outcome::NoExit;
                continue;
            }
            let values =
                [0, 1].map(|s| (terms.value(price, s, false) - self.entry[s]) * PPM / self.risk);
            self.exit[i] = Outcome::Filled(values, hit.is_some());
        }
        Ok(())
    }
}
#[derive(Default, Clone)]
struct Side {
    expired: u64,
    no_entry: u64,
    no_exit: u64,
    filled: u64,
    stopped: u64,
}
impl Side {
    fn update(&mut self, v: Outcome) -> R<()> {
        match v {
            Outcome::Expired => self.expired += 1,
            Outcome::NoEntry => self.no_entry += 1,
            Outcome::NoExit => self.no_exit += 1,
            Outcome::Filled(_, stop) => {
                self.filled += 1;
                self.stopped += u64::from(stop)
            }
            Outcome::Pending => return Err("Chưa kết thúc cơ hội"),
        }
        Ok(())
    }
    fn view(&self) -> V {
        json!({"intent":self.expired+self.no_entry+self.no_exit+self.filled,"expired":self.expired,
            "short_entry":self.no_entry,"short_exit":self.no_exit,"executed":self.filled,"stopped":self.stopped})
    }
}
#[derive(Default, Clone)]
struct Cell {
    sides: [Side; 2],
    count: u64,
    totals: [[i128; 2]; 2],
    blocks: Vec<Option<[[i128; 2]; 2]>>,
}
impl Cell {
    fn add(
        &mut self,
        attempt: &Attempt,
        block: usize,
        margin: i128,
        direct: Option<[bool; 2]>,
    ) -> R<()> {
        let mut exits = attempt.exit;
        if let Some(wants) = direct {
            for i in 0..2 {
                if wants[i] {
                    exits[i] = attempt.exit[0];
                    self.sides[i].update(exits[i])?
                } else {
                    exits[i] = Outcome::Filled([0, 0], false)
                }
            }
        } else {
            for (side, v) in self.sides.iter_mut().zip(exits) {
                side.update(v)?
            }
        }
        self.record(exits, block, margin);
        Ok(())
    }
    fn record(&mut self, exits: [Outcome; 2], block: usize, margin: i128) {
        if let [Outcome::Filled(a, _), Outcome::Filled(b, _)] = exits {
            self.count += 1;
            if self.blocks.len() <= block {
                self.blocks.resize(block + 1, None)
            }
            let sums = self.blocks[block].get_or_insert([[0; 2]; 2]);
            for s in 0..2 {
                self.totals[s][0] += a[s];
                self.totals[s][1] += b[s];
                sums[s][0] += a[s];
                sums[s][1] += a[s] - b[s] - margin;
            }
        }
    }
    fn evidence(&self, blocks: usize, scenario: usize, metric: usize) -> V {
        let (mut up, mut down, mut tied) = (0, 0, 0);
        for sums in self.blocks.iter().take(blocks).flatten() {
            match sums[scenario][metric].cmp(&0) {
                std::cmp::Ordering::Greater => up += 1,
                std::cmp::Ordering::Less => down += 1,
                _ => tied += 1,
            }
        }
        json!({"up":up,"down":down,"ties":tied,"missing":blocks-up-down-tied,"p":sign_probability(up,down),"holm":null})
    }
}

// Each horizon has its own exit, but all pairs on a price basis share
// one inclusion decision. Individual fill counts survive a group exclusion.
struct Frames {
    personal: Option<u64>,
    horizons: Vec<u64>,
    basis: Vec<usize>,
    pairs: Vec<Vec<(usize, Vec<Cell>)>>,
}
impl Frames {
    fn new(plan: &V, candidates: &[Candidate], n: usize) -> R<Self> {
        let members = plan["members"]
            .as_array()
            .filter(|a| a.len() == candidates.len() && a.len() >= 2)
            .ok_or("Sai danh sách khung")?;
        let mut horizons = vec![];
        let mut basis = vec![];
        for (i, m) in members.iter().enumerate() {
            let h = num(&m["horizon_s"])?;
            let b = candidates[i].id / 6;
            if !HORIZONS_S.contains(&h)
                || m["rule"] != plan["registration"]["candidates"][i]
                || m["basis"] != ["trade", "mid"][b]
                || (0..i).any(|j| basis[j] == b && horizons[j] == h)
            {
                return Err("Sai khung hoặc cơ sở giá");
            }
            horizons.push(h);
            basis.push(b);
        }
        let pairs: Vec<Vec<_>> = basis
            .iter()
            .enumerate()
            .map(|(i, b)| {
                (0..basis.len())
                    .filter(|&j| j != i && basis[j] == *b)
                    .map(|j| (j, vec![Cell::default(); n]))
                    .collect()
            })
            .collect();
        let personal = plan["registration"]["personal_s"].as_u64();
        if personal.is_some_and(|h| !HORIZONS_S.contains(&h)) {
            return Err("Sai khung cá nhân");
        }
        let extra = horizons
            .iter()
            .filter(|&&h| personal.is_some_and(|p| p != h))
            .count();
        if pairs.iter().any(Vec::is_empty)
            || horizons.iter().max().copied() != Some(num(&plan["horizon_s"])?)
            || (pairs.iter().map(Vec::len).sum::<usize>() + extra) * n * 4
                != num(&plan["comparisons"])? as usize
        {
            return Err("Sai số phép thử");
        }
        Ok(Self {
            personal,
            horizons,
            basis,
            pairs,
        })
    }
    fn settle(&mut self, active: &Active, n: usize, margin: i128) -> R<()> {
        for d in 0..n {
            let mut usable = [true; 2];
            let mut exits = vec![Outcome::Filled([0, 0], false); self.basis.len()];
            for (i, &b) in self.basis.iter().enumerate() {
                if active.wants[i].0 {
                    exits[i] = active.attempts[i * n + d].exit[0];
                    usable[b] &= matches!(exits[i], Outcome::Filled(..));
                }
            }
            for (i, others) in self.pairs.iter_mut().enumerate() {
                for (j, cells) in others {
                    let cell = &mut cells[d];
                    for (side, k) in cell.sides.iter_mut().zip([i, *j]) {
                        if active.wants[k].0 {
                            side.update(exits[k])?
                        }
                    }
                    if usable[self.basis[i]] {
                        cell.record([exits[i], exits[*j]], active.block, margin)
                    }
                }
            }
        }
        Ok(())
    }
}

struct Candidate {
    id: usize,
    hits: u64,
    buys: u64,
    cells: Vec<Cell>,
    against: Option<usize>,
    direct: Vec<Cell>,
}
struct Active {
    start: u64,
    block: usize,
    wants: Vec<(bool, Option<bool>)>,
    attempts: Vec<Attempt>,
}
pub struct Group {
    frames: Option<Frames>,
    clock: Clock,
    window: VecDeque<Close>,
    tail: Vec<[i64; 2]>,
    terms: Option<Terms>,
    ends: [u64; 2],
    span: u64,
    mask: u8,
    tick: i64,
    delays: Vec<u64>,
    candidates: Vec<Candidate>,
    rule: V,
    alpha: u64,
    margin: i128,
    stride: usize,
    sessions: usize,
    family: usize,
    earliest: u64,
    base: Option<u64>,
    active: Option<Active>,
    scheduled: u64,
    valid: u64,
    direction: u64,
}
impl Group {
    pub fn new(plan: &V) -> R<Self> {
        let g = &plan["registration"];
        let rule = &plan["execution"];
        eligibility::validate(rule).map_err(|_| "Sai ngưỡng thực hiện")?;
        let tick = g["tick_e8"]
            .as_i64()
            .filter(|n| *n > 0)
            .ok_or("Sai bước giá")?;
        let mask = num(&plan["mask"])? as u8;
        let delays: Vec<u64> =
            serde_json::from_value(rule["delays"].clone()).map_err(|_| "Sai độ trễ")?;
        let ends = [num(&plan["horizon_s"])?, num(&g["standard_s"])?];
        let stride = num(&g["block_sessions"])? as usize;
        if g["scoring"] != "spot-v1"
            || g["method"] != "spot-direction-v1"
            || g["policy"] != crate::evaluation::confirmation::COST_POLICY
            || stride < 2
            || ends.iter().any(|x| !HORIZONS_S.contains(x))
        {
            return Err("Sai chính sách đã khóa");
        }
        let terms = if g["direction_only"] == true {
            None
        } else {
            Some(Terms::new(g, tick)?)
        };
        let mut candidates = vec![];
        for r in g["candidates"].as_array().ok_or("Chưa đăng ký")? {
            let id = num(&r["id"])? as usize;
            if id >= 12 || mask & (1 << (id / 6)) == 0 || r["checked"] != true {
                return Err("Sai quy tắc");
            }
            let against = if plan["purpose"] == "shadow" {
                let old = g["incumbents"][if id < 6 { "trade" } else { "mid" }]["rule"]["id"]
                    .as_u64()
                    .map(|n| n as usize);
                if old.is_some_and(|n| n >= 12 || n / 6 != id / 6) {
                    return Err("Sai đối chiếu");
                }
                old.filter(|n| *n != id)
            } else {
                None
            };
            candidates.push(Candidate {
                against,
                direct: if against.is_some() {
                    vec![Cell::default(); delays.len()]
                } else {
                    vec![]
                },
                id,
                hits: 0,
                buys: 0,
                cells: vec![Cell::default(); delays.len()],
            });
        }
        if candidates.is_empty() || plan["configurations"] != candidates.len() {
            return Err("Sai nhóm");
        }
        if plan["purpose"] == "shadow" {
            let ids = plan["finalists"]
                .as_array()
                .ok_or("Thiếu danh sách song song")?;
            candidates.retain(|c| ids.contains(&json!(c.id)));
            if candidates.is_empty() || candidates.len() != ids.len() {
                return Err("Sai danh sách song song");
            }
        }
        let frames = if plan["purpose"] == "compare" {
            Some(Frames::new(plan, &candidates, delays.len())?)
        } else {
            None
        };
        let personal = frames.as_ref().and_then(|f| f.personal);
        Ok(Self {
            frames,
            family: num(&plan["comparisons"])? as usize,
            terms,
            ends,
            span: ends[0].max(ends[1]).max(personal.unwrap_or(0)),
            mask,
            tick,
            delays,
            candidates,
            rule: rule.clone(),
            alpha: num(&plan["alpha_bp"])?,
            margin: i128::from(num(&plan["margin_milli_r"])?) * 1000,
            stride,
            clock: Clock::default(),
            window: VecDeque::new(),
            earliest: 0,
            base: None,
            active: None,
            tail: vec![],
            sessions: 0,
            scheduled: 0,
            valid: 0,
            direction: 0,
        })
    }
    pub fn separate(&mut self) {
        self.clock = Clock::default();
        self.window.clear();
        self.tail.clear();
        self.active = None
    }
    pub fn push(&mut self, mut segment: Segment) -> R<()> {
        if !segment.usable || segment.mask != self.mask || segment.tick != self.tick {
            return Err("Dữ liệu khác phạm vi khóa");
        }
        if !self.clock.follows(&segment) {
            self.separate();
            self.earliest = segment.start.div_ceil(1000) + HISTORY as u64 + self.span;
        }
        self.base
            .get_or_insert(segment.start.div_ceil(1000) + HISTORY as u64);
        for (t, point) in self.clock.read(&segment) {
            let mut bids = std::mem::take(&mut self.tail);
            if let Some(extra) = segment.bids.remove(&t) {
                bids.extend(extra)
            }
            self.step(t, point, &bids)?;
        }
        if let Some(extra) = segment.bids.remove(&(segment.end / 1000)) {
            self.tail.extend(extra)
        }
        self.sessions += 1;
        Ok(())
    }
    fn tags(&self, h: usize) -> R<[(i64, i64); 12]> {
        let offset = self.window.len() - 1 - HISTORY - h;
        let mut labels = [(0, 0); 12];
        for i in 0..2 {
            if self.mask & (1 << i) != 0 {
                labels[6 * i..6 * i + 6].copy_from_slice(&classifications(
                    &self.window,
                    offset,
                    h,
                    i == 1,
                    self.tick,
                )?)
            }
        }
        Ok(labels)
    }
    fn step(&mut self, t: u64, point: Option<Close>, bids: &[[i64; 2]]) -> R<()> {
        let base = self.base.unwrap();
        let aligned = t >= base && (t - base).is_multiple_of(self.span);
        if self.terms.is_some() && aligned && t >= self.earliest {
            self.scheduled += 1
        }
        let Some(close) = point else {
            self.window.clear();
            self.active = None;
            return Ok(());
        };
        self.window.push_back(close);
        let h = self.ends[0] as usize;
        if self.frames.is_some() {
            if self.window.len() > HISTORY + 1 {
                self.window.pop_front();
            }
        } else if self.window.len() > HISTORY + h {
            self.direction += 1;
            let tags = self.tags(h)?;
            for c in &mut self.candidates {
                let (prediction, actual) = tags[c.id];
                c.hits += u64::from(prediction == actual);
                c.buys += u64::from(prediction > 0);
            }
            self.window.pop_front();
        }
        let Some(terms) = &self.terms else {
            return Ok(());
        };
        if let Some(active) = &mut self.active {
            let age = t - active.start;
            if age > self.span {
                return Err("Lịch không liên tục");
            }
            for (k, attempt) in active.attempts.iter_mut().enumerate() {
                let delay = self.delays[k % self.delays.len()];
                let mut ends = self.ends;
                if let Some(frames) = &self.frames {
                    ends[0] = frames.horizons[k / self.delays.len()];
                    ends[1] = frames.personal.unwrap_or(ends[0]);
                    if delay >= self.span {
                        attempt.exit = [Outcome::Expired; 2];
                        continue;
                    }
                }
                attempt.advance(
                    age,
                    delay,
                    ends,
                    close.quote.ok_or("Thiếu báo giá")?,
                    bids,
                    terms,
                )?;
            }
            if age == self.span {
                self.valid += 1;
                if let Some(frames) = &mut self.frames {
                    let n = self.delays.len();
                    frames.settle(active, n, self.margin)?;
                    // Same entry signal and risk, change only the exit horizon.
                    for (i, c) in self.candidates.iter_mut().enumerate() {
                        if active.wants[i].0
                            && frames.personal.is_some_and(|p| p != frames.horizons[i])
                        {
                            for (d, cell) in c.cells.iter_mut().enumerate() {
                                cell.add(
                                    &active.attempts[i * n + d],
                                    active.block,
                                    self.margin,
                                    None,
                                )?;
                            }
                        }
                    }
                } else {
                    for (c, &(wants, old)) in self.candidates.iter_mut().zip(&active.wants) {
                        if let Some(previous) = old {
                            for (cell, attempt) in c.direct.iter_mut().zip(&active.attempts) {
                                cell.add(
                                    attempt,
                                    active.block,
                                    self.margin,
                                    Some([wants, previous]),
                                )?
                            }
                        }
                        if wants {
                            for (cell, attempt) in c.cells.iter_mut().zip(&active.attempts) {
                                cell.add(attempt, active.block, self.margin, None)?
                            }
                        }
                    }
                }
                self.active = None;
            }
        }
        if aligned && self.window.len() > HISTORY {
            let tags = self.tags(0)?;
            let wants = self
                .candidates
                .iter()
                .map(|c| (tags[c.id].0 > 0, c.against.map(|n| tags[n].0 > 0)))
                .collect();
            self.active = Some(Active {
                start: t,
                block: self.sessions / self.stride,
                wants,
                attempts: vec![
                    Attempt::default();
                    self.delays.len()
                        * self.frames.as_ref().map_or(1, |f| f.horizons.len())
                ],
            });
        }
        Ok(())
    }

    pub fn finish(self) -> V {
        let mut cases = vec![];
        let mut tests = vec![];
        let mut directions = vec![];
        let blocks = self.sessions / self.stride;
        for (i, c) in self.candidates.iter().enumerate() {
            if self.frames.is_none() {
                directions
                    .push(json!({"id":c.id,"count":self.direction,"hits":c.hits,"up":c.buys}));
            }
            if self.terms.is_none() {
                continue;
            }
            let ordinary = [(None, &c.cells), (c.against, &c.direct)]
                .into_iter()
                .filter(|(against, _)| {
                    self.frames.as_ref().is_none_or(|f| {
                        against.is_none() && f.personal.is_some_and(|p| p != f.horizons[i])
                    })
                });
            let matched = self
                .frames
                .iter()
                .flat_map(|f| f.pairs[i].iter().map(|(j, cells)| (Some(*j), cells)));
            let id = if self.frames.is_some() { i } else { c.id };
            for (against, cells) in ordinary.chain(matched) {
                for (delay, cell) in self.delays.iter().zip(cells) {
                    for s in 0..2 {
                        let [a, b] = cell.totals[s];
                        let avg =
                            |x: i128| (cell.count > 0).then(|| x as f64 / cell.count as f64 / 1e6);
                        let mut v = json!({"against":against,"candidate":i+1,"id":id,"delay_s":delay,"stress":s==1,"count":cell.count,
                        "main_r":avg(a),"standard_r":avg(b),"gain_r":avg(a-b),"positive":a>0,
                        "improved":a-b>i128::from(cell.count)*self.margin,"scheduled":self.scheduled,
                        "opportunities":{"valid":self.valid,"main":cell.sides[0].view(),"standard":cell.sides[1].view()},
                        "net":cell.evidence(blocks,s,0),"gain":cell.evidence(blocks,s,1)});
                        v["rates"] = eligibility::rates(&v, &self.rule);
                        for k in ["net", "gain"] {
                            if let Some(p) = v[k]["p"].as_f64() {
                                tests.push((p, (cases.len(), k)))
                            }
                        }
                        cases.push(v)
                    }
                }
            }
        }
        holm(&mut tests, self.family.max(2 * cases.len()));
        for (p, (i, k)) in tests {
            cases[i][k]["holm"] = json!(p)
        }
        let confirmed = |x: &V| {
            x["up"].as_u64() > x["down"].as_u64()
                && x["holm"]
                    .as_f64()
                    .is_some_and(|p| p * 10000. <= self.alpha as f64)
        };
        for row in &mut cases {
            let status = if row["count"] == 0 {
                "no_pairs"
            } else if row["positive"] != true {
                "nonpositive"
            } else if row["stress"] == false && row["improved"] != true {
                "below_margin"
            } else if !confirmed(&row["net"]) || row["stress"] == false && !confirmed(&row["gain"])
            {
                "unconfirmed"
            } else if row["rates"]["main"] != true || row["rates"]["standard"] != true {
                "execution"
            } else {
                "passed"
            };
            row["status"] = json!(status);
        }
        let required = self.rule["required"].as_array().unwrap();
        let mut survivors = vec![];
        if self.frames.is_none() && !required.is_empty() && self.terms.is_some() {
            for (i, c) in self.candidates.iter().enumerate() {
                if required.iter().all(|d| {
                    cases
                        .iter()
                        .filter(|v| {
                            v["against"].is_null()
                                && v["candidate"] == i + 1
                                && v["delay_s"] == *d
                                && v["status"] == "passed"
                        })
                        .count()
                        == 2
                }) {
                    survivors.push(c.id)
                }
            }
        }
        json!({"directions":directions,"cases":cases,"blocks":blocks,"tail":self.sessions%self.stride,"sessions":self.sessions,
        "direction_only":self.terms.is_none(),"anchor_s":self.base,"spacing_s":self.span,"shadow_candidates":survivors,
        "approved":false,"live":false,"notify":false})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn frame_exclusion_is_per_basis_and_preserves_execution() {
        let mut frames = Frames {
            personal: None,
            horizons: vec![5, 10, 15, 5, 10],
            basis: vec![0, 0, 0, 1, 1],
            pairs: vec![
                vec![(1, vec![Cell::default()]), (2, vec![Cell::default()])],
                vec![],
                vec![],
                vec![(4, vec![Cell::default()])],
                vec![],
            ],
        };
        let mut a = Active {
            block: 0,
            start: 0,
            wants: vec![
                (true, None),
                (false, None),
                (true, None),
                (true, None),
                (false, None),
            ],
            attempts: vec![Attempt::default(); 5],
        };
        for i in [0, 3] {
            a.attempts[i].exit[0] = Outcome::Filled([10, 5], false)
        }
        a.attempts[2].exit[0] = Outcome::NoExit;
        frames.settle(&a, 1, 0).unwrap();
        assert_eq!(frames.pairs[0][0].1[0].count, 0);
        assert_eq!(frames.pairs[0][0].1[0].sides[0].filled, 1);
        assert_eq!(frames.pairs[0][1].1[0].sides[1].no_exit, 1);
        let c = &frames.pairs[3][0].1[0];
        assert_eq!(c.totals, [[10, 0], [5, 0]]);
        assert_eq!(c.sides[1].view()["intent"], 0);
    }
    #[test]
    fn direct_abstention_is_zero_but_missing_volume_is_never_zero() {
        let mut cell = Cell::default();
        let mut a = Attempt {
            exit: [Outcome::NoExit, Outcome::Expired],
            ..Default::default()
        };
        cell.add(&a, 0, 20, Some([true, false])).unwrap();
        assert_eq!((cell.count, cell.sides[0].no_exit), (0, 1));
        cell.add(&a, 0, 20, Some([false, false])).unwrap();
        assert_eq!(cell.count, 1);
        a.exit[0] = Outcome::Filled([90, 80], false);
        cell.add(&a, 0, 20, Some([false, true])).unwrap();
        assert_eq!(cell.totals, [[0, 90], [0, 80]]);
        cell.add(&a, 0, 20, Some([true, true])).unwrap();
        assert_eq!(cell.totals, [[90, 180], [80, 160]]);
        assert_eq!((cell.sides[0].filled, cell.sides[1].filled), (1, 2));
        assert_eq!(cell.blocks[0].unwrap()[0], [90, -150]);
    }
    #[test]
    fn long_sign_series_does_not_lose_evidence_after_24_blocks() {
        assert!((sign_probability(25, 0).unwrap() - 2_f64.powi(-24)).abs() < 1e-17);
        assert!((sign_probability(500, 500).unwrap() - 1.).abs() < 1e-10);
        assert!(sign_probability(1200, 0).unwrap() > 0.);
    }
}
