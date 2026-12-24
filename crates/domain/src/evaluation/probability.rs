//! Offline evaluation only. Never use a forecast for a different target definition.
use super::{Basis, Direction, HORIZONS_S};
use crate::Res;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Band {
    Fixed,
    Adaptive,
}

/// The immutable evaluation target, including the specific feed and lab rule version.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Target {
    pub symbol: String,
    pub source: String,
    pub session: String,
    pub basis: Basis,
    pub method: Band,
    pub rule: String,
    pub band_half_cents: u64,
    pub issued_ms: u64,
    pub horizon_s: u64,
}

#[derive(Debug)]
pub struct Forecast {
    target: Target,
    due_ms: u64,
    probabilities: [f64; 3],
}
#[derive(Debug, PartialEq)]
pub struct Score {
    pub brier: f64,
    /// A zero probability for the realized class gives infinite loss. No clipping.
    pub log_loss: f64,
}
#[derive(Debug, PartialEq)]
pub enum Assessment {
    Waiting,
    Missing,
    Scored(Score),
}

impl Forecast {
    /// Ordered probabilities are up, flat, down. Invalid inputs are never renormalized.
    pub fn new(target: Target, input_cutoff_ms: u64, probabilities: [f64; 3]) -> Res<Self> {
        if !HORIZONS_S.contains(&target.horizon_s)
            || input_cutoff_ms > target.issued_ms
            || [
                &target.symbol,
                &target.source,
                &target.session,
                &target.rule,
            ]
            .iter()
            .any(|s| s.trim().is_empty())
        {
            return Err("Sai phạm vi hoặc mốc chốt dữ liệu".into());
        }
        if probabilities
            .iter()
            .any(|p| !p.is_finite() || !(0.0..=1.0).contains(p))
            || (probabilities.iter().sum::<f64>() - 1.0).abs() > 1e-12
        {
            return Err("Ba xác suất không hợp lệ".into());
        }
        let due_ms = target
            .issued_ms
            .checked_add(target.horizon_s * 1000)
            .ok_or("Tràn thời gian")?;
        Ok(Self {
            target,
            due_ms,
            probabilities,
        })
    }
    pub fn assess(
        &self,
        scope: &Target,
        as_of_ms: u64,
        verified_ms: u64,
        truth: Option<Direction>,
    ) -> Res<Assessment> {
        if scope != &self.target {
            return Err("Không khớp phạm vi, thời hạn hoặc quy tắc chấm".into());
        }
        if as_of_ms < self.due_ms || verified_ms > as_of_ms {
            return Ok(Assessment::Waiting);
        }
        if verified_ms < self.due_ms {
            return Err("Xác nhận trước khi đến hạn".into());
        }
        let index = match truth {
            Some(Direction::Up) => 0,
            Some(Direction::Flat) => 1,
            Some(Direction::Down) => 2,
            None => return Ok(Assessment::Missing),
        };
        let brier = self
            .probabilities
            .iter()
            .enumerate()
            .map(|(i, p)| (p - f64::from(i == index)).powi(2))
            .sum();
        Ok(Assessment::Scored(Score {
            brier,
            log_loss: -self.probabilities[index].ln(),
        }))
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Comparison {
    Agreement(Direction),
    Conflict { mid: Direction, trade: Direction },
    Tied,
}

impl Forecast {
    pub fn leading(&self) -> Option<Direction> {
        let [u, f, d] = self.probabilities;
        if u > f && u > d {
            Some(Direction::Up)
        } else if f > u && f > d {
            Some(Direction::Flat)
        } else if d > u && d > f {
            Some(Direction::Down)
        } else {
            None
        }
    }

    /// Compare the issued distributions, never the two realized price labels.
    pub fn compare(mid: &Self, trade: &Self) -> Res<Comparison> {
        let mut expected = mid.target.clone();
        expected.basis = Basis::Trade;
        if expected.method == Band::Adaptive {
            // The same rule is allowed to produce basis-specific widths.
            expected.band_half_cents = trade.target.band_half_cents;
        }
        if mid.target.basis != Basis::Mid || trade.target != expected {
            return Err("Hai dự báo không cùng phạm vi chấm.".into());
        }
        Ok(match (mid.leading(), trade.leading()) {
            (Some(a), Some(b)) if a == b => Comparison::Agreement(a),
            (Some(a), Some(b)) => Comparison::Conflict { mid: a, trade: b },
            _ => Comparison::Tied,
        })
    }
}

pub mod calibration;
