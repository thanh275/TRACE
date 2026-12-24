use serde_json::{json, Value as V};
use trace_domain::{session::research::run, Tape};

fn data() -> (Tape, V, V) {
    let mut tape = Tape::load("L").unwrap();
    tape.duration = 80000;
    tape.events = (0..=80)
        .map(|i| json!({"known":i*1000,"a":1000,"b":1010}))
        .collect();
    let cfg = json!({"currency":"USD","capital":100000,"fee":1,"position":{"mode":"amount","value":500},
        "portfolio":{"mode":"amount","value":400},"daily":{"mode":"amount","value":300}});
    let p = json!({"mode":"fixture","steps":1,"distance":40,"extra":3});
    (tape, cfg, p)
}

#[test]
fn future_prices_cannot_rewrite_a_visible_signal_or_a_wallet() {
    let (mut t, c, p) = data();
    for mode in ["fixture", "trend"] {
        let mut plan = p.clone();
        plan["mode"] = json!(mode);
        let prior = run(&t, &c, &plan, 5000, 9200, Some(5)).unwrap();
        for row in &mut t.events[10..] {
            row["a"] = json!(row["a"].as_u64().unwrap() - 2);
            row["b"] = json!(row["b"].as_u64().unwrap() - 2);
        }
        assert_eq!(run(&t, &c, &plan, 5000, 9200, Some(5)).unwrap(), prior);
        assert_eq!(prior["signals"].as_array().unwrap().len(), 2);
        assert_eq!(prior["cases"][0]["accounts"].as_array().unwrap().len(), 6);
        assert!(prior["signals"][0]["base"]["trade"].is_null());
    }
}

#[test]
fn locked_book_still_exits_at_observed_bid_after_gap() {
    let (mut t, mut c, p) = data();
    c["drawdown_bps"] = json!(1);
    t.events[8]["a"] = json!(900);
    let r = run(&t, &c, &p, 5000, 80000, None).unwrap();
    let a = &r["cases"][0]["accounts"][1];
    assert_eq!(a["guard"]["session_locked"], true);
    assert_eq!(a["events"][1]["kind"], "stop");
    assert_eq!(a["events"][1]["bid"], 900);
    assert_eq!(a["net"], -112);
    assert!(a["open"].is_null());
    assert!(a["events"]
        .as_array()
        .unwrap()
        .iter()
        .any(|e| e["kind"] == "locked"));
}

#[test]
fn stress_may_exceed_capacity_without_affecting_the_main_book() {
    let (t, c, mut p) = data();
    let a = run(&t, &c, &p, 5000, 80000, None).unwrap();
    p["extra"] = json!(150);
    let b = run(&t, &c, &p, 5000, 80000, None).unwrap();
    for i in 0..4 {
        let books = &b["cases"][i]["accounts"];
        assert_eq!(a["cases"][i]["accounts"][1], books[1]);
        assert_eq!(books[3]["events"][0]["kind"], "capacity");
        assert_eq!(books[3]["net"], 0);
        assert_eq!(books[0]["events"][0]["kind"], "unset");
    }
}

#[test]
fn delayed_signal_cannot_reopen_after_its_position_stopped() {
    let (mut t, c, p) = data();
    t.events[9]["a"] = json!(850);
    let r = run(&t, &c, &p, 5000, 10000, None).unwrap();
    let a = &r["cases"][0]["accounts"][1];
    assert_eq!(a["events"][1]["kind"], "stop");
    assert_eq!(a["events"][2]["kind"], "stale");
    assert!(a["open"].is_null());
    assert_eq!(a["net"], -162);
}

#[test]
fn missing_exact_target_is_not_a_forecast_hit() {
    let (mut t, c, p) = data();
    t.events.remove(10);
    let r = run(&t, &c, &p, 5000, 12000, Some(5)).unwrap();
    let scores = r["signals"][0]["scores"].as_array().unwrap();
    assert_eq!(
        scores.iter().find(|s| s["h"] == 5).unwrap(),
        &json!({"h":5,"status":"missing"})
    );
    assert!(run(&t, &c, &p, 20001, 70000, None).is_err());
}

use trace_domain::session::research::series;

