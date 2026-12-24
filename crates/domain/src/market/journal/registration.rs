//! Fixed, causal baselines for research captures. A fold boundary always
//! drops unfinished labels and history, even if the stream was continuous.
use super::{coverage::Segment, json, R, V};
use std::collections::{BTreeSet, VecDeque};

#[derive(serde::Serialize,serde::Deserialize,Clone, Copy, Default)]
pub(super) struct Close {
    pub(super) last: Option<i64>,
    pub(super) quote: Option<[i64; 4]>,
}
impl Close {
    fn price(self, mid: bool) -> Option<i64> {
        if mid {
            self.quote.map(|q| q[0] + q[2])
        } else {
            self.last.map(|p| p * 2)
        }
    }
}

pub(super) const HISTORY: usize = 8;

#[derive(Default)]
pub(super) struct Clock {
    pub(super) previous: Option<Segment>,
    pending: Option<(u64, u8, u8, Close)>,
}
impl Clock {
    pub(super) fn follows(&self, s: &Segment) -> bool {
        self.previous.as_ref().is_some_and(|old| s.follows(old))
    }
    pub(super) fn read(&mut self, s: &Segment) -> Vec<(u64, Option<Close>)> {
        let mut points = vec![];
        let (from, mut seen, mut bad, mut close) =
            self.pending
                .take()
                .unwrap_or((s.start.div_ceil(1000), 0, 0, Close::default()));

        for t in from..=s.end / 1000 {
            if let Some((a, b)) = s.slots.get(&t) {
                seen |= a;
                bad |= b
            }
            if let Some(c) = s.prices.get(&t) {
                close.last = c.last.or(close.last);
                close.quote = c.quote.or(close.quote);
            }
            if t == s.end / 1000 {
                self.pending = Some((t, seen, bad, close));
                break;
            }
            if seen & !bad & s.mask == s.mask {
                points.push((t, Some(close)));
            } else {
                points.push((t, None))
            }
            seen = 0;
            bad = 0;
            close = Close::default();
        }

        self.previous = Some(Segment {
            start: s.start,
            end: s.end,
            mask: s.mask,
            tick: s.tick,
            usable: true,
            last: s.last,
            ..Default::default()
        });

        points
    }
}

const RULES: [&str; 3] = ["flat", "trend", "reverse"];
const BANDS: [&str; 2] = ["fixed", "adaptive"];
const MIN_MOVES: usize = 20;

pub(super) fn classifications(
    window: &VecDeque<Close>,
    start: usize,
    h: usize,
    mid: bool,
    tick: i64,
) -> R<[(i64, i64); 6]> {
    let mut result = [(0, 0); 6];
    let px = |i: usize| window[start + i].price(mid).ok_or("Thiếu dữ liệu đã đóng");
    let now = px(HISTORY)?;
    let prior = px(HISTORY - 1)?;
    let end = px(HISTORY + h)?;
    let mut variation = 0u128;
    for i in 1..=HISTORY {
        variation += u128::from(px(i)?.abs_diff(px(i - 1)?))
    }
    let step = tick as u128 * 2;
    let adaptive = variation.div_ceil(HISTORY as u128 * step) * step;
    for (band, width) in [10 * step, adaptive].into_iter().enumerate() {
        let dir = |x: i64| {
            if x.unsigned_abs() as u128 > width {
                x.signum()
            } else {
                0
            }
        };
        let prediction = dir(now - prior);
        let truth = dir(end - now);
        for (rule, guess) in [0, prediction, -prediction].into_iter().enumerate() {
            result[3 * band + rule] = (guess, truth);
        }
    }

    Ok(result)
}
#[derive(Default)]
struct Fold {
    files: usize,
    observations: u64,
    hits: [u64; 12],
    first: Option<u64>,
    last: Option<u64>,
}

