//! Latest wholly closed UTC second only. Same widths and direction function
//! as the historical walk, with no current-second or repaired price input.
use super::registration::{classifications, Close, HISTORY};
use super::Engine;
use std::collections::VecDeque;

#[derive(Default)]
pub(in crate::market) struct Recent {
    next: u64,
    bits: u8,
    close: Close,
    counters: [u64; 5],
    window: VecDeque<Close>,
}

impl Recent {
    pub(in crate::market) fn advance(&mut self, e: &Engine, reset: bool) {
        let t = e.clock_ms / 1000;
        let after = [e.traded, e.tickers, e.updates, e.gap_count, e.resets];
        let before = std::mem::replace(&mut self.counters, after);
        if self.next == 0
            || reset
            || before[3..] != after[3..]
            || t > self.next + 1
            || t + 1 < self.next
        {
            self.next = e.clock_ms.div_ceil(1000);
            self.bits = 0;
            self.window.clear();
            self.close = Close::default();
        }
        if t < self.next {
            return;
        }
        if t > self.next {
            if self.bits & e.mask == e.mask {
                self.window.push_back(self.close);
                if self.window.len() > HISTORY + 1 {
                    self.window.pop_front();
                }
            } else {
                self.window.clear()
            }
            self.close = Close::default();
            self.bits = 0;
            self.next = t;
        }
        if e.traded > before[0] {
            self.close.last = e.trades.get(&e.last_trade).map(|v| v.1);
            self.bits |= 1;
        }
        if e.tickers > before[1] {
            self.close.quote = e.quote.map(|x| x.1);
            self.bits |= 2
        }
        if e.updates > before[2] {
            self.bits |= 4
        }
    }
    pub(in crate::market) fn values(&self, e: &Engine) -> Option<Vec<i64>> {
        if self.window.len() != HISTORY + 1
            || e.tick <= 0
            || e.bad != 0
            || e.mismatch != 0
            || e.clock_ms / 1000 != self.next
        {
            return None;
        }
        let mut result = vec![(self.next * 1000) as i64, e.tick];
        for i in 0..2 {
            if e.mask & (1 << i) == 0 {
                result.extend([0; 6])
            } else {
                result.extend(
                    classifications(&self.window, 0, 0, i == 1, e.tick)
                        .ok()?
                        .map(|pair| pair.0),
                )
            }
        }
        Some(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn wait_for_closed_seconds_and_clear_on_gaps() {
        let mut e = Engine {
            mask: 2,
            tick: 1,
            ..Default::default()
        };
        let mut recent = Recent::default();
        for i in 0..=9 {
            e.clock_ms = 100000 + i * 1000;
            let p = if i == 9 { 1 } else { 100 + i as i64 * 50 };
            e.quote = Some((i + 1, [p, 5, p + 1, 5]));
            e.tickers += 1;
            recent.advance(&e, false);
            if i < 9 {
                assert!(recent.values(&e).is_none())
            }
        }
        let signal = recent.values(&e).unwrap();
        assert_eq!(signal[0], 109000);
        assert_eq!(signal[9], 1);
        e.clock_ms += 1000;
        recent.advance(&e, false);
        assert_eq!(recent.values(&e).unwrap()[9], -1);
        e.clock_ms += 1000;
        recent.advance(&e, false);
        assert!(recent.values(&e).is_none());
    }
}
