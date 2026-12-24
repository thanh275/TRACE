//! Eligibility planning, never prices. Keep observations in UTC seconds so
//! that a file boundary cannot shift a target or manufacture another sample.
use super::{json, R, V};
use std::collections::BTreeMap;

#[derive(Default)]
pub struct Segment {
    pub(super) start: u64,
    pub(super) end: u64,
    pub(super) mask: u8,
    pub(super) tick: i64,
    pub(super) usable: bool,
    pub(super) first: [Option<(u64, u64)>; 3],
    pub(super) last: [Option<(u64, u64)>; 3],
    // Ephemeral, never included in the price-free technical index.
    pub(super) events:BTreeMap<u64,Vec<(u64,[i64;4])>>,
    pub(super) bids: BTreeMap<u64,Vec<[i64;2]>>,
    pub(super) prices: BTreeMap<u64, super::registration::Close>,
    pub(super) slots: BTreeMap<u64, (u8, u8)>,
}
impl Segment {
    pub fn technical(&self, bytes: u64) -> V {
        json!({"v":1,"bytes":bytes,"start":self.start,"end":self.end,"mask":self.mask,"tick":self.tick,
          "first":self.first,"last":self.last,"slots":self.slots,"usable":self.usable})
    }
    pub fn from_index(v: V, bytes: u64, start: u64, deadline: u64) -> Option<Self> {
        if v["v"] != 1 || v["bytes"] != bytes || v["usable"] != true {
            return None;
        }
        let s = Self {
            start: v["start"].as_u64()?,
            end: v["end"].as_u64()?,
            mask: v["mask"].as_u64()?.try_into().ok()?,
            tick: v["tick"].as_i64()?,
            usable: true,
            first: serde_json::from_value(v["first"].clone()).ok()?,
            last: serde_json::from_value(v["last"].clone()).ok()?,
            events:BTreeMap::new(),
            bids:BTreeMap::new(),
            prices: BTreeMap::new(),
            slots: serde_json::from_value(v["slots"].clone()).ok()?,
        };
        if s.start < start
            || s.end < s.start
            || s.end > deadline
            || s.end - s.start > 4_200_000
            || s.tick <= 0
            || s.slots
                .iter()
                .any(|(t, (a, b))| *t < s.start / 1000 || *t > s.end / 1000 || *a > 7 || *b > 7)
            || s.first
                .iter()
                .chain(&s.last)
                .flatten()
                .any(|(ms, _)| *ms < s.start || *ms > s.end)
        {
            return None;
        }
        Some(s)
    }
    pub(super) fn observe(&mut self, ms: u64, i: usize, id: u64) {
        self.first[i].get_or_insert((ms, id));
        self.last[i] = Some((ms, id));
        self.slots.entry(ms / 1000).or_default().0 |= 1 << i;
    }
    pub(super) fn disrupt(&mut self, ms: u64, bits: u8) {
        self.slots.entry(ms / 1000).or_default().1 |= bits;
    }
    pub(super) fn follows(&self, prev: &Self) -> bool {
        if self.mask != prev.mask
            || self.tick != prev.tick
            || self.start < prev.end
            || self.start - prev.end > 1000
            || !self.usable
            || !prev.usable
        {
            return false;
        }
        // Do not infer continuity from timestamps alone. For book snapshots
        // or coalesced updates a skipped identifier is inconclusive.
        (0..3).all(|i| {
            if self.mask & (1 << i) == 0 {
                return true;
            }
            match (prev.last[i], self.first[i]) {
                (Some((a, x)), Some((b, y))) => {
                    b.checked_sub(a).is_some_and(|dt| dt <= 1000) && x.checked_add(1) == Some(y)
                }
                _ => false,
            }
        })
    }
}

