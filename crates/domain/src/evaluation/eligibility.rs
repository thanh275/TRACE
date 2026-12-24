//! A model cannot win by choosing a delay after the outcomes are known.
//! Durations refer to the decision after display, never the notification open.
use crate::Res;
use serde_json::{json, Value as V};
use std::collections::BTreeSet;

pub const DELAYS: [u64; 4] = [1, 3, 5, 10];

pub fn suggested(decisions: &[u64]) -> Vec<u64> {
    let mut selected = BTreeSet::new();
    let mut slowest = 0;
    for &ms in decisions {
        if let Some(d) = DELAYS.iter().find(|&&s| s * 1000 >= ms) {
            selected.insert(*d);
        } else {
            slowest = slowest.max(ms.div_ceil(1000));
        }
    }
    if slowest > 0 {
        selected.insert(slowest);
    }
    selected.into_iter().collect()
}

/// Snapshot the exact measured proposal and both independent floors. Unset
/// thresholds and incomplete measurements allow reporting, never selection.
pub fn lock(request: &V, profile: &V) -> Res<V> {
    let floor = |key: &str| -> Res<V> {
        if request[key].is_null() {
            return Ok(V::Null);
        }
        let n = request[key]
            .as_u64()
            .filter(|n| (1..=10_000).contains(n))
            .ok_or("Ngưỡng thực hiện phải từ 0,01 đến 100%")?;
        Ok(json!(n))
    };
    let mut rule = json!({"main_bp":floor("main_bp")?,"standard_bp":floor("standard_bp")?,
        "required":[],"delays":DELAYS,"basis":"valid","measured":false});
    if !request["response"].is_null() {
        let ack = &request["response"];
        let minimum = ack["minimum"]
            .as_u64()
            .filter(|n| *n > 0)
            .ok_or("Nhập số quyết định tối thiểu trước khi khóa")?;
        if ack["action"] != "lock_observed"
            || ack["profile"] != *profile
            || profile["decisions"].as_u64().unwrap_or(0) < minimum
        {
            return Err(
                "Chưa đủ số đo hoặc mẫu phản ứng đã thay đổi. Xem lại trước khi khóa.".into(),
            );
        }
        let selected: Vec<u64> =
            serde_json::from_value(profile["suggested"].clone()).map_err(|_| "Thiếu đề xuất")?;
        if selected.is_empty()
            || selected.windows(2).any(|pair| pair[0] >= pair[1])
            || selected
                .iter()
                .any(|s| !DELAYS.contains(s) && (*s <= 10 || *s > 86_400))
        {
            return Err("Mức trễ không hợp lệ".into());
        }
        let delays: BTreeSet<_> = DELAYS.into_iter().chain(selected.iter().copied()).collect();
        rule["required"] = json!(selected);
        rule["delays"] = json!(delays);
        rule["measured"] = json!(true);
        // The saved registration and any exports need sample counts and the
        // proposal, not the last decision or the user's individual timings.
        rule["profile"] = json!({"symbol":profile["symbol"],"source":profile["source"],
            "decisions":profile["decisions"],"shown":profile["shown"],"opened":profile["opened"],
            "unanswered":profile["unanswered"],"suggested":profile["suggested"]});
        rule["minimum"] = json!(minimum);
    }
    Ok(rule)
}

pub fn validate(rule: &V) -> Res<()> {
    let mut req = rule.clone();
    if rule["measured"] == true {
        req["response"] =
            json!({"action":"lock_observed","minimum":rule["minimum"],"profile":rule["profile"]})
    }
    if lock(&req, &rule["profile"])? != *rule {
        return Err("Điều kiện thực hiện đã thay đổi".into());
    }
    Ok(())
}

