//! Fixed within-run families for the offline demonstrations. A result is never a
//! decision to enable a model. Do not merge adjacent sessions across missing data.
use serde_json::{json, Value as V};

const BLOCKS: [usize; 3] = [1, 2, 4];
const MIN_DECISIVE: usize = 6;

// Exact two-sided binomial under the illustrative fair, independent sign null.
// Short samples use integer counts. Ties are tracked separately.
pub(crate) fn sign_probability(up: usize, down: usize) -> Option<f64> {
    let n = up + down;
    if n>24 {
        // Start at the largest term of the lower tail. Accumulate relative
        // terms downward so very long runs never overflow the integer PMF.
        let k=up.min(down);
        let mut log_mass=-(n as f64)*std::f64::consts::LN_2;
        for i in 1..=k {log_mass+=((n+1-i) as f64 / i as f64).ln()}
        let (mut tail,mut term)=(1.,1.);
        for j in (1..=k).rev(){term*=j as f64/(n+1-j) as f64;tail+=term;}
        return Some((2.*tail*log_mass.exp()).clamp(f64::MIN_POSITIVE,1.))
    }
    if n<MIN_DECISIVE {
        return None;
    }
    let mut ways = 1_u64;
    let mut lower = 1_u64;
    for k in 1..=up.min(down) {
        ways = ways * (n + 1 - k) as u64 / k as u64;
        lower += ways;
    }
    Some(((2 * lower) as f64 / (1_u64 << n) as f64).min(1.0))
}

pub(super) fn block_summary(deltas: &[Option<i64>], size: usize, finalized: bool) -> V {
    let (mut up, mut down, mut ties, mut missing) = (0, 0, 0, 0);
    for group in deltas.chunks_exact(size) {
        match group.iter().copied().sum::<Option<i64>>() {
            None => missing += 1,
            Some(0) => ties += 1,
            Some(x) if x > 0 => up += 1,
            _ => down += 1,
        }
    }
    let p = if finalized {
        sign_probability(up, down)
    } else {
        None
    };
    json!({"length":size,"up":up,"down":down,"ties":ties,"missing":missing,
        "tail":deltas.len()%size,"p":p,"holm":null})
}

fn summary(deltas: &[Option<i64>], finalized: bool, money: bool) -> V {
    let values: Vec<_> = deltas.iter().flatten().copied().collect();
    let total: i64 = values.iter().sum();
    let best = values.iter().max().copied();
    let worst = values.iter().min().copied();
    let mut result = json!({"available":values.len(),"scheduled":deltas.len(),
        "total":(!values.is_empty()).then_some(total),"best":best,"worst":worst,
        "without_best":best.filter(|_|values.len()>1).map(|b|total-b),
        "blocks":BLOCKS.map(|k|block_summary(deltas,k,finalized))});
    if money {
        result["intervals"] = json!(BLOCKS.map(|k| super::validation::cash_interval(deltas, k)));
    }
    result
}

// Use all predeclared slots. Unavailable tests keep their place in the family,
// equivalent to p=1 for adjustment, but remain absent in the report.
pub(crate) fn holm<T: Copy>(entries: &mut [(f64, T)], size: usize) {
    entries.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut running = 0.0_f64;
    for (rank, (p, _)) in entries.iter_mut().enumerate() {
        running = running.max((size - rank) as f64 * *p).min(1.0);
        *p = running;
    }
}
fn adjust(cases: &mut [V], keys: &[&str], finalized: bool, scope: &str) -> V {
    let size = cases.len() * keys.len() * BLOCKS.len();
    let mut entries = vec![];
    for (i, c) in cases.iter().enumerate() {
        for &key in keys {
            for j in 0..BLOCKS.len() {
                if let Some(p) = c["stability"][key]["blocks"][j]["p"].as_f64() {
                    entries.push((p, (i, key, j)))
                }
            }
        }
    }
    holm(&mut entries, size);
    for &(p, (i, key, j)) in &entries {
        cases[i]["stability"][key]["blocks"][j]["holm"] = json!(p);
    }
    json!({"method":"paired-sign-holm-v1","scope":scope,"size":size,"computed":entries.len(),
        "targets":keys,"lengths":BLOCKS,"min_decisive":MIN_DECISIVE,"finalized":finalized,
        "synthetic":true,"approved":false,"sealed_access":false,"winner":null})
}

