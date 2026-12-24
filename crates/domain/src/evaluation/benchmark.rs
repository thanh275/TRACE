//! Offline selection-policy exercise. All prices and signals are synthetic.
//! The generator is indexed by elapsed time so replay never needs a wall-clock wait.
use super::HORIZONS_S;
use crate::Res;
use serde_json::{json, Value as V};

const LENGTH: u64 = 7200;
const DISPLAY_MS: u64 = 250;
const RISK_CENTS: i64 = 1000;
const FEE_CENTS: i64 = 1;
const HALF_SPREAD: i64 = 2;
const DELAYS: [u64; 4] = [1, 3, 5, 10];
// A zero is a deliberate silence. Index 4 instead simulates missing inputs.
const SIGNALS: [u64; 12] = [5, 300, 0, 3600, 0, 5, 0, 300, 900, 0, 5, 3600];

fn mid(base: i64, ms: u64) -> i64 {
    let t = (ms / 250) as i64;
    base + 200 - (t % 800 - 400).abs() + (t * 17 % 29) + (t / 120) % 37
}

fn outcome(base: i64, issue: u64, entry: u64, h: Option<u64>) -> V {
    let Some(h) = h else {
        return json!({"state":"unset"});
    };
    let due = issue + h * 1000;
    let mut out = json!({"horizon_s":h,"target_ms":due});
    let state = if entry >= due {
        "expired"
    } else if due > LENGTH * 1000 {
        "outside"
    } else {
        let ask = mid(base, entry) + HALF_SPREAD;
        let bid = mid(base, due) - HALF_SPREAD;
        out["ask_cents"] = json!(ask);
        out["bid_cents"] = json!(bid);
        out["net_cents"] = json!(bid - ask - 2 * FEE_CENTS);
        "scored"
    };
    out["state"] = json!(state);
    out
}

fn event(base: i64, i: usize, delay: u64, standard: u64, personal: Option<u64>) -> V {
    let issue = (30 + 180 * i as u64) * 1000;
    let display = issue + DISPLAY_MS;
    let entry = display + delay * 1000;
    let signal = SIGNALS[i];
    let missing = i == 4;
    let absent = json!({"state":"missing"});
    let evaluate = |h| {
        if missing {
            absent.clone()
        } else {
            outcome(base, issue, entry, h)
        }
    };
    let user = evaluate(personal);
    let main = if signal == 0 {
        user.clone()
    } else {
        evaluate(Some(signal))
    };
    let control = if !missing && signal == 0 {
        json!({"state":"idle","net_cents":0})
    } else {
        main.clone()
    };
    json!({"issue_ms":issue,"display_ms":display,"reaction_ms":entry,
        "decision":if missing {"missing"} else if signal==0 {"silent"} else {"suggested"},
        "suggestion_s":(signal>0).then_some(signal),
        "standard":evaluate(Some(standard)),"personal":user,"main":main,"control":control})
}

// Keep identical opportunities in each comparison. Never impute zero for missing data.
fn paired(rows: &[V], fields: &[&str]) -> V {
    let mut totals = vec![0i64; fields.len()];
    let mut ids = vec![];
    for r in rows {
        if fields.iter().all(|k| r[k]["net_cents"].is_i64()) {
            for (n, k) in fields.iter().enumerate() {
                totals[n] += r[k]["net_cents"].as_i64().unwrap();
            }
            ids.push(r["issue_ms"].clone());
        }
    }
    let mut result = json!({"count":ids.len(),"issues_ms":ids});
    for (k, sum) in fields.iter().zip(totals) {
        result[k] = if ids.is_empty() { V::Null } else { json!(sum) };
    }
    result
}

fn scenario(base: i64, standard: u64, personal: Option<u64>, delay: u64) -> V {
    let rows: Vec<_> = (0..SIGNALS.len())
        .map(|i| event(base, i, delay, standard, personal))
        .collect();
    let joint = paired(&rows, &["standard", "personal", "main", "control"]);
    let status = match (
        joint["standard"].as_i64(),
        joint["personal"].as_i64(),
        joint["main"].as_i64(),
    ) {
        (Some(s), Some(p), Some(m)) if m > s && m <= p => "above_standard_only",
        (Some(_), Some(_), Some(_)) => "sample_only",
        _ => "incomplete",
    };
    let states = |state: &str| rows.iter().filter(|r| r["main"]["state"] == state).count();
    json!({"delay_s":delay,"joint":joint,"status":status,
        "vs_standard":paired(&rows,&["standard","main"]),
        "vs_personal":paired(&rows,&["personal","main"]),
        "vs_control":paired(&rows,&["control","main"]),
        "expired":states("expired"),"missing":states("missing"),"outside":states("outside"),
        "unset":states("unset"),"scored":states("scored"),"rows":rows})
}

pub fn simulate(symbol: &str, standard: u64, personal: Option<u64>) -> Res<V> {
    if !HORIZONS_S.contains(&standard) || personal.is_some_and(|h| !HORIZONS_S.contains(&h)) {
        return Err("Thời hạn không hợp lệ".into());
    }
    let base = match symbol {
        "BTCUSDT" => 6_400_000,
        "XAUUSD" => 300_000,
        _ => return Err("Ngoài phạm vi mô phỏng".into()),
    };
    let cases = DELAYS.map(|delay| scenario(base, standard, personal, delay));
    let partial: Vec<_> = cases
        .iter()
        .filter(|d| d["status"] == "above_standard_only")
        .map(|d| d["delay_s"].clone())
        .collect();
    Ok(
        json!({"version":"benchmark-demo-1","symbol":symbol,"simulated":true,
      "validation":super::validation::run(standard,personal)?,
      "duration_s":LENGTH,"standard_s":standard,"personal_s":personal,
      "display_lag_ms":DISPLAY_MS,"half_spread_cents":HALF_SPREAD,"fee_per_side_cents":FEE_CENTS,
      "risk_cents":RISK_CENTS,"partial_delays_s":partial,"notify":false,"cases":cases}),
    )
}
