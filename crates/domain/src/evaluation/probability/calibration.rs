//! Per-class reliability at exact probabilities used in the offline scenarios.
//! Count overlapping windows separately from covered wall time. No inference of independence.
use super::{Assessment, Band, Direction, Forecast, Target};
use crate::Res;
use std::collections::BTreeMap;

#[derive(Default, Debug, PartialEq)]
pub struct Counts {
    pub observations: u64,
    pub occurred: u64,
}

#[derive(Default, Debug)]
pub struct Coverage {
    pub waiting: u64,
    pub missing: u64,
    pub scored: u64,
    pub covered_ms: u64,
    pub non_overlapping: u64,
}

#[derive(Default, Debug)]
pub struct Calibration {
    last: Option<Target>,
    covered_until: u64,
    selected_until: u64,
    // Key is the exact probability's bit representation. Normalize signed zeros.
    classes: [BTreeMap<u64, Counts>; 3],
    coverage: Coverage,
    as_of_ms: u64,
}

fn index(direction: Direction) -> usize {
    match direction {
        Direction::Up => 0,
        Direction::Flat => 1,
        Direction::Down => 2,
    }
}

impl Calibration {
    pub fn at(as_of_ms: u64) -> Self {
        Self {
            as_of_ms,
            ..Self::default()
        }
    }
    pub fn coverage(&self) -> &Coverage {
        &self.coverage
    }
    pub fn counts(&self, class: Direction, p: f64) -> Option<&Counts> {
        if !(0.0..=1.0).contains(&p) {
            return None;
        }
        self.classes[index(class)].get(&p.abs().to_bits())
    }
    pub fn levels(&self, class: Direction) -> impl Iterator<Item = (f64, &Counts)> {
        self.classes[index(class)]
            .iter()
            .map(|(p, n)| (f64::from_bits(*p), n))
    }
    /// Rebuild for each cursor position, in strict issue order and one evaluation scope.
    pub fn observe(
        &mut self,
        forecast: &Forecast,
        scope: &Target,
        verified_ms: u64,
        truth: Option<Direction>,
    ) -> Res<Assessment> {
        let start = scope.issued_ms;
        if start > self.as_of_ms {
            return Err("Mốc phát còn ở tương lai.".into());
        }
        if let Some(last) = &self.last {
            let mut expected = last.clone();
            expected.issued_ms = start;
            if expected.method == Band::Adaptive {
                expected.band_half_cents = scope.band_half_cents;
            }
            if last.issued_ms >= start || &expected != scope {
                return Err("Mốc trùng, đảo thứ tự hoặc khác phạm vi.".into());
            }
        }
        let result = forecast.assess(scope, self.as_of_ms, verified_ms, truth)?;
        match &result {
            Assessment::Waiting => self.coverage.waiting += 1,
            Assessment::Missing => self.coverage.missing += 1,
            Assessment::Scored(_) => {
                let actual = index(truth.ok_or("Thiếu nhãn đã chấm.")?);
                self.coverage.scored += 1;
                // Fixed horizon, increasing end times, half-open windows [start,end).
                self.coverage.covered_ms += forecast.due_ms - start.max(self.covered_until);
                self.covered_until = forecast.due_ms;
                if start >= self.selected_until {
                    self.coverage.non_overlapping += 1;
                    self.selected_until = forecast.due_ms;
                }
                for (i, p) in forecast.probabilities.iter().enumerate() {
                    let bin = self.classes[i].entry(p.abs().to_bits()).or_default();
                    bin.observations += 1;
                    bin.occurred += u64::from(i == actual);
                }
            }
        }
        self.last = Some(scope.clone());
        Ok(result)
    }
}
