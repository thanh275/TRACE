//! Only frozen finalists may reach the per-basis display review.
use super::{json, R, V};

fn quality(cases: &[V], id: &V, delays: &[V], against: &V) -> Option<(f64, f64)> {
    if delays.is_empty() {
        return None;
    }
    let (mut gain, mut rate) = (f64::INFINITY, 1_f64);
    for d in delays {
        for stress in [false, true] {
            let mut rows = cases.iter().filter(|v| {
                v["id"] == *id
                    && v["against"] == *against
                    && v["delay_s"] == *d
                    && v["stress"] == stress
            });
            let v = rows.next()?;
            if rows.next().is_some() || v["status"] != "passed" {
                return None;
            }
            if !stress {
                let valid = v["opportunities"]["valid"].as_u64()?;
                let done = v["opportunities"]["main"]["executed"].as_u64()?;
                if valid == 0 || done > valid {
                    return None;
                }
                gain = gain.min(v["gain_r"].as_f64()?);
                rate = rate.min(done as f64 / valid as f64);
            }
        }
    }
    Some((gain, rate))
}

pub fn rank(plan: &V, result: &V) -> R<V> {
    let candidates = plan["registration"]["candidates"]
        .as_array()
        .ok_or("Thiếu cấu hình")?;
    let finalists = plan["finalists"]
        .as_array()
        .ok_or("Thiếu danh sách qua tập cuối")?;
    let delays = plan["execution"]["required"]
        .as_array()
        .ok_or("Thiếu mức trễ")?;
    let cases = result["cases"].as_array().ok_or("Thiếu kết quả")?;
    let mut reviews = json!({});
    for basis in ["trade", "mid"] {
        let old = &plan["registration"]["incumbents"][basis]["rule"]["id"];
        let mut passed = vec![];
        let mut excluded = vec![];
        for rule in candidates
            .iter()
            .filter(|r| r["basis"] == basis && finalists.contains(&r["id"]))
        {
            let id = &rule["id"];
            if let Some((gain, rate)) = quality(cases, id, delays, &V::Null) {
                let direct =
                    !old.is_null() && id != old && quality(cases, id, delays, old).is_some();
                passed.push((
                    gain,
                    rate,
                    json!({"id":id,"gain":gain,"execution":rate,"direct_pass":direct}),
                ));
            } else {
                let failed = cases.iter().any(|c| {
                    c["id"] == *id
                        && c["against"].is_null()
                        && delays.contains(&c["delay_s"])
                        && matches!(
                            c["status"].as_str(),
                            Some("nonpositive" | "below_margin" | "execution")
                        )
                });
                excluded.push(json!({"id":id,"quarantined":failed,"new_dataset_required":true}));
            }
        }
        if passed.is_empty() && excluded.is_empty() {
            continue;
        }
        passed.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.total_cmp(&a.1)));
        let top = passed
            .iter()
            .take_while(|v| v.0 == passed[0].0 && v.1 == passed[0].1)
            .map(|v| v.2["id"].clone())
            .collect::<Vec<_>>();
        let state = if top.is_empty() {
            "insufficient"
        } else if old.is_null() {
            "review"
        } else if top.len() == 1 && passed[0].2["direct_pass"] == true {
            "upgrade"
        } else {
            "retain"
        };
        reviews[basis] = json!({"state":state,"incumbent":old,"choices":top,"excluded":excluded,
            "ranked":passed.into_iter().map(|v|v.2).collect::<Vec<_>>()});
    }
    Ok(reviews)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn worst_delay_then_execution_then_tie_never_promotes_without_head_to_head() {
        let mut plan = json!({"registration":{"incumbents":{"trade":{"rule":{"id":1}}},"candidates":[
        {"id":2,"basis":"trade"},{"id":4,"basis":"trade"},{"id":7,"basis":"mid"}]},
        "finalists":[2,4,7],"execution":{"required":[1,3]}});
        let mut cases = vec![];
        for (id, gains, fills) in [(2, [0.8, 0.2], 8), (4, [0.3, 0.2], 9), (7, [0.5, 0.1], 8)] {
            for (i, d) in [1, 3].iter().enumerate() {
                for stress in [false, true] {
                    cases.push(json!({"id":id,"delay_s":d,"stress":stress,"gain_r":gains[i],"status":"passed",
                "opportunities":{"valid":10,"main":{"executed":fills}}}));
                }
            }
        }
        let get = |plan: &V, cases: &[V]| rank(plan, &json!({"cases":cases})).unwrap();
        let v = get(&plan, &cases);
        assert_eq!(v["trade"]["choices"], json!([4]));
        assert_eq!(v["mid"]["choices"], json!([7]));
        assert_eq!(v["trade"]["state"], "retain");
        for index in 4..8 {
            let mut c = cases[index].clone();
            c["against"] = json!(1);
            cases.push(c)
        }
        assert_eq!(get(&plan, &cases)["trade"]["state"], "upgrade");
        for c in &mut cases[0..4] {
            c["opportunities"]["main"]["executed"] = json!(9)
        }
        assert_eq!(get(&plan, &cases)["trade"]["state"], "retain");
        plan["registration"]["incumbents"] = json!({});
        assert_eq!(get(&plan, &cases)["trade"]["choices"], json!([2, 4]));
        cases[1]["status"] = json!("nonpositive");
        assert_eq!(
            get(&plan, &cases)["trade"]["excluded"][0]["quarantined"],
            true
        );
    }
}

