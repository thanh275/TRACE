//! Offline evaluation of a fixed schedule. No model selection or live data.
use super::walk_forward::{partition, Observation};
use crate::Res;
use serde_json::{json, Value as V};

pub(super) const SESSION: u64 = 7_200_000;
const FIRST: u64 = 4;
pub(super) const SEALED: u64 = 28;
const N: usize = (SEALED - FIRST) as usize;
const REPEATS: usize = 2000;
pub(super) const TARGETS: [u64; 3] = [5, 300, 3600];

pub(super) fn clock(day: u64, i: u64) -> u64 {
    day * SESSION + 30_000 + i * 180_000
}
fn schedule() -> Vec<Observation> {
    // The final four sessions are excluded from exploratory scoring. Entire opportunities
    // (including their longest label) remain on the same side of each split.
    (0..SEALED)
        .flat_map(|day| {
            (0..12).map(move |i| {
                let id = day * 12 + i;
                let issue = clock(day, i);
                let due = issue + 3_600_000;
                Observation {
                    id,
                    group: id,
                    issue_ms: issue,
                    inputs_ready_ms: issue,
                    target_ms: due,
                    verified_ms: ((i + day) % 12 != 4).then_some(due + 250),
                }
            })
        })
        .collect()
}

// Synthetic mid in cents relative to an arbitrary origin. Deterministic
// volatility and direction changes between sessions.
pub(super) fn quote(day: u64, ms: u64) -> i64 {
    let d = day as i64;
    let t = ((ms % SESSION) / 250) as i64;
    let x = (t + 137 * d) % 1200;
    let wave = x.min(1200 - x) - 300;
    wave * (1 + d % 3) / 3 + (t * (d % 5 - 2)) / 120 + ((t * 17 + d * 11) % 37)
}

#[derive(Clone, Copy, Default)]
struct Pair {
    count: i64,
    main: i64,
    other: i64,
}
impl Pair {
    fn add(&mut self, m: i64, b: i64) {
        self.count += 1;
        self.main += m;
        self.other += b
    }
    fn delta(self) -> i64 {
        self.main - self.other
    }
}

// Ratio of sums rather than mean of session means. Resample paired contiguous
// blocks with wrap-around. Keep the same draws for all scenarios and contrasts.
pub(super) fn cash_interval(deltas: &[Option<i64>], block: usize) -> V {
    let pairs: Vec<_> = deltas
        .iter()
        .map(|v| Pair {
            main: v.unwrap_or(0),
            other: 0,
            count: i64::from(v.is_some()),
        })
        .collect();
    interval(&pairs, block, 1.0)
}
fn interval(values: &[Pair], block: usize, scale: f64) -> V {
    let n = values.len();
    let valid = values.iter().filter(|s| s.count > 0).count();
    if valid < block * 6 {
        return V::Null;
    }
    let mut seed = 712_367_u64;
    let mut estimates = Vec::with_capacity(REPEATS);
    for _ in 0..REPEATS {
        let (mut sum, mut count) = (0, 0);
        for _ in 0..n / block {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223) & 0xffff_ffff;
            let start = ((seed * n as u64) >> 32) as usize;
            for off in 0..block {
                let p = values[(start + off) % n];
                sum += p.delta();
                count += p.count;
            }
        }
        if count > 0 {
            estimates.push((sum as f64 * scale / count as f64).round() as i64);
        }
    }
    if estimates.len() != REPEATS {
        return V::Null;
    }
    estimates.sort_unstable();
    json!([estimates[49], estimates[1949]])
}
fn summarize(data: &[Pair; N]) -> V {
    let n: i64 = data.iter().map(|p| p.count).sum();
    let main: i64 = data.iter().map(|p| p.main).sum();
    let other: i64 = data.iter().map(|p| p.other).sum();
    let valid = data.iter().filter(|p| p.count > 0).count();
    let wins = data.iter().filter(|p| p.delta() > 0).count();
    let series: Vec<_> = data.iter().map(|p| [p.count, p.main, p.other]).collect();
    json!({"count":n,"main_cents":main,"other_cents":other,"sessions":valid,"positive_sessions":wins,
        "blocks":([1,2,4].map(|len|interval(data,len,1000.0))),"series":series})
}

pub(super) fn net(day: u64, i: u64, delay: u64, stress: bool, h: u64) -> Option<i64> {
    let issue = clock(day, i);
    let entry = issue + 250 + delay * 1000;
    let cost = if stress { 20 } else { 6 };
    let end = issue + h * 1000;
    (entry < end && end < (day + 1) * SESSION).then(|| quote(day, end) - quote(day, entry) - cost)
}

fn measure(ids: &[u64], delay: u64, stress: bool, standard: u64, personal: Option<u64>) -> V {
    let mut data = [[Pair::default(); N]; 4];
    let mut expired = 0;
    let mut unset = 0;
    let mut outside = 0;
    let mut silent = 0;
    for &id in ids {
        let (day, i) = (id / 12, id % 12);
        let j = (day - FIRST) as usize;
        let issue = clock(day, i);
        let entry = issue + 250 + delay * 1000;
        let fill = |h| net(day, i, delay, stress, h);
        let quiet = (day + i).is_multiple_of(4);
        if quiet {
            silent += 1;
        }
        let chosen = if quiet {
            personal
        } else {
            Some(TARGETS[((day + i) % 3) as usize])
        };
        let Some(h) = chosen else {
            unset += 1;
            continue;
        };
        let Some(main) = fill(h) else {
            if issue + h * 1000 <= entry {
                expired += 1
            } else {
                outside += 1
            }
            continue;
        };
        for (k, other) in [
            Some(0),
            fill(standard),
            personal.and_then(fill),
            Some(if quiet { 0 } else { main }),
        ]
        .into_iter()
        .enumerate()
        {
            if let Some(b) = other {
                data[k][j].add(main, b)
            }
        }
    }
    json!({"delay_s":delay,"stress":stress,"cost_cents":if stress{20}else{6},
    "scheduled":N*12,"missing":N*12-ids.len(),"silent":silent,"expired":expired,"unset":unset,"outside":outside,
    "cash":summarize(&data[0]),"standard":summarize(&data[1]),"personal":summarize(&data[2]),"control":summarize(&data[3])})
}

pub(super) fn run(standard: u64, personal: Option<u64>) -> Res<V> {
    let ends: Vec<_> = (FIRST..=SEALED).step_by(4).map(|d| d * SESSION).collect();
    let rows = schedule();
    let folds = partition(&rows, &ends, SEALED * SESSION)?;
    let mut ids = Vec::new();
    let mut splits = vec![];
    for f in folds {
        splits.push(json!({"first":f.start_ms/SESSION+1,"last":f.end_ms/SESSION,
           "past":f.train.len(),"score":f.score.len(),"excluded_to_date":f.purged.len()}));
        ids.extend(f.score);
    }
    let mut cases = vec![];
    for delay in [1, 3, 5, 10] {
        for stress in [false, true] {
            cases.push(measure(&ids, delay, stress, standard, personal))
        }
    }
    let family = super::stability::benchmark(&mut cases);
    Ok(
        json!({"version":"sessions-v1","family":family,"simulated":true,"warmup":FIRST,"evaluated":N,"sealed":4,
      "sealed_access":false,"session_s":SESSION/1000,"repeats":REPEATS,"block_lengths":[1,2,4],
      "interval_unit":"micro_R","splits":splits,"cases":cases,"approved":false}),
    )
}
