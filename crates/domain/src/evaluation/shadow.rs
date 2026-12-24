//! Deterministic shadow baselines. No provider calls and no execution privileges.
use super::{
    classify,
    labels::{name, reason, FIXED, STEP_MS},
    observation, Basis, Direction, Missing, Tape,
};
use serde_json::{json, Value as V};

fn predict(t: &Tape, basis: Basis, ms: u64) -> V {
    let point = |at| observation(t, basis, at, at, STEP_MS, Missing::Start);
    let (old, start) = match (point(ms - 1000), point(ms)) {
        (Ok(a), Ok(b)) if a.event_ms < b.event_ms => (a, b),
        (Err(e), _) | (_, Err(e)) => return json!({"missing":reason(e)}),
        _ => return json!({"missing":"history"}),
    };
    let trend = classify(i128::from(start.price) - i128::from(old.price), FIXED);
    let contrary = match trend {
        Direction::Up => Direction::Down,
        Direction::Down => Direction::Up,
        Direction::Flat => Direction::Flat,
    };
    json!({"start":start.price,"input":start.id,"known_ms":start.known_ms,
        "prior":old.price,"prior_input":old.id,"prior_known_ms":old.known_ms,
        "directions":["flat",name(trend),name(contrary)]})
}

pub fn issue(t: &Tape, ms: u64, h: u64) -> V {
    json!({"issued_ms":ms,"due_ms":ms+h*1000,"mid":predict(t,Basis::Mid,ms),"trade":predict(t,Basis::Trade,ms)})
}

// Settlement reads only frozen forecasts and a quote known at the target time.
pub fn settle(t: &Tape, entry: &V) -> V {
    let due = entry["due_ms"].as_u64().unwrap();
    let mut both = json!({});
    for (side, basis) in [("mid", Basis::Mid), ("trade", Basis::Trade)] {
        let Some(start) = entry[side]["start"].as_u64() else {
            continue;
        };
        both[side] = match observation(t, basis, due, due, STEP_MS, Missing::Target) {
            Ok(end) if end.event_ms > entry["issued_ms"].as_u64().unwrap() => {
                let diff = i128::from(end.price) - i128::from(start);
                let label = name(classify(diff, FIXED));
                let hits: Vec<_> = entry[side]["directions"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|v| v == label)
                    .collect();
                json!({"end":end.price,"input":end.id,"known_ms":end.known_ms,"actual":label,"hits":hits})
            }
            Err(e) => json!({"missing":reason(e)}),
            _ => json!({"missing":"target"}),
        };
    }
    both
}

pub fn summary(rows: &[V]) -> V {
    let mut result = json!({});
    for basis in ["mid", "trade"] {
        let (mut n, mut missing, mut waiting, mut hits) = (0, 0, 0, [0; 3]);
        let mut classes = [[0u64; 4]; 3];
        for row in rows {
            let score = &row["score"][basis];
            if let Some(values) = score["hits"].as_array() {
                n += 1;
                let idx = match score["actual"].as_str() {
                    Some("up") => 0,
                    Some("down") => 1,
                    _ => 2,
                };
                classes[idx][0] += 1;
                for (i, v) in values.iter().enumerate() {
                    if v == true {
                        hits[i] += 1;
                        classes[idx][i + 1] += 1
                    }
                }
            } else if row[basis]["missing"].is_string() || score["missing"].is_string() {
                missing += 1
            } else {
                waiting += 1
            }
        }
        result[basis] =
            json!({"scored":n,"missing":missing,"pending":waiting,"hits":hits,"classes":classes});
    }
    result
}
