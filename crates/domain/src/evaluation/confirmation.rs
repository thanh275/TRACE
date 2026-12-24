//! One locked M4 comparison family. Only the deterministic M4 sample is wired.
//! The app persists the consumption receipt before it can request any score.
use super::{
    eligibility,
    stability::{block_summary, holm},
    validation::{net, SEALED, TARGETS},
    HORIZONS_S,
};
use crate::Res;
use serde_json::{json, Value as V};

pub const COST_POLICY: &str = "normal_gain_stress_net_v1";
pub const SOURCE: &str = "SIM_M4_V1";
pub const GOAL: &str = "net_and_improvement_per_opportunity";
pub const VERSION: &str = "M4-confirm-1";

pub fn dataset(symbol: &str, id: u64) -> Res<V> {
    if !matches!(symbol, "XAUUSD" | "BTCUSDT") || !(1..=1_000_000).contains(&id) {
        return Err("Sai phạm vi tập xác nhận".into());
    }
    // 29..32 are the four sessions held out of the original M4 sample.
    let (start, n) = if id == 1 {
        (SEALED, 4)
    } else {
        (SEALED + 4 + 24 * (id - 2), 24)
    };
    Ok(
        json!({"id":format!("{symbol}-M4-{id}"),"seq":id,"symbol":symbol,"source":SOURCE,
        "goal":GOAL,"synthetic":true,"first":start+1,"last":start+n,"sessions":n}),
    )
}

pub fn policy(mode: &V, alpha: &V, margin: &V) -> Res<V> {
    let bp = match mode.as_str() {
        Some("sample") if alpha.is_null() => 500,
        Some("rehearsal") => alpha
            .as_u64()
            .filter(|x| (1..10000).contains(x))
            .ok_or("Nhập mức sai số nhóm từ 0,01 đến 99,99% trước khi khóa")?,
        _ => return Err("Chỉ chấp nhận mô phỏng hoặc diễn tập ngoại tuyến".into()),
    };
    if !margin.is_null()
        && !margin
            .as_u64()
            .is_some_and(|n| (1..=1_000_000_000).contains(&n))
    {
        return Err("Mức cải thiện phải dương theo bước 0,001 R hoặc để trống".into());
    }
    Ok(
        json!({"mode":mode,"alpha_bp":bp,"margin_milli_r":margin,"risk_cents":1000,
        "block":2,"min_decisive":6,"costs_cents":[6,20],"delays_s":[1,3,5,10],
        "method":"paired-sign-holm-v1","manual":mode=="rehearsal"}),
    )
}

// Bound to a specific frozen group. An interactive opening is never inferred
// from a client supplied mode, an old approval or a generic boolean.
pub fn authorize(record: &V, ack: &V) -> Res<()> {
    if record["version"] != VERSION || record["state"] != "locked" {
        return Err("Nhóm không ở trạng thái chờ mở".into());
    }
    let d = &record["dataset"];
    if dataset(
        d["symbol"].as_str().ok_or("Thiếu mã")?,
        d["seq"].as_u64().ok_or("Thiếu số tập")?,
    )? != *d
    {
        return Err("Tập ngoài phạm vi mô phỏng".into());
    }
    let p = &record["policy"];
    let alpha = if p["mode"] == "sample" {
        &V::Null
    } else {
        &p["alpha_bp"]
    };
    let mut expected = policy(&p["mode"], alpha, &p["margin_milli_r"])?;
    // Preserve legacy locked groups as report-only; never refresh their
    // policy using measurements collected after their lock.
    if let Some(rule) = p.get("execution") {
        eligibility::validate(rule)?;
        expected["execution"] = rule.clone();
        expected["delays_s"] = rule["delays"].clone();
    }
    if p.get("cost_policy").is_some() {
        expected["cost_policy"] = json!(COST_POLICY);
    }
    if expected != *p {
        return Err("Chính sách đã thay đổi".into());
    }
    if p["manual"] == true
        && (ack["action"] != "open_once" || ack["dataset"] != d["id"] || ack["policy"] != *p)
    {
        return Err("Cần xác nhận mở đúng tập và điều kiện đã khóa".into());
    }
    Ok(())
}

#[derive(Default)]
struct Opportunities {
    valid: u64,
    intent: [u64; 2],
    executed: [u64; 2],
}
impl Opportunities {
    fn report(&self) -> V {
        let side = |i: usize| json!({"intent":self.intent[i],"executed":self.executed[i]});
        json!({"valid":self.valid,"main":side(0),"standard":side(1)})
    }
}

