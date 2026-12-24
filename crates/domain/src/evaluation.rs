//! M4 research only. Price basis, age and neutral band must be supplied by the experiment.
//! Prices are in half cents so a mid between two adjacent cents is exact.
pub mod benchmark;
pub mod confirmation;
pub mod eligibility;
pub mod horizons;
pub mod labels;
pub mod path;
pub mod probability;
pub mod research;
pub mod shadow;
pub(crate) mod stability;
mod validation;
pub mod walk_forward;
use crate::{market_mask, Tape};
use serde_json::Value;

pub const HORIZONS_S: [u64; 17] = [
    1, 3, 5, 10, 15, 30, 60, 180, 300, 900, 1800, 3600, 14400, 43200, 86400, 259200, 604800,
];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Basis {
    Mid,
    Trade,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Direction {
    Down,
    Flat,
    Up,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Missing {
    Channel,
    Start,
    Target,
    Closed,
    Invalid,
    Stale,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Observation {
    pub id: String,
    pub event_ms: u64,
    pub known_ms: u64,
    pub price: u64,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Outcome {
    Pending,
    Unscored(Missing),
    Observed {
        end: Observation,
        direction: Direction,
        change: i128,
    },
}

/// The issue-time reference is frozen. A delayed tick cannot revise the original input.
pub struct Trial<'a> {
    tape: &'a Tape,
    issue: u64,
    target: u64,
    basis: Basis,
    max_age: u64,
    band: u64,
    start: Observation,
}

fn price(row: &Value, basis: Basis, m3: bool) -> Option<u64> {
    let value = match basis {
        Basis::Trade => row["a"].as_u64()?.checked_mul(2)?,
        Basis::Mid => {
            let (bid, ask) = if m3 {
                (&row["market"]["bid"], &row["market"]["ask"])
            } else {
                (&row["a"], &row["b"])
            };
            let (bid, ask) = (bid.as_u64()?, ask.as_u64()?);
            if bid == 0 || ask < bid {
                return None;
            }
            bid.checked_add(ask)?
        }
    };
    (value > 0).then_some(value)
}

fn observation(
    tape: &Tape,
    basis: Basis,
    at: u64,
    as_of: u64,
    max_age: u64,
    missing: Missing,
) -> Result<Observation, Missing> {
    let m = market_mask(&tape.id);
    let supported = match basis {
        Basis::Mid => matches!(tape.id.as_str(), "Q" | "L") || m.is_some_and(|v| v & 2 != 0),
        Basis::Trade => tape.id == "T" || m.is_some_and(|v| v & 1 != 0),
    };
    if !supported {
        return Err(Missing::Channel);
    }
    if at > tape.duration {
        return Err(missing);
    }
    let row = tape
        .events
        .iter()
        .filter(|r| {
            r["known"].as_u64().is_some_and(|n| n <= as_of)
                && r["event"].as_u64().is_some_and(|n| n <= at)
        })
        .max_by_key(|r| (r["event"].as_u64(), r["seq"].as_u64()))
        .ok_or(missing)?;
    let event_ms = row["event"].as_u64().ok_or(Missing::Invalid)?;
    if at - event_ms > max_age {
        return Err(Missing::Stale);
    }
    Ok(Observation {
        id: row["id"].as_str().ok_or(Missing::Invalid)?.into(),
        event_ms,
        known_ms: row["known"].as_u64().ok_or(Missing::Invalid)?,
        price: price(row, basis, m.is_some()).ok_or(Missing::Invalid)?,
    })
}
impl<'a> Trial<'a> {
    pub fn issue(
        tape: &'a Tape,
        issue_ms: u64,
        horizon_s: u64,
        basis: Basis,
        max_age_ms: u64,
        band_half_cents: u64,
    ) -> Result<Self, Missing> {
        if !HORIZONS_S.contains(&horizon_s) {
            return Err(Missing::Invalid);
        }
        let target = issue_ms
            .checked_add(horizon_s * 1000)
            .ok_or(Missing::Invalid)?;
        let start = observation(tape, basis, issue_ms, issue_ms, max_age_ms, Missing::Start)?;
        Ok(Self {
            tape,
            issue: issue_ms,
            target,
            basis,
            max_age: max_age_ms,
            band: band_half_cents,
            start,
        })
    }
    pub fn target_ms(&self) -> u64 {
        self.target
    }
    pub fn start(&self) -> &Observation {
        &self.start
    }

    /// The caller supplies the known completeness frontier for the selected channel.
    /// A closed market is never represented by a carried-forward price.
    pub fn evaluate(&self, as_of: u64, complete_through: u64, market_open: bool) -> Outcome {
        if as_of < self.target {
            return Outcome::Pending;
        }
        if !market_open {
            return Outcome::Unscored(Missing::Closed);
        }
        if complete_through < self.target {
            return Outcome::Pending;
        }
        let end = match observation(
            self.tape,
            self.basis,
            self.target,
            as_of,
            self.max_age,
            Missing::Target,
        ) {
            Err(reason) => return Outcome::Unscored(reason),
            Ok(end) if end.event_ms <= self.issue => return Outcome::Unscored(Missing::Target),
            Ok(end) => end,
        };
        let change = i128::from(end.price) - i128::from(self.start.price);
        let direction = classify(change, self.band);
        Outcome::Observed {
            end,
            direction,
            change,
        }
    }
}

fn classify(change: i128, band: u64) -> Direction {
    if change > i128::from(band) {
        Direction::Up
    } else if change < -i128::from(band) {
        Direction::Down
    } else {
        Direction::Flat
    }
}