pub fn rates(row: &V, rule: &V) -> V {
    let facts = &row["opportunities"];
    let valid = facts["valid"].as_u64().unwrap_or(0);
    let check = |side: &str, key: &str| -> Option<bool> {
        let qty = facts[side]["executed"].as_u64()?;
        let intent = facts[side]["intent"].as_u64()?;
        let limit = rule[key].as_u64()?;
        if valid == 0
            || qty > intent
            || intent > valid
            || valid > row["scheduled"].as_u64()?
            || row["count"].as_u64()?
                > if row["against"].is_u64() {
                    valid - (intent - qty)
                } else {
                    qty
                }
        {
            return None;
        }
        Some(u128::from(qty) * 10_000 >= u128::from(limit) * u128::from(valid))
    };
    json!({"main":check("main","main_bp"),"standard":check("standard","standard_bp")})
}

/// Report the two cost scenarios separately. Missing rows, duplicates or
/// missing proof in either phase cannot turn into a pass.
pub fn assess(cases: &[V], rule: &V, candidate: usize, stress: bool) -> V {
    let mut blocked = vec![];
    let mut quarantine = false;
    let delays = rule["required"]
        .as_array()
        .map(Vec::as_slice)
        .unwrap_or(&[]);
    for delay in delays {
        let mut found = cases.iter().filter(|v| {
            v["candidate"] == candidate && v["delay_s"] == *delay && v["stress"] == stress
        });
        let reason = match found.next() {
            None => Some("missing"),
            Some(_) if found.next().is_some() => Some("duplicate"),
            Some(v) => {
                let ok = |phase: &V| {
                    let counts = rates(phase, rule);
                    counts["main"] == true
                        && counts["standard"] == true
                        && phase["count"].as_u64().unwrap_or(0) > 0
                };
                let q = &v["shadow"];
                if v["status"] != "sample_criteria_met" {
                    Some("final")
                } else if q["status"] == "quarantined" {
                    quarantine = true;
                    Some("quarantined")
                } else if !ok(v) {
                    Some("execution")
                } else if q["status"] != "sample_passed" {
                    Some("shadow")
                } else if !ok(q) {
                    Some("shadow_execution")
                } else {
                    None
                }
            }
        };
        if let Some(k) = reason {
            blocked.push(json!({"delay_s":delay,"reason":k}))
        }
    }
    let state = if rule["measured"] != true || delays.is_empty() {
        "unmeasured"
    } else if rule["main_bp"].is_null() || rule["standard_bp"].is_null() {
        "missing_floor"
    } else if quarantine {
        "quarantined"
    } else if blocked.is_empty() {
        "simulation_passed"
    } else {
        "blocked"
    };
    json!({"candidate":candidate,"stress":stress,"state":state,"blocked":blocked,"approved":false})
}

#[cfg(test)]
mod tests {
    use super::*;
    fn row(d: u64) -> V {
        let mut v = json!({"candidate":1,"stress":false,"delay_s":d,"scheduled":12,"count":6,
            "opportunities":{"valid":10,"main":{"executed":8,"intent":9},"standard":{"executed":7,"intent":7}}});
        v["shadow"] = v.clone();
        v["status"] = json!("sample_criteria_met");
        v["shadow"]["status"] = json!("sample_passed");
        v
    }
    #[test]
    fn independent_floors_on_valid_times_and_no_delay_selection() {
        assert_eq!(suggested(&[500, 3200, 10_001, 12_210]), vec![1, 5, 13]);
        let mut rules =
            json!({"measured":true,"required":[1,5,13],"main_bp":8000,"standard_bp":7000});
        let mut a = vec![row(1), row(5), row(13)];
        assert_eq!(assess(&a, &rules, 1, false)["state"], "simulation_passed");
        assert_eq!(assess(&a[..2], &rules, 1, false)["state"], "blocked");
        rules["main_bp"] = json!(8001);
        assert_eq!(assess(&a, &rules, 1, false)["state"], "blocked");
        rules["main_bp"] = json!(8000);
        a[2]["shadow"]["opportunities"]["standard"]["executed"] = json!(6);
        assert_eq!(
            assess(&a, &rules, 1, false)["blocked"][0]["reason"],
            "shadow_execution"
        );
        a[1]["shadow"]["status"] = json!("quarantined");
        assert_eq!(assess(&a, &rules, 1, false)["state"], "quarantined");
        assert_eq!(assess(&a, &V::Null, 1, false)["state"], "unmeasured");
    }
}