fn day_result(
    day: u64,
    standard: u64,
    personal: Option<u64>,
    delay: u64,
    stress: bool,
    opportunities: &mut Opportunities,
) -> [i64; 3] {
    let mut row = [0, 0, 0];
    for i in 0..12 {
        if (day + i) % 12 == 4 {
            continue;
        }
        let h = if (day + i).is_multiple_of(4) {
            personal
        } else {
            Some(TARGETS[((day + i) % 3) as usize])
        };
        let main = h.and_then(|h| net(day, i, delay, stress, h));
        let reference = net(day, i, delay, stress, standard);
        // Retain the individual denominators before taking the intersection.
        opportunities.valid += 1;
        opportunities.intent[0] += u64::from(h.is_some());
        opportunities.intent[1] += 1;
        opportunities.executed[0] += u64::from(main.is_some());
        opportunities.executed[1] += u64::from(reference.is_some());
        if let (Some(a), Some(b)) = (main, reference) {
            row[0] += 1;
            row[1] += a;
            row[2] += b;
        }
    }
    row
}

fn case(rows: &[[i64; 3]], margin: Option<i64>, delay: u64, stress: bool) -> V {
    let mut n = 0;
    let mut total = 0;
    let mut reference = 0;
    let mut profits = vec![];
    let mut improvements = vec![];
    for &[count, a, b] in rows {
        n += count;
        total += a;
        reference += b;
        profits.push((count > 0).then_some(a));
        // 1R = 1000 cents, so milli-R has the same scale as a cent.
        improvements.push(margin.filter(|_| count > 0).map(|m| a - b - count * m));
    }
    json!({"delay_s":delay,"stress":stress,"count":n,"scheduled":rows.len()*12,
       "main_cents":total,"standard_cents":reference,"series":rows,
       "net":block_summary(&profits,2,true),"gain":block_summary(&improvements,2,true)})
}

fn verdict(v: &V, margin: Option<i64>, bp: u64) -> &'static str {
    let Some(m) = margin else {
        return "report_only";
    };
    let n = v["count"].as_i64().unwrap();
    if n == 0 {
        return "no_pairs";
    }
    let a = v["main_cents"].as_i64().unwrap();
    if a <= 0 {
        return "nonpositive";
    }
    let net_only = v["net_only"] == true && v["stress"] == true;
    if !net_only && a - v["standard_cents"].as_i64().unwrap() <= m * n {
        return "below_margin";
    }
    for k in ["net", "gain"] {
        if net_only && k == "gain" {
            continue;
        }
        let b = &v[k];
        let Some(p) = b["holm"].as_f64() else {
            return "insufficient";
        };
        if p * 10000.0 > bp as f64 || b["up"].as_u64() <= b["down"].as_u64() {
            return "unconfirmed";
        }
    }
    "sample_criteria_met"
}

pub fn evaluate(record: &V) -> Res<V> {
    if record["state"] != "consumed"
        || record["dataset"]["source"] != SOURCE
        || record["dataset"]["synthetic"] != true
    {
        return Err("Chưa ghi nhận mở tập mô phỏng".into());
    }
    let d = &record["dataset"];
    let p = &record["policy"];
    let margin = p["margin_milli_r"].as_i64();
    let bp = p["alpha_bp"].as_u64().ok_or("Thiếu mức sai số")?;
    // Reserve a separate synthetic range, even for a group with no survivors.
    // Never use any of the million final intervals for a second assessment.
    let seq = d["seq"].as_u64().ok_or("Thiếu số tập")?;
    if dataset(d["symbol"].as_str().ok_or("Thiếu mã")?, seq)? != *d {
        return Err("Sai tập mô phỏng".into());
    }
    let start = d["first"].as_u64().ok_or("Thiếu phiên đầu")? - 1;
    let end = d["last"].as_u64().ok_or("Thiếu phiên cuối")?;
    let mut result = score(record, start, end, margin, bp)?;
    attach_shadow(&mut result, record, seq, margin, bp)?;
    let mut decisions = vec![];
    let cases = result["cases"].as_array().ok_or("Thiếu kết quả")?;
    for candidate in 1..=record["candidates"].as_array().unwrap().len() {
        for stress in [false, true] {
            decisions.push(eligibility::assess(
                cases,
                &p["execution"],
                candidate,
                stress,
            ));
        }
    }
    for pair in decisions.as_chunks_mut::<2>().0 {
        let passed = pair.iter().all(|row| row["state"] == "simulation_passed");
        for row in pair {
            row["both_passed"] = json!(passed);
        }
    }
    result["assessments"] = json!(decisions);
    Ok(result)
}

