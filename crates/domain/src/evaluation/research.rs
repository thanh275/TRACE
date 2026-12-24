//! Deterministic probability fixtures for the offline M4 panel.
//! The scenario schedule is independent of prices and outcomes. It is not a model.
use super::labels::{adaptive, name, reason, FIXED, STEP_MS};
use super::probability::{Assessment, Band, Comparison, Forecast, Target};
use super::{horizons, probability::calibration::Calibration, Direction};
use super::{Basis, Outcome, Trial, HORIZONS_S};
use crate::{market_mask, Res, Tape};
use serde_json::{json, Value as V};

pub const VERSION: &str = "paired-demo-v1";
fn scenario(second: u64, basis: Basis) -> [f64; 3] {
    let (mid, trade) = match second % 5 {
        0 => ([0.15, 0.25, 0.60], [0.55, 0.30, 0.15]),
        1 => ([0.20, 0.60, 0.20], [0.15, 0.50, 0.35]),
        2 => ([0.40, 0.20, 0.40], [0.55, 0.30, 0.15]),
        3 => ([0.60, 0.25, 0.15], [0.15, 0.25, 0.60]),
        _ => ([0.55, 0.30, 0.15], [0.65, 0.20, 0.15]),
    };
    match basis {
        Basis::Mid => mid,
        Basis::Trade => trade,
    }
}

fn side(
    t: &Tape,
    at: u64,
    issue: u64,
    h: u64,
    method: Band,
    basis: Basis,
    stats: &mut Calibration,
) -> Res<(Option<Forecast>, V)> {
    let mut trial = match Trial::issue(t, issue, h, basis, STEP_MS, FIXED) {
        Ok(v) => v,
        Err(e) => return Ok((None, json!({"state":reason(e)}))),
    };
    if method == Band::Adaptive {
        let Some(w) = adaptive(t, basis, issue) else {
            return Ok((None, json!({"state":"history"})));
        };
        trial.band = w;
    }
    let target = Target {
        symbol: t.symbol.clone(),
        source: t.source.clone(),
        session: format!("{}@{}", t.id, t.start),
        basis,
        method,
        rule: VERSION.into(),
        band_half_cents: trial.band,
        issued_ms: issue,
        horizon_s: h,
    };
    let p = scenario(issue / 1000, basis);
    let forecast = Forecast::new(target.clone(), trial.start().known_ms, p)?;
    let due = trial.target_ms();
    let mut out = json!({"p":p,"direction":forecast.leading().map(name),"band":trial.band,
       "input_id":trial.start().id,"cutoff_ms":trial.start().known_ms});
    let cutoff = at.min(due);
    let (truth, missing) = match trial.evaluate(cutoff, cutoff, true) {
        Outcome::Observed { direction, .. } => (Some(direction), ""),
        Outcome::Pending => (
            None,
            if due > t.duration {
                "outside"
            } else {
                "pending"
            },
        ),
        Outcome::Unscored(e) => (None, reason(e)),
    };
    match stats.observe(&forecast, &target, due, truth)? {
        Assessment::Scored(s) => {
            out["state"] = json!("scored");
            out["outcome"] = json!(truth.map(name));
            out["brier"] = json!(s.brier);
            out["log_loss"] = if s.log_loss.is_finite() {
                json!(s.log_loss)
            } else {
                json!("infinity")
            };
        }
        _ => out["state"] = json!(missing),
    }
    Ok((Some(forecast), out))
}

fn reliability(c: &Calibration) -> V {
    let v = c.coverage();
    let bins:Vec<V>=[Direction::Up,Direction::Flat,Direction::Down].into_iter()
        .flat_map(|class| c.levels(class).map(move |(p,n)|json!({"class":name(class),"p":p,"count":n.observations,"hits":n.occurred}))).collect();
    json!({"scored":v.scored,"covered_ms":v.covered_ms,"non_overlapping":v.non_overlapping,"bins":bins})
}

pub fn snapshot(t: &Tape, at: u64, h: u64, rule: &str) -> Res<V> {
    if market_mask(&t.id).is_none()
        || t.source != "SIM_M3"
        || t.symbol != "BTCUSDT"
        || at > t.duration
        || !HORIZONS_S.contains(&h)
    {
        return Err("Ngoài phạm vi thử BTCUSDT M3.".into());
    }
    let method = match rule {
        "fixed" => Band::Fixed,
        "adaptive" => Band::Adaptive,
        _ => return Err("Sai quy tắc biên.".into()),
    };
    let mut mids = Calibration::at(at);
    let mut trades = Calibration::at(at);
    let mut rows = vec![];
    for sec in 1..=at / 1000 {
        let issue = sec * 1000;
        let (a, mid) = side(t, at, issue, h, method, Basis::Mid, &mut mids)?;
        let (b, trade) = side(t, at, issue, h, method, Basis::Trade, &mut trades)?;
        let state = match (a, b) {
            (Some(m), Some(t)) => match Forecast::compare(&m, &t)? {
                Comparison::Agreement(_) => "agree",
                Comparison::Conflict { .. } => "conflict",
                Comparison::Tied => "tie",
            },
            _ => "incomplete",
        };
        rows.push(
            json!({"issue_ms":issue,"target_ms":issue+h*1000,"comparison":state,
            "mid":mid,"trade":trade}),
        );
    }
    let paired: Vec<_> = rows
        .iter()
        .filter(|r| r["mid"]["state"] == "scored" && r["trade"]["state"] == "scored")
        .collect();
    let mean = |k: &str, metric: &str| {
        if paired.is_empty() {
            return V::Null;
        }
        let total: Option<f64> = paired.iter().map(|r| r[k][metric].as_f64()).sum();
        match total {
            Some(x) => json!(x / paired.len() as f64),
            None => json!("infinity"),
        }
    };
    Ok(
        json!({"version":VERSION,"simulated":true,"method":rule,"scope":t.id,"symbol":t.symbol,
        "source":t.source,"origin":t.start,"as_of_ms":at,"horizon_s":h,"classes":["up","flat","down"],
        "horizon_examples":horizons::examples(market_mask(&t.id).ok_or("Thiếu mã phiên")?)?,
        "summary":{"reliability":{"mid":reliability(&mids),"trade":reliability(&trades)},"paired":paired.len(),"mid":{"brier":mean("mid","brier"),"log_loss":mean("mid","log_loss")},
        "trade":{"brier":mean("trade","brier"),"log_loss":mean("trade","log_loss")}},"rows":rows}),
    )
}
