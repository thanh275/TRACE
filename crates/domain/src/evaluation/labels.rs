//! Research-only sensitivity report for the deterministic 250 ms M3 fixture.
//! All prices and bands use half-cents. No forecasting, fee model or model selection.
use super::path::{Path, ResultPath};
use super::{observation, Basis, Direction, Missing, Observation, Outcome, Trial, HORIZONS_S};
use crate::{market_mask, Res, Tape};
use serde_json::{json, Value as V};

pub(super) const STEP_MS: u64 = 250;
const HISTORY: u64 = 8;
const TICK: u64 = 2;
pub(super) const FIXED: u64 = 10 * TICK;

// For each anchor, sample the latest observation known at that instant.
// A stale / missing step invalidates this method alone. Never fill a missing quote.
pub(super) fn adaptive(tape: &Tape, basis: Basis, issue: u64) -> Option<u64> {
    let first = issue.checked_sub(STEP_MS * HISTORY)?;
    if first == 0 {
        return None;
    }
    let mut total = 0_u128;
    let mut prev: Option<u64> = None;
    for j in 0..=HISTORY {
        let at = first + j * STEP_MS;
        let p = observation(tape, basis, at, at, STEP_MS, Missing::Start)
            .ok()?
            .price;
        if let Some(prior) = prev {
            total += u128::from(p.abs_diff(prior));
        }
        prev = Some(p);
    }
    u64::try_from(total.div_ceil(u128::from(HISTORY * TICK)))
        .ok()?
        .checked_mul(TICK)
}
fn evidence(p: &Observation) -> V {
    json!({"id":p.id,"price":p.price,"event_ms":p.event_ms,"known_ms":p.known_ms})
}
pub(super) fn reason(m: Missing) -> &'static str {
    match m {
        Missing::Start => "start",
        Missing::Target => "target",
        Missing::Closed => "closed",
        Missing::Invalid => "invalid",
        Missing::Stale => "stale",
        Missing::Channel => "channel",
    }
}
pub(super) fn name(d: Direction) -> &'static str {
    match d {
        Direction::Up => "up",
        Direction::Flat => "flat",
        Direction::Down => "down",
    }
}
/// Positive distances in half-cents, rounded to whole fixture ticks by the caller.
/// Unset user distances do not inherit any research value.
#[derive(Clone, Copy, Debug)]
pub struct Personal {
    upper: u64,
    lower: u64,
}
impl Personal {
    pub fn parse(v: &V) -> Res<Option<Self>> {
        if v.is_null() {
            return Ok(None);
        }
        let get = |name: &str| {
            v[name]
                .as_u64()
                .filter(|x| *x > 0 && *x <= 9_007_199_254_740_991 && x.is_multiple_of(TICK))
                .ok_or_else(|| "Chọn khoảng tăng và giảm dương theo bước 0,01 USDT.".to_owned())
        };
        Ok(Some(Self {
            upper: get("upper")?,
            lower: get("lower")?,
        }))
    }
    pub fn values(self) -> V {
        json!({"upper":self.upper,"lower":self.lower})
    }
}

fn touches(path: &Path, start: u64, upper: u64, lower: u64) -> V {
    // Keep both hits even when the second one occurred later.
    let up = path
        .points
        .iter()
        .find(|p| p.price.saturating_sub(start) >= upper);
    let down = path
        .points
        .iter()
        .find(|p| start.saturating_sub(p.price) >= lower);
    let first = match (up, down) {
        (None, None) => "neither",
        (Some(_), None) => "upper",
        (Some(a), Some(b)) if a.event_ms < b.event_ms => "upper",
        _ => "lower",
    };
    json!({"first":first,"upper":up.map(evidence),"lower":down.map(evidence)})
}

fn diagnostics(trial: &Trial<'_>, at: u64, band: Option<u64>, personal: Option<Personal>) -> V {
    let path = match trial.sample_path(at, FIXED, FIXED) {
        ResultPath::Complete(p) => p,
        ResultPath::Gap => return json!({"status":"gap"}),
        ResultPath::InvalidOrder => return json!({"status":"order"}),
        ResultPath::Pending => return json!({"status":"pending"}),
        ResultPath::Incomplete(m) => return json!({"status":reason(m)}),
    };
    let p = trial.start().price;
    let deltas: Vec<_> = path
        .points
        .iter()
        .map(|q| i128::from(q.price) - i128::from(p))
        .collect();
    json!({"status":"complete","peak":evidence(&path.peak),"trough":evidence(&path.trough),
        "rise":path.up,"decline":path.down,"deltas":deltas,
        "fixed":touches(&path,p,FIXED,FIXED),
        "adaptive":band.filter(|w| *w>0).map(|w|touches(&path,p,w,w)),
        "personal":personal.map(|v|touches(&path,p,v.upper,v.lower))})
}