fn attach_shadow(result: &mut V, record: &V, seq: u64, margin: Option<i64>, bp: u64) -> Res<()> {
    let d = &record["dataset"];
    let first = 30_000_000 + 24 * (seq - 1);
    let eligible = |v: &V| v["status"] == "sample_criteria_met";
    let rows = result["cases"].as_array_mut().ok_or("Thiếu kết quả")?;
    if rows.iter().any(eligible) {
        // Keep the original multiplicity correction, including ineligible cells.
        let follow = score(record, first, first + 24, margin, bp)?;
        for (old, new) in rows.iter_mut().zip(follow["cases"].as_array().unwrap()) {
            if eligible(old) {
                old["shadow"] = shadow_decision(new, false)?;
            }
        }
        result["shadow_sample"] = json!({"first":first+1,"last":first+24,"synthetic":true,
           "id":format!("{}-shadow",d["id"].as_str().unwrap())});
    }
    Ok(())
}

/// Never infer validity from a previously selected name. The demonstration
/// has no active model. Nothing here grants permission to publish a signal.
fn shadow_decision(new: &V, incumbent_valid: bool) -> Res<V> {
    let status = match new["status"].as_str() {
        Some("below_margin" | "nonpositive") => "quarantined",
        Some("sample_criteria_met") => "sample_passed",
        Some("no_pairs" | "insufficient" | "unconfirmed") => "inconclusive",
        _ => return Err("Thiếu chính sách chạy song song".into()),
    };
    Ok(
        json!({"status":status,"reason":new["status"],"new_dataset_required":status=="quarantined",
        "retain_incumbent":incumbent_valid,"approved":false,"count":new["count"],
        "rates":new["rates"],"opportunities":new["opportunities"],"scheduled":new["scheduled"],
        "main_cents":new["main_cents"],"standard_cents":new["standard_cents"],
        "net_holm":new["net"]["holm"],"gain_holm":new["gain"]["holm"]}),
    )
}