// Multi-horizon rows use frozen member indices. A rule id may be repeated
// at several horizons, so it cannot identify either side of a comparison.
pub fn compare_frames(plan: &V, cases: &[V]) -> R<V> {
    let members = plan["members"]
        .as_array()
        .ok_or("Thiếu danh sách đối chiếu")?;
    let delays = plan["execution"]["required"]
        .as_array()
        .ok_or("Thiếu độ trễ bắt buộc")?;
    let personal = &plan["registration"]["personal_s"];
    let mut result = json!({"common":null,"personal_s":personal});
    for basis in ["mid", "trade"] {
        let indices: Vec<_> = members
            .iter()
            .enumerate()
            .filter_map(|(i, m)| (m["basis"] == basis).then_some(i))
            .collect();
        if indices.is_empty() {
            continue;
        }
        let frames: Vec<_> = indices.iter().map(|&i| &members[i]["horizon_s"]).collect();
        let mut leaders = vec![];
        if indices.len() >= 2 && !delays.is_empty() {
            for &i in &indices {
                if indices
                    .iter()
                    .all(|&j| i == j || quality(cases, &json!(i), delays, &json!(j)).is_some())
                {
                    leaders.push(i)
                }
            }
        }
        result[basis] = if leaders.len() == 1 {
            let i = leaders[0];
            let leader = &members[i]["horizon_s"];
            let beats = personal.is_u64()
                && leader != personal
                && quality(cases, &json!(i), delays, &V::Null).is_some();
            json!({"leader":leader,"frames":frames,"beats_personal":beats})
        } else {
            json!({"leader":null,"frames":frames})
        };
    }
    if result["mid"]["leader"] == result["trade"]["leader"] {
        result["common"] = result["mid"]["leader"].clone();
    }
    Ok(result)
}

#[cfg(test)]
mod frame_tests {
    use super::*;
    #[test]
    fn personal_same_signal_cannot_replace_a_missing_group_win() {
        let plan = json!({"registration":{"personal_s":10},"execution":{"required":[1]},"members":[{"basis":"mid","horizon_s":5},{"basis":"mid","horizon_s":10}]});
        let mut rows = vec![];
        for other in [V::Null, json!(1)] {
            for stress in [true, false] {
                rows.push(json!({"id":0,"against":other,"delay_s":1,"stress":stress,"status":"passed","gain_r":1.0,"opportunities":{"valid":5,"main":{"executed":5}}}));
            }
        }
        assert_eq!(
            compare_frames(&plan, &rows).unwrap()["mid"]["beats_personal"],
            true
        );
        rows[0]["status"] = json!("unconfirmed");
        assert_eq!(
            compare_frames(&plan, &rows).unwrap()["mid"]["beats_personal"],
            false
        );
        rows[0]["status"] = json!("passed");
        rows.pop();
        assert!(compare_frames(&plan, &rows).unwrap()["mid"]["leader"].is_null());
    }
    #[test]
    fn all_opponents_delays_and_bases_required() {
        let p = json!({"execution":{"required":[1,3]},"members":[
            {"basis":"mid","horizon_s":5},{"basis":"mid","horizon_s":10},{"basis":"mid","horizon_s":15},
            {"basis":"trade","horizon_s":5},{"basis":"trade","horizon_s":10},{"basis":"trade","horizon_s":15}]});
        let mut rows = vec![];
        for (i, j) in [(0, 1), (0, 2), (3, 4), (3, 5)] {
            for d in [1, 3] {
                for stress in [false, true] {
                    rows.push(json!({"id":i,"against":j,"delay_s":d,"stress":stress,"status":"passed","gain_r":0.1,
                    "opportunities":{"valid":20,"main":{"executed":15}}}))
                }
            }
        }
        assert_eq!(compare_frames(&p, &rows).unwrap()["common"], 5);
        rows.pop();
        let a = compare_frames(&p, &rows).unwrap();
        assert!(a["common"].is_null() && a["trade"]["leader"].is_null());
        assert_eq!(a["mid"]["leader"], 5);
        rows.truncate(4);
        assert!(compare_frames(&p, &rows).unwrap()["mid"]["leader"].is_null());
    }
}