/// One initial period followed by two chronological out-of-sample windows.
/// Rules have no fitted parameters. The past is used only at forecast time.
pub struct Walk {
    mask: u8,
    h: usize,
    total: usize,
    seen: usize,
    folds: [Fold; 3],
    clock: Clock,
    window: VecDeque<Close>,
    moves: [Vec<u64>; 2],
    quote_files: usize,
    tick: Option<i64>,
}
impl Walk {
    pub fn new(mask: u8, h: u64, total: usize) -> R<Self> {
        if !crate::evaluation::HORIZONS_S.contains(&h)
            || !(1..=7).contains(&mask)
            || mask & 3 == 0
            || total == 0
        {
            return Err("Thiếu kênh hoặc sai thời hạn");
        }
        Ok(Self {
            mask,
            h: h as usize,
            total,
            seen: 0,
            folds: Default::default(),
            clock: Clock::default(),
            window: VecDeque::new(),
            moves: Default::default(),
            quote_files: 0,
            tick: None,
        })
    }
    pub fn separate(&mut self) {
        self.window.clear();
        self.clock = Clock::default();
    }
    pub fn push(&mut self, s: &Segment) -> R<()> {
        if self.seen >= self.total || s.mask != self.mask {
            return Err("Sai phạm vi nghiên cứu");
        }
        let index = self.seen * 3 / self.total;
        self.seen += 1;
        if !s.usable {
            self.separate();
            return Ok(());
        }
        if self.tick.replace(s.tick).is_some_and(|old| old != s.tick) || s.tick <= 0 {
            return Err("Bước giá thay đổi. Chọn các phiên cùng bước giá");
        }
        if self.folds[index].files == 0 || !self.clock.follows(s) {
            self.separate();
        }
        let f = &mut self.folds[index];
        f.files += 1;
        f.first.get_or_insert(s.start);
        f.last = Some(s.end);
        let before = self.moves[0].len();
        for (_, point) in self.clock.read(s) {
            match point {
                Some(c) => self.observe(index, c, s.tick)?,
                None => self.window.clear(),
            }
        }
        if self.moves[0].len() > before {
            self.quote_files += 1
        }
        Ok(())
    }
    fn observe(&mut self, index: usize, c: Close, tick: i64) -> R<()> {
        if let (Some(a), Some(b)) = (self.window.back().and_then(|p| p.quote), c.quote) {
            // Adverse movement of the SAME side, never the bid/ask spread.
            for (i, delta, price) in [(0, b[2] - a[2], a[2]), (1, a[0] - b[0], a[0])] {
                let ppm = (delta.max(0) as u128 * 1_000_000).div_ceil(price as u128);
                self.moves[i].push(ppm.min(u64::MAX as u128) as u64);
            }
        }
        self.window.push_back(c);
        if self.window.len() <= HISTORY + self.h {
            return Ok(());
        }
        let f = &mut self.folds[index];
        f.observations += 1;
        for (basis, mid) in [false, true].into_iter().enumerate() {
            if self.mask & (1 << basis) == 0 {
                continue;
            }
            let scores = classifications(&self.window, 0, self.h, mid, tick)?;
            for (k, (guess, truth)) in scores.into_iter().enumerate() {
                f.hits[6 * basis + k] += u64::from(guess == truth);
            }
        }
        self.window.pop_front();
        Ok(())
    }
    pub fn finish(mut self) -> R<V> {
        if self.seen != self.total {
            return Err("Thiếu phiên");
        }
        let ready = self.folds.iter().all(|f| f.observations > 0);
        let mut rules = vec![];
        for (basis, name) in ["trade", "mid"].iter().enumerate() {
            if self.mask & (1 << basis) == 0 {
                continue;
            }
            for (band, method) in BANDS.iter().enumerate() {
                for (rule, kind) in RULES.iter().enumerate() {
                    let id = 6 * basis + 3 * band + rule;
                    let hits = self
                        .folds
                        .iter()
                        .skip(1)
                        .map(|f| f.hits[id])
                        .collect::<Vec<_>>();
                    rules.push(json!({"id":id,"basis":name,"rule":kind,"band":method,
                        "lookback_s":1,"history_s":HISTORY,"fixed_ticks":if band==0{Some(10)}else{None},
                        "adaptive_rounding":if band==1{Some("ceil_mean_abs_ticks")}else{None},
                        "hits":hits,"checked":ready}));
                }
            }
        }
        let folds = self
            .folds
            .iter()
            .map(
                |f| json!({"sessions":f.files,"start":f.first,"end":f.last,"count":f.observations}),
            )
            .collect::<Vec<_>>();
        let n = self.moves[0].len();
        let mut proposal = V::Null;
        if n >= MIN_MOVES && self.quote_files >= 2 {
            for v in &mut self.moves {
                v.sort_unstable()
            }
            let at = |pct: usize| {
                self.moves
                    .each_ref()
                    .map(|v| v[(n * pct).div_ceil(100) - 1])
            };
            let adverse = at(95);
            if adverse.iter().all(|&v| v < 1_000_000) {
                proposal = json!({"normal":at(50),"adverse":adverse});
            }
        }
        Ok(
            json!({"method":"spot-direction-v1","mask":self.mask,"horizon_s":self.h,
            "tick_e8":self.tick,"clock":"receipt_utc_closed","checked":ready,"rules":rules,"folds":folds,
            "slippage":{"method":"same_side_adverse_1s_p50_p95_ppm","moves":n,"sessions":self.quote_files,
            "minimum":MIN_MOVES,"proposal":proposal}}),
        )
    }
}