/// One scope per survey. The caller supplies only research captures from
/// the BTCUSDT Spot reader, in their original registration order.
pub struct Survey {
    mask: u8,
    h: u64,
    last: Option<Segment>,
    base: u64,
    pending: Option<(u64, u8, u8)>,
    runs: [u64; 3],
    pairs: [u64; 3],
    possible: u64,
    joined: u64,
    files: u64,
    seconds: u64,
    through: u64,
    skipped: u64,
}
impl Survey {
    pub fn new(mask: u8, h: u64) -> R<Self> {
        if !(1..=7).contains(&mask) || mask & 3 == 0 || !crate::evaluation::HORIZONS_S.contains(&h)
        {
            return Err("Cần khung hợp lệ và kênh giá");
        }
        Ok(Self {
            mask,
            h,
            last: None,
            base: 0,
            pending: None,
            runs: [0; 3],
            pairs: [0; 3],
            possible: 0,
            joined: 0,
            files: 0,
            seconds: 0,
            through: 0,
            skipped: 0,
        })
    }
    pub fn for_group(mask:u8,h:u64,standard:u64)->R<Self>{
        let mut s=Self::new(mask,h)?;
        if !crate::evaluation::HORIZONS_S.contains(&standard){return Err("Sai chuẩn")}
        s.h=h.max(standard)+super::registration::HISTORY as u64;
        Ok(s)
    }
    pub fn separate(&mut self) {
        if let Some(p) = self.last.take() {
            let length = (p.end / 1000).saturating_sub(self.base);
            self.possible += length.saturating_sub(self.h);
            self.seconds += length;
        }
        self.pending = None;
        self.runs = [0; 3];
    }
    fn close(&mut self, slot: u64, bits: u8, bad: u8) {
        let valid = bits & !bad;
        let requirements = [1, 2, self.mask];
        for (i, req) in requirements.into_iter().enumerate() {
            if valid & req == req {
                self.runs[i] += 1;
                self.pairs[i] += u64::from(self.runs[i] > self.h);
            } else {
                self.runs[i] = 0;
            }
        }
        self.pending = Some((slot + 1, 0, 0));
    }
    pub fn push(&mut self, mut s: Segment) -> R<()> {
        if self.mask != s.mask || s.end < s.start || s.end - s.start > 4_200_000 {
            return Err("Sai phạm vi kiểm tra");
        }
        if s.start < self.through {
            return Err("Phiên trùng hoặc đồng hồ lùi. Không cộng trùng dữ liệu");
        }
        self.through = s.end;
        if !s.usable {
            self.skipped += 1;
            self.separate();
            return Ok(());
        }
        if self.last.as_ref().is_some_and(|old| s.follows(old)) {
            self.joined += 1;
        } else {
            self.separate();
            self.base = s.start.div_ceil(1000);
            self.pending = Some((self.base, 0, 0));
        }
        let (start, mut seen, mut bad) = self.pending.unwrap();
        for t in start..=s.end / 1000 {
            if let Some((a, b)) = s.slots.get(&t) {
                seen |= *a;
                bad |= *b
            }
            if t == s.end / 1000 {
                self.pending = Some((t, seen, bad));
                break;
            }
            self.close(t, seen, bad);
            seen = 0;
            bad = 0;
        }
        s.bids.clear();
        s.prices.clear();
        s.slots.clear();
        self.last = Some(s);
        self.files += 1;
        Ok(())
    }
    pub fn proposal(self,alpha_bp:u64,configs:u64)->R<V>{
        self.proposal_for_delays(alpha_bp,configs,4)
    }
    pub fn proposal_for_delays(mut self,alpha_bp:u64,configs:u64,delays:u64)->R<V>{
        if !(4..=5).contains(&delays){return Err("Sai số mức phản ứng")}
        self.separate();
        if !(1..10000).contains(&alpha_bp) || !(1..=10000).contains(&configs) {
            return Err("Kiểm tra mức sai số và số cấu hình");
        }
        let n = self.pairs[2];
        // Two-sided sign test: even unanimous non-tied blocks cannot pass
        // the first Holm bound before 2/2^k <= alpha / comparisons.
        let tests = configs * 4 * delays;
        let mut blocks = 6;
        while (1_u64 << blocks) * alpha_bp < 20000 * tests {
            blocks += 1
        }
        let floor = if n == 0 || self.possible == 0 || self.files < 2 {
            None
        } else {
            let block_sessions = 2_u64.max(((self.h + 1) * self.files).div_ceil(self.seconds));
            Some((blocks * block_sessions * self.possible).div_ceil(n))
        };
        let coverage = if n == 0 {
            None
        } else {
            Some((n * 1_000_000).div_ceil(self.possible))
        };
        Ok(
            json!({"method":"coverage-v1","horizon_s":self.h,"mask":self.mask,"files":self.files,
          "seconds":self.seconds,"joined":self.joined,"skipped":self.skipped,"possible":self.possible,
          "trade":(self.mask&1!=0).then_some(self.pairs[0]),"mid":(self.mask&2!=0).then_some(self.pairs[1]),
          "usable":n,"coverage_ppm":coverage,"alpha_bp":alpha_bp,"configurations":configs,
          "comparisons":tests,"min_blocks":blocks,"min_sessions":floor,"status":if floor.is_some(){"preview"}else{"insufficient"},
          "through":self.through,"eligible":false}),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn part(ms: u64, seq: u64) -> Segment {
        let mut s = Segment {
            start: ms,
            end: ms + 3000,
            mask: 3,
            tick: 1,
            usable: true,
            ..Default::default()
        };
        for n in 0..3 {
            for i in 0..2 {
                s.observe(ms + n * 1000, i, seq + n)
            }
        }
        s
    }
    #[test]
    fn require_id_continuity_in_every_enabled_stream() {
        for mode in 0..5 {
            let mut a = Survey::new(3, 5).unwrap();
            a.push(part(0, 1)).unwrap();
            let mut next = part(3000, 4);
            match mode {
                1 => next.first[1] = Some((3000, 5)),
                2 => a.separate(),
                3 => next.disrupt(3200, 1),
                4 => next.tick = 2,
                _ => {}
            }
            a.push(next).unwrap();
            let x = a.proposal(500, 1).unwrap();
            assert_eq!(x["usable"], u64::from(mode == 0));
            assert_eq!(!x["min_sessions"].is_null(), mode == 0);
        }
    }
    #[test]
    fn avoid_double_counting_and_clip_partial_seconds() {
        let mut a = Survey::new(3, 1).unwrap();
        a.push(part(500, 1)).unwrap();
        assert!(a.push(part(2000, 4)).is_err());
        a.push(part(3500, 4)).unwrap();
        let x = a.proposal(500, 1).unwrap();
        assert_eq!(x["possible"], 4);
        assert_eq!(x["usable"], 4);
        assert_eq!(x["min_blocks"], 10);
        assert_eq!(x["min_sessions"], 20);
    }
}
