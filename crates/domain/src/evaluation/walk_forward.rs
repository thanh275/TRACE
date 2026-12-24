//! Time-based partitions for offline validation (53C). No prices, features or
//! outcomes are exposed here. Callers provide pre-registered event group IDs.
use crate::Res;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug)]
pub struct Observation {
    pub id: u64,
    /// Entire related events (versions, horizons, instruments) stay together.
    pub group: u64,
    pub issue_ms: u64,
    pub inputs_ready_ms: u64,
    pub target_ms: u64,
    /// Unknown labels are never used for fitting or scoring.
    pub verified_ms: Option<u64>,
}

#[derive(Debug, Default, PartialEq)]
pub struct Fold {
    pub start_ms: u64,
    pub end_ms: u64,
    pub train: Vec<u64>,
    pub score: Vec<u64>,
    pub purged: Vec<u64>,
}

#[derive(Default)]
struct Span {
    ids: Vec<u64>,
    start: Option<u64>,
    end: u64,
    incomplete: bool,
}

/// Expanding history and disjoint validation windows, all half-open. A label
/// first available exactly at a boundary cannot enter the earlier partition.
/// The held-out tail is inaccessible via this function.
pub fn partition(rows: &[Observation], boundaries: &[u64], sealed_from: u64) -> Res<Vec<Fold>> {
    if boundaries.len() < 2
        || boundaries.windows(2).any(|w| w[0] >= w[1])
        || boundaries.last().is_some_and(|end| *end > sealed_from)
    {
        return Err("Các mốc kiểm tra sai thứ tự hoặc chạm phần đã khóa.".into());
    }
    let mut seen = BTreeSet::new();
    let mut groups = BTreeMap::<u64, Span>::new();
    for r in rows {
        if !seen.insert(r.id)
            || r.inputs_ready_ms > r.issue_ms
            || r.target_ms <= r.issue_ms
            || r.verified_ms.is_some_and(|at| at < r.target_ms)
        {
            return Err("ID trùng hoặc thứ tự thời gian không hợp lệ.".into());
        }
        let g = groups.entry(r.group).or_default();
        g.ids.push(r.id);
        g.start = Some(g.start.map_or(r.issue_ms, |t| t.min(r.issue_ms)));
        g.incomplete |= r.verified_ms.is_none();
        g.end = g.end.max(r.verified_ms.unwrap_or(r.target_ms));
    }
    let mut folds = vec![];
    for w in boundaries.windows(2) {
        let mut f = Fold {
            start_ms: w[0],
            end_ms: w[1],
            ..Fold::default()
        };
        for g in groups.values() {
            let start = g.start.expect("group created from an observation");
            if start >= f.end_ms {
                continue;
            }
            if g.incomplete || g.end >= f.end_ms || (start < f.start_ms && g.end >= f.start_ms) {
                // Avoid returning identifiers from the sealed tail even for a
                // group spanning a boundary. Only development IDs are listed.
                continue;
            }
            if start < f.start_ms {
                f.train.extend_from_slice(&g.ids)
            } else {
                f.score.extend_from_slice(&g.ids)
            }
        }
        let retained: BTreeSet<_> = f.train.iter().chain(&f.score).copied().collect();
        f.purged = rows
            .iter()
            .filter(|r| r.issue_ms < f.end_ms && !retained.contains(&r.id))
            .map(|r| r.id)
            .collect();
        f.train.sort_unstable();
        f.score.sort_unstable();
        f.purged.sort_unstable();
        folds.push(f);
    }
    Ok(folds)
}
