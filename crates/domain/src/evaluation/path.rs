//! Path diagnostics for individual, ordered M3 observations. No trade execution.
//! Positive excursions below are magnitudes, measured in half cents from the frozen start.
use super::{price, Missing, Observation, Outcome, Trial};
use crate::market_mask;

#[derive(Debug, PartialEq, Eq)]
pub enum ResultPath {
    Pending,
    Incomplete(Missing),
    Gap,
    InvalidOrder,
    Complete(Box<Path>),
}

#[derive(Debug, PartialEq, Eq)]
pub struct Path {
    pub peak: Observation,
    pub trough: Observation,
    pub up: u64,
    pub down: u64,
    pub first_upper: Option<Observation>,
    pub first_lower: Option<Observation>,
    pub samples: u64,
    pub points: Vec<Observation>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum First {
    Upper,
    Lower,
    Neither,
}
impl Path {
    pub fn first(&self) -> First {
        match (&self.first_upper, &self.first_lower) {
            (None, None) => First::Neither,
            (Some(_), None) => First::Upper,
            (None, Some(_)) => First::Lower,
            (Some(a), Some(b)) if a.event_ms < b.event_ms => First::Upper,
            _ => First::Lower,
        }
    }
    // A downward move is adverse for the long reference and favorable for the short.
    pub fn long_mfe_mae(&self) -> (u64, u64) {
        (self.up, self.down)
    }
    pub fn short_mfe_mae(&self) -> (u64, u64) {
        (self.down, self.up)
    }
}

impl Trial<'_> {
    /// Barriers are supplied independently of the direction band. Exact touches count.
    /// The 250 ms cadence is a guarantee of the M3 test tape only.
    pub fn sample_path(&self, as_of: u64, upper: u64, lower: u64) -> ResultPath {
        if self.tape.source != "SIM_M3"
            || market_mask(&self.tape.id).is_none()
            || !self.issue.is_multiple_of(250)
            || upper == 0
            || lower == 0
        {
            return ResultPath::Incomplete(Missing::Invalid);
        }
        let cutoff = self.target.min(as_of);
        let end = match self.evaluate(cutoff, cutoff, true) {
            Outcome::Pending => return ResultPath::Pending,
            Outcome::Unscored(m) => return ResultPath::Incomplete(m),
            Outcome::Observed { end, .. } => end,
        };
        if self.start.known_ms != self.issue {
            return ResultPath::Gap;
        }
        let mut path = Path {
            peak: self.start.clone(),
            trough: self.start.clone(),
            up: 0,
            down: 0,
            first_upper: None,
            first_lower: None,
            samples: 0,
            points: Vec::new(),
        };
        let mut last = self.issue;
        for row in &self.tape.events {
            let Some(known_ms) = row["known"].as_u64() else {
                continue;
            };
            if known_ms <= self.issue || known_ms > cutoff {
                continue;
            }
            let Some(event_ms) = row["event"].as_u64() else {
                return ResultPath::InvalidOrder;
            };
            if event_ms <= last || event_ms > known_ms {
                return ResultPath::InvalidOrder;
            }
            if known_ms != self.issue + (path.samples + 1) * 250 {
                return ResultPath::Gap;
            }
            let (Some(id), Some(p)) = (row["id"].as_str(), price(row, self.basis, true)) else {
                return ResultPath::Incomplete(Missing::Invalid);
            };
            let point = Observation {
                id: id.to_owned(),
                price: p,
                known_ms,
                event_ms,
            };
            let up = p.saturating_sub(self.start.price);
            let down = self.start.price.saturating_sub(p);
            if up > path.up {
                path.up = up;
                path.peak = point.clone();
            }
            if down > path.down {
                path.down = down;
                path.trough = point.clone();
            }
            if up >= upper && path.first_upper.is_none() {
                path.first_upper = Some(point.clone());
            }
            if down >= lower && path.first_lower.is_none() {
                path.first_lower = Some(point.clone());
            }
            path.points.push(point);
            path.samples += 1;
            last = event_ms;
        }
        if self.issue + path.samples * 250 != self.target || last != end.event_ms {
            return ResultPath::Gap;
        }
        ResultPath::Complete(Box::new(path))
    }
}
