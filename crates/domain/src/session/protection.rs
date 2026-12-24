//! Account-local metrics reconstructed from the same ordered events as the wallet.
//! A position is counted once on its final close. Partial fills are not trades.
use crate::paper::Book;
use serde_json::{json, Value as V};

#[derive(Default)]
pub(super) struct Protection {
    threshold: Option<u64>,
    settled: i128,
    strict: u64,
    since_win: u64,
    longest: u64,
    wins: u64,
    losses: u64,
    flat: u64,
    daily: Option<u32>,
    session: bool,
    cancelled: u64,
    events: Vec<V>,
    curve: Vec<(u64, i128)>,
    below_since: Option<u64>,
    recovered_ms: u64,
}

impl Protection {
    pub(super) fn new(capital: u64, threshold: Option<u64>, start: u64) -> Self {
        Self {
            threshold,
            curve: vec![(start, capital.into())],
            settled: capital.into(),
            ..Self::default()
        }
    }
    fn warning(&self) -> bool {
        self.threshold.is_some_and(|n| self.strict >= n)
    }
    pub(super) fn closed(&mut self, book: &Book, at: u64, reason: &str) {
        // A wallet has one position and no deposits. Balance delta includes all
        // partial entry fees and the exit fee, even across a local midnight.
        let net = book.balance() - self.settled;
        self.settled = book.balance();
        let warned = self.warning();
        if net < 0 {
            self.losses += 1;
            self.strict += 1;
            self.since_win += 1;
            self.longest = self.longest.max(self.strict);
        } else {
            self.strict = 0;
            if net > 0 {
                self.wins += 1;
                self.since_win = 0;
            } else {
                self.flat += 1;
            }
        }
        self.events
            .push(json!({"at":at,"kind":"settled","reason":reason,"net":net,
            "strict":self.strict,"since_win":self.since_win}));
        if warned != self.warning() {
            self.events
                .push(json!({"at":at,"kind":if warned{"streak_end"}else{"streak"},
                "strict":self.strict,"threshold":self.threshold}));
        }
    }
    pub(super) fn observe(&mut self, book: &Book, at: u64, day: u32) {
        // Keep both changes at the same millisecond, including final exit fees.
        if self
            .curve
            .last()
            .is_none_or(|&(_, value)| value != book.equity())
        {
            self.curve.push((at, book.equity()));
        }
        if book.equity() < book.peak() {
            self.below_since.get_or_insert(at);
        } else if let Some(start) = self.below_since.take() {
            self.recovered_ms += at - start;
        }
        if self.daily.is_some_and(|d| d != day) {
            self.daily = None;
            self.events.push(json!({"at":at,"kind":"day_end","day":day,
                "locked":book.reduce_only()}));
        }
        let day_hit = book.daily_locked() && self.daily.is_none();
        let session_hit = book.session_locked() && !self.session;
        if day_hit {
            self.daily = Some(day)
        }
        self.session = book.session_locked();
        let cancelled = book.cancelled_steps() - self.cancelled;
        self.cancelled = book.cancelled_steps();
        if day_hit || session_hit || cancelled > 0 {
            self.events.push(json!({"at":at,"day":day,"kind":"limit","daily":day_hit,
                "session":session_hit,"cancelled":cancelled,"peak":book.peak(),"fall_ppm":book.fall_ppm()}));
        }
    }
    pub(super) fn summary(&self, book: &Book, at: u64) -> V {
        let underwater = self.recovered_ms + self.below_since.map_or(0, |start| at - start);
        json!({"strict":self.strict,"since_win":self.since_win,"longest":self.longest,
            "wins":self.wins,"losses":self.losses,"flat":self.flat,"warning":self.warning(),
            "day_locked":self.daily.is_some(),"session_locked":self.session,
            "peak":book.peak(),"fall_ppm":book.fall_ppm(),"max_fall_ppm":book.max_fall_ppm(),
            "cancelled":self.cancelled,"events":self.events,"curve":self.curve,"underwater_ms":underwater})
    }
}
