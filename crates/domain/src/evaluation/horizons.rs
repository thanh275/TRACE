//! 116C. Presentation of two verdicts for the SAME decision event.
//! This module neither ranks horizons nor authorizes forecasts.
use super::HORIZONS_S;
use crate::Res;
use serde_json::{json, Value as V};

#[derive(Clone, Debug, PartialEq)]
pub enum Verdict {
    Confirmed(u64),
    Leaders(Vec<u64>),
    Insufficient,
    Disabled,
}

impl Verdict {
    fn render(&self) -> Res<V> {
        match self {
            Self::Confirmed(h) if HORIZONS_S.contains(h) => {
                Ok(json!({"state":"confirmed","seconds":h}))
            }
            Self::Leaders(h)
                if h.len() >= 2
                    && h.iter()
                        .enumerate()
                        .all(|(i, x)| HORIZONS_S.contains(x) && !h[..i].contains(x)) =>
            {
                Ok(json!({"state":"tied","leaders":h}))
            }
            Self::Insufficient => Ok(json!({"state":"insufficient"})),
            Self::Disabled => Ok(json!({"state":"disabled"})),
            _ => Err("Danh sách khung không hợp lệ.".into()),
        }
    }
}

pub fn paired_notice(mid: &Verdict, trade: &Verdict) -> Res<V> {
    let common = match (mid, trade) {
        (Verdict::Confirmed(a), Verdict::Confirmed(b)) if a == b => Some(*a),
        _ => None,
    };
    Ok(json!({"mid":mid.render()?,"trade":trade.render()?,"common_s":common}))
}

/// Hand-authored UI scenarios only. Never infer a 5 or 15 minute edge from the 120s tape.
pub fn examples(mask: u8) -> Res<Vec<V>> {
    use Verdict::*;
    if !(1..=7).contains(&mask) {
        return Err("Sai tổ hợp kênh.".into());
    }
    if mask & 3 != 3 {
        return Ok(vec![paired_notice(
            &if mask & 2 == 0 {
                Disabled
            } else {
                Insufficient
            },
            &if mask & 1 == 0 {
                Disabled
            } else {
                Insufficient
            },
        )?]);
    }
    [
        (Confirmed(300), Confirmed(900)),
        (Confirmed(300), Confirmed(300)),
        (Leaders(vec![300, 900]), Confirmed(900)),
        (Insufficient, Confirmed(300)),
    ]
    .iter()
    .map(|(m, t)| paired_notice(m, t))
    .collect()
}