pub(super) fn benchmark(cases: &mut [V]) -> V {
    let keys = ["cash", "standard", "personal", "control"];
    for c in cases.iter_mut() {
        for key in keys {
            let deltas: Vec<_> = c[key]["series"]
                .as_array()
                .unwrap()
                .iter()
                .map(|r| {
                    (r[0].as_i64()? > 0).then_some(())?;
                    Some(r[1].as_i64()? - r[2].as_i64()?)
                })
                .collect();
            c["stability"][key] = summary(&deltas, true, false);
        }
    }
    adjust(cases, &keys, true, "M4-main-minus-reference-cents")
}

pub(crate) fn books(cases: &mut [V], btc: bool, finalized: bool) -> V {
    // The fee stress test has a different cost model and stays descriptive only.
    let mut keys = vec![
        "early",
        "candidate",
        "adaptive",
        "reduced",
        "personal",
        "silent",
    ];
    if btc {
        keys.extend(["mid", "trade"])
    }
    for c in cases.iter_mut() {
        for &key in &keys {
            let deltas: Vec<_> = c["sessions"]
                .as_array()
                .unwrap()
                .iter()
                .map(|s| {
                    let a = &s["reset"]["accounts"];
                    if a[key]["status"] != "ok" || a["main"]["status"] != "ok" {
                        return None;
                    }
                    Some(a[key]["net"].as_i64()? - a["main"]["net"].as_i64()?)
                })
                .collect();
            c["stability"][key] = summary(&deltas, finalized, true);
        }
    }
    adjust(cases, &keys, finalized, "M5-reset-minus-B-1e-4")
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_sign_ties_and_missing_slots() {
        assert_eq!(sign_probability(6, 0), Some(0.03125));
        assert_eq!(sign_probability(7, 1), Some(18.0 / 256.0));
        assert_eq!(sign_probability(4, 4), Some(1.0));
        assert_eq!(sign_probability(5, 0), None);
        let d = [
            Some(4),
            Some(-4),
            None,
            Some(8),
            Some(-2),
            Some(-1),
            Some(1),
        ];
        let b = block_summary(&d, 2, true);
        assert_eq!(
            b,
            json!({"length":2,"up":0,"down":1,"ties":1,"missing":1,"tail":1,"p":null,"holm":null})
        );
    }
    #[test]
    fn holm_preserves_missing_tests_and_monotonicity() {
        let mut c = [
            json!({"stability":{"a":{"blocks":[{"p":0.014},{"p":0.01},{"p":0.013}]},
            "b":{"blocks":[{"p":0.01},{"p":null,"holm":null},{"p":0.9}]}}}),
        ];
        let f = adjust(&mut c, &["a", "b"], true, "test");
        assert_eq!(f["size"], 6);
        assert_eq!(f["computed"], 5);
        for x in c[0]["stability"]["a"]["blocks"].as_array().unwrap() {
            assert_eq!(x["holm"], 0.06);
        }
        assert_eq!(c[0]["stability"]["b"]["blocks"][0]["holm"], 0.06);
        assert_eq!(c[0]["stability"]["b"]["blocks"][1]["holm"], V::Null);
        assert_eq!(c[0]["stability"]["b"]["blocks"][2]["holm"], 1.0);
    }
    #[test]
    fn outlier_and_replay_cutoff() {
        let d = [Some(-1), Some(-1), Some(-1), Some(-1), Some(-1), Some(10)];
        let v = summary(&d, false, true);
        assert_eq!(v["total"], 5);
        assert_eq!(v["without_best"], -5);
        assert!(v["blocks"][0]["p"].is_null());
        assert!(!summary(&d, true, true)["blocks"][0]["p"].is_null());
        assert!(summary(&[None; 8], true, true)["total"].is_null());
        assert!(summary(&[Some(9)], true, true)["without_best"].is_null());
    }
    #[test]
    fn same_evidence_cannot_shrink_family_by_hiding_a_view() {
        let mut c = vec![json!({"sessions":[]}); 4];
        let f = books(&mut c, true, true);
        assert_eq!(f["size"], 96);
        assert_eq!(f["computed"], 0);
        assert!(c[0]["stability"].get("stress").is_none());
        assert_eq!(
            c[0]["stability"]["early"]["intervals"],
            json!([null, null, null])
        );
    }
}