fn score(record: &V, start: u64, end: u64, margin: Option<i64>, bp: u64) -> Res<V> {
    let candidates = record["candidates"]
        .as_array()
        .filter(|a| !a.is_empty())
        .ok_or("Không có ứng viên")?;
    let delays: Vec<u64> = if let Some(delays) = record["policy"].get("delays_s") {
        serde_json::from_value(delays.clone()).map_err(|_| "Thiếu mức trễ")?
    } else {
        eligibility::DELAYS.to_vec()
    };
    let mut results = vec![];
    let mut tests = vec![];
    for (idx, config) in candidates.iter().enumerate() {
        let standard = config["standard_s"]
            .as_u64()
            .filter(|s| HORIZONS_S.contains(s))
            .ok_or("Sai chuẩn")?;
        let personal = config["personal_s"].as_u64();
        if personal.is_some_and(|s| !HORIZONS_S.contains(&s)) {
            return Err("Sai khung cá nhân".into());
        }
        for &delay in &delays {
            for stress in [false, true] {
                let mut opportunities = Opportunities::default();
                let days: Vec<_> = (start..end)
                    .map(|day| {
                        day_result(day, standard, personal, delay, stress, &mut opportunities)
                    })
                    .collect();
                let mut v = case(&days, margin, delay, stress);
                v["net_only"] = json!(stress && record["policy"]["cost_policy"] == COST_POLICY);
                v["candidate"] = json!(idx + 1);
                v["opportunities"] = opportunities.report();
                v["rates"] = eligibility::rates(&v, &record["policy"]["execution"]);
                for k in ["net", "gain"] {
                    if let Some(p) = v[k]["p"].as_f64() {
                        tests.push((p, (results.len(), k)))
                    }
                }
                results.push(v);
            }
        }
    }
    let size = results.len() * 2;
    holm(&mut tests, size);
    for &(p, (i, k)) in &tests {
        results[i][k]["holm"] = json!(p)
    }
    for v in &mut results {
        v["status"] = json!(verdict(v, margin, bp))
    }
    Ok(
        json!({"size":size,"computed":tests.len(),"cases":results,"approved":false,
        "live":false,"notify":false,"review_queue":[]}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn follow_up_keeps_membership_and_checks_only_passed_cells() {
        let record = json!({"dataset":dataset("BTCUSDT",2).unwrap(),"candidates":[{"standard_s":300,"personal_s":60}]});
        let mut assessed = score(&record, 32, 56, Some(1), 500).unwrap();
        // Inject a pass only at the test boundary. Never weaken the actual
        // selection threshold in order to force a positive demonstration.
        for row in assessed["cases"].as_array_mut().unwrap() {
            row["status"] = json!("insufficient")
        }
        attach_shadow(&mut assessed, &record, 2, Some(1), 500).unwrap();
        assert!(assessed.get("shadow_sample").is_none());
        assessed["cases"][0]["status"] = json!("sample_criteria_met");
        attach_shadow(&mut assessed, &record, 2, Some(1), 500).unwrap();
        assert_eq!(assessed["shadow_sample"]["first"], 30_000_025);
        let rows = assessed["cases"].as_array().unwrap();
        assert!(rows[1..].iter().all(|v| v.get("shadow").is_none()));
        let new = &rows[0]["shadow"];
        assert_eq!(new["approved"], false);
        assert_eq!(
            new["main_cents"],
            (30_000_024..30_000_048)
                .map(
                    |day| day_result(day, 300, Some(60), 1, false, &mut Opportunities::default())
                        [1]
                )
                .sum::<i64>()
        );
    }
    #[test]
    fn shadow_rejects_regression_and_never_promotes() {
        for (gain, expected) in [(1, "quarantined"), (2, "quarantined"), (3, "sample_passed")] {
            let mut v = case(&[[10, 10 + 10 * gain, 10]; 24], Some(2), 1, false);
            for k in ["net", "gain"] {
                v[k]["holm"] = json!(0.001);
            }
            v["status"] = json!(verdict(&v, Some(2), 500));
            for valid in [false, true] {
                let d = shadow_decision(&v, valid).unwrap();
                assert_eq!(d["status"], expected);
                assert_eq!(d["new_dataset_required"], gain <= 2);
                assert_eq!(d["retain_incumbent"], valid);
                assert_eq!(d["approved"], false);
            }
        }
        for status in ["no_pairs", "insufficient", "unconfirmed"] {
            assert_eq!(
                shadow_decision(&json!({"status":status}), true).unwrap()["status"],
                "inconclusive"
            );
        }
        assert!(shadow_decision(&json!({"status":"report_only"}), true).is_err());
    }
    #[test]
    fn adverse_gain_is_reported_but_only_positive_net_is_required() {
        let mut row = json!({"stress":true,"count":1,"net_only":true,"main_cents":2,"standard_cents":55,
           "net":{"up":9,"down":0,"holm":0.01},"gain":{"up":0,"down":9,"holm":1.0}});
        assert_eq!(verdict(&row, Some(1), 500), "sample_criteria_met");
        row["net"]["holm"] = json!(0.1);
        assert_eq!(verdict(&row, Some(1), 500), "unconfirmed");
        row["net_only"] = json!(false);
        assert_eq!(verdict(&row, Some(1), 500), "below_margin");
        row["net_only"] = json!(true);
        row["stress"] = json!(false);
        assert_eq!(verdict(&row, Some(1), 500), "below_margin");
    }

    #[test]
    fn strict_margin_and_positive_net_both_required() {
        let mut v = case(&[[10, 31, 10]; 24], Some(2), 1, false);
        assert_eq!(verdict(&v, None, 500), "report_only");
        assert_eq!(verdict(&v, Some(2), 500), "insufficient");
        v["net"]["holm"] = json!(0.001);
        v["gain"]["holm"] = json!(0.06);
        assert_eq!(verdict(&v, Some(2), 500), "unconfirmed");
        v["gain"]["holm"] = json!(0.04);
        assert_eq!(verdict(&v, Some(2), 500), "sample_criteria_met");
        v["main_cents"] = json!(720);
        assert_eq!(verdict(&v, Some(2), 500), "below_margin");
        v["main_cents"] = json!(0);
        v["standard_cents"] = json!(-5000);
        assert_eq!(verdict(&v, Some(2), 500), "nonpositive");
    }
    #[test]
    fn intervals_never_overlap() {
        let mut last = 28;
        for id in 1..100 {
            let d = dataset("XAUUSD", id).unwrap();
            assert_eq!(d["first"], last + 1);
            last = d["last"].as_u64().unwrap();
        }
    }
    #[test]
    fn alpha_is_never_implicit_in_manual_mode() {
        for a in [V::Null, json!(0), json!(10000), json!(1.4), json!(true)] {
            assert!(policy(&json!("rehearsal"), &a, &V::Null).is_err());
        }
        assert_eq!(
            policy(&json!("sample"), &V::Null, &V::Null).unwrap()["alpha_bp"],
            500
        );
        assert!(policy(&json!("live"), &json!(500), &V::Null).is_err());
    }
}