#[test]
fn rolling_book_cannot_reset_intraday_lock_while_control_starts_fresh() {
    let (mut t, mut c, p) = data();
    c["daily"]["value"] = json!(100);
    t.events[8]["a"] = json!(900);
    let report = series::run(&t, &c, &p, 5000, 65000, None).unwrap();
    let parts = &report["cases"][0]["sessions"];
    let first = &parts[0]["carry"]["accounts"]["main"];
    let rolled = &parts[1]["carry"]["accounts"]["main"];
    assert_eq!(first["day_lock"], true);
    assert_eq!(rolled["start"], 99888);
    assert_eq!(rolled["day_lock"], true);
    assert_eq!(rolled["buys"], 0);
    // Gold has only the mid vote, so +15 s also opens a position.
    assert_eq!(parts[1]["reset"]["accounts"]["main"]["buys"], 2);
    assert_eq!(parts[1]["reset"]["accounts"]["main"]["start"], 100000);
}

#[test]
fn capacity_moves_after_a_loss_only_in_the_rolling_account() {
    let (t, mut c, mut p) = data();
    c["capital"] = json!(2022);
    p["steps"] = json!(2);
    let report = series::run(&t, &c, &p, 5000, 65000, None).unwrap();
    let parts = &report["cases"][0]["sessions"];
    let second = &parts[1];
    assert_eq!(parts[0]["carry"]["accounts"]["main"]["net"], -24);
    assert_eq!(second["reset"]["accounts"]["main"]["buys"], 1);
    assert_eq!(second["carry"]["accounts"]["main"]["buys"], 0);
    let test = &second["carry"]["accounts"]["reduced"];
    assert_eq!(test["reduced"][0]["steps"], 1);
    assert_eq!(test["reduced"][0]["requested"], 2);
    assert_eq!(test["reduced"][0]["at"], 36000);
    assert_eq!(test["reduced"][1]["at"], 51000);
    assert_eq!(test["reduced"][1]["steps"], 1);
    assert_eq!(test["net"], -24);
    assert_eq!(test["fees"], 4);
}

#[test]
fn original_and_series_prefix_never_depend_on_later_ticks() {
    let (mut t, c, p) = data();
    let before = series::run(&t, &c, &p, 5000, 34999, Some(1)).unwrap();
    assert_eq!(before["cases"][0]["sessions"], json!([]));
    let first = series::run(&t, &c, &p, 5000, 35000, Some(1)).unwrap();
    for e in &mut t.events[36..] {
        e["a"] = json!(1210);
        e["b"] = json!(1220);
    }
    assert_eq!(
        first,
        series::run(&t, &c, &p, 5000, 35000, Some(1)).unwrap()
    );
    let end = series::run(&t, &c, &p, 5000, 80000, Some(1)).unwrap();
    for i in 0..4 {
        assert_eq!(
            first["cases"][i]["sessions"][0],
            end["cases"][i]["sessions"][0]
        );
        assert_eq!(end["cases"][i]["sessions"].as_array().unwrap().len(), 2);
    }
}

#[test]
fn zero_capacity_cannot_produce_a_partial_or_a_fictitious_pair() {
    let (t, mut c, mut p) = data();
    c["position"]["value"] = json!(41);
    p["steps"] = json!(3);
    let report = series::run(&t, &c, &p, 5000, 80000, None).unwrap();
    let w = &report["cases"][0]["whole"];
    assert_eq!(w["paired"]["delta"], V::Null);
    assert_eq!(w["accounts"]["reduced"]["buys"], 0);
    assert_eq!(w["accounts"]["reduced"]["reduced"], json!([]));
    assert_eq!(w["accounts"]["reduced"]["fees"], 0);
    assert_eq!(w["accounts"]["personal"]["status"], "unset");
}

#[test]
fn nontrading_direction_and_independent_horizon_are_separate() {
    let (t, c, p) = data();
    let report = series::run(&t, &c, &p, 5000, 80000, None).unwrap();
    let first = &report["signals"][0];
    assert_eq!(first["candidate"]["mid"], -1);
    assert_eq!(first["h"], 15);
    assert_eq!(first["own_h"], 3);
    assert_eq!(report["signals"][1]["own_h"], 10);
    assert_eq!(report["signals"][6]["own_h"], 0);
    let books = &report["cases"][0]["whole"]["accounts"];
    assert!(books.get("trade").is_none());
    assert_ne!(books["candidate"]["buys"], books["adaptive"]["buys"]);
}