fn pair(value: &V) -> R<[u64; 2]> {
    serde_json::from_value::<[u64; 2]>(value.clone())
        .ok()
        .filter(|a| a.iter().all(|x| *x < 1_000_000))
        .ok_or("Phí hoặc trượt giá phải từ 0 đến dưới 100% mỗi chiều")
}

fn costs(req: &V, walk: &V) -> R<V> {
    if req.is_null() {
        return Ok(V::Null);
    }
    if walk["mask"].as_u64().unwrap_or(0) & 2 == 0 {
        return Err("Thiếu Bid/Ask để tính chi phí");
    }
    let fee = pair(&req["fees"])?;
    let slip = &req["slippage"];
    match req["mode"].as_str() {
        Some("manual") => {}
        Some("accepted") if !slip.is_null() && *slip == walk["slippage"]["proposal"] => {}
        _ => return Err("Cần duyệt lại đề xuất hoặc tự nhập trượt giá"),
    }
    let normal = pair(&slip["normal"])?;
    let adverse = pair(&slip["adverse"])?;
    if (0..2).any(|i| adverse[i] < normal[i] || adverse[i] + fee[i] >= 1_000_000) {
        return Err(
            "Trượt giá bất lợi không được thấp hơn mức thường. Tổng mỗi chiều phải dưới 100%",
        );
    }
    Ok(
        json!({"fees":fee,"slippage":{"normal":normal,"adverse":adverse},"mode":req["mode"],
        "unit":"ppm","sides":["buy","sell"],"spread":"in_quotes"}),
    )
}

/// Only the locally reproduced catalogue can supply rules and parameters.
pub fn freeze(req: &V, walk: &V, configs: u64) -> R<V> {
    let ids = req["ids"]
        .as_array()
        .filter(|a| !a.is_empty() && a.len() as u64 == configs)
        .ok_or("Số cấu hình phải khớp nhóm đã chọn")?;
    if walk["checked"] != true {
        return Err("Chưa đủ hai cửa sổ kiểm tra cuốn chiếu");
    }
    let mut seen = BTreeSet::new();
    let mut rules = vec![];
    for id in ids {
        if !seen.insert(id.as_u64().ok_or("Mã ứng viên sai")?) {
            return Err("Ứng viên bị trùng");
        }
        let rule = walk["rules"]
            .as_array()
            .and_then(|v| v.iter().find(|r| r["id"] == *id && r["checked"] == true))
            .ok_or("Cấu hình chưa kiểm tra đúng phạm vi")?;
        rules.push(rule);
    }
    let cost = costs(&req["costs"], walk)?;
    let sizing = if req["quantity"].is_null() || req["stop_ppm"].is_null() {
        V::Null
    } else {
        let qty = crate::market::fixed(&req["quantity"], false)
            .map_err(|_| "Nhập lượng BTC dương, tối đa 8 chữ số thập phân")?;
        let stop = req["stop_ppm"]
            .as_u64()
            .filter(|n| (1..1_000_000).contains(n))
            .ok_or("Khoảng dừng phải lớn hơn 0 và dưới 100%")?;
        json!({"quantity_e8":qty.to_string(),"stop_ppm":stop,"basis":"normal_entry_risk"})
    };
    Ok(
        json!({"run":req["run"],"method":walk["method"],"clock":walk["clock"],"tick_e8":walk["tick_e8"],
        "folds":walk["folds"],"candidates":rules,"costs":cost,"direction_only":cost.is_null()||sizing.is_null(),"sizing":sizing,"scoring":"spot-v1",
        "policy":crate::evaluation::confirmation::COST_POLICY,"approved":false}),
    )
}