fn score(tape: &Tape, basis: Basis, issue: u64, h: u64, at: u64, personal: Option<Personal>) -> V {
    let trial = match Trial::issue(tape, issue, h, basis, STEP_MS, FIXED) {
        Ok(t) => t,
        Err(m) => return json!({"status":reason(m),"fixed":null,"adaptive":null}),
    };
    let band = adaptive(tape, basis, issue);
    let mut v =
        json!({"start":evidence(trial.start()),"adaptive_band":band,"fixed":null,"adaptive":null});
    // SIM_M3 guarantees one ordered group per step. Freeze at target even when
    // replaying much later, excluding any future correction to an old price.
    let cutoff = at.min(trial.target_ms());
    match trial.evaluate(cutoff, cutoff, true) {
        Outcome::Pending => {
            v["status"] = json!(if trial.target_ms() > tape.duration {
                "outside"
            } else {
                "pending"
            })
        }
        Outcome::Unscored(m) => v["status"] = json!(reason(m)),
        Outcome::Observed {
            end,
            direction,
            change,
        } => {
            v["status"] = json!("observed");
            v["end"] = evidence(&end);
            v["path"] = diagnostics(&trial, cutoff, band, personal);
            v["change"] = json!(change);
            v["fixed"] = json!(name(direction));
            if let Some(width) = band {
                v["adaptive"] = json!(name(super::classify(change, width)));
            }
        }
    }
    v
}

pub fn report(tape: &Tape, at: u64, h: u64) -> Res<V> {
    with_personal(tape, at, h, None)
}
pub fn with_personal(tape: &Tape, at: u64, h: u64, personal: Option<Personal>) -> Res<V> {
    if market_mask(&tape.id).is_none()
        || tape.source != "SIM_M3"
        || tape.symbol != "BTCUSDT"
        || at > tape.duration
        || !HORIZONS_S.contains(&h)
    {
        return Err("Chọn phiên M3 và thời hạn hợp lệ.".into());
    }
    let mut rows = Vec::new();
    for sec in 1..=at / 1000 {
        let issue = sec * 1000;
        rows.push(json!({"issue_ms":issue,"target_ms":issue+h*1000,
            "mid":score(tape,Basis::Mid,issue,h,at,personal),
            "trade":score(tape,Basis::Trade,issue,h,at,personal)}));
    }
    let compare = |a: &str, x: &str, b: &str, y: &str| {
        let pairs: Vec<_> = rows
            .iter()
            .filter(|r| r[a][x].is_string() && r[b][y].is_string())
            .collect();
        let changed: Vec<_> = pairs
            .iter()
            .filter(|r| r[a][x] != r[b][y])
            .map(|r| &r["issue_ms"])
            .collect();
        json!({"paired":pairs.len(),"changed_ms":changed})
    };
    let summary = json!({
        "basis_fixed":compare("mid","fixed","trade","fixed"),
        "basis_adaptive":compare("mid","adaptive","trade","adaptive"),
        "mid_bands":compare("mid","fixed","mid","adaptive"),
        "trade_bands":compare("trade","fixed","trade","adaptive"),
        "all_four":rows.iter().filter(|r|r["mid"]["adaptive"].is_string()&&r["trade"]["adaptive"].is_string()).count()
    });
    Ok(
        json!({"version":"M4-sim-2","personal":personal.map(Personal::values),"path_time":"deltas[i] known at issue_ms + (i+1)*step_ms","touch":"inclusive","scope":tape.id,"symbol":tape.symbol,"source":tape.source,
        "origin":tape.start,"channels":tape.meta()["stream"],"as_of_ms":at,"horizon_s":h,
        "horizons_s":HORIZONS_S,"unit":"0.005 USDT","tick":TICK,"fixed_band":FIXED,
        "adaptive_rule":"mean absolute move, rounded up to tick","past_moves":HISTORY,
        "step_ms":STEP_MS,"max_age_ms":STEP_MS,"stride_ms":1000,"summary":summary,"rows":rows}),
    )
}
