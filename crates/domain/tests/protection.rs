use serde_json::{json, Value as V};
use trace_domain::{session::replay, Tape};

fn fixture() -> (Tape, V, Vec<V>) {
    let mut t = Tape::load("Q").unwrap();
    // Vietnam midnight falls after the adverse mark at 480 ms and before 920 ms.
    t.start = "2026-12-31T16:59:59.400Z".into();
    let cfg = json!({"capital":100000,"currency":"USD","fee":0,"zone":"Asia/Ho_Chi_Minh",
        "position":{"mode":"amount","value":1000},"portfolio":{"mode":"amount","value":2000},
        "daily":{"mode":"amount","value":40}});
    let log = vec![
        json!({"at":20,"account":0,"kind":"reserve","steps":3,"risk":100}),
        json!({"at":20,"account":0,"kind":"fill","steps":1}),
    ];
    (t, cfg, log)
}

#[test]
fn daily_cancellation_is_not_reinstated_at_midnight() {
    let (t, c, mut log) = fixture();
    let before = replay(&t, 260, &c, 20, &log).unwrap();
    assert_eq!(before["balances"][0]["pending"], 2);
    assert_eq!(
        before["protection"][0]["curve"],
        json!([[20, 100000], [20, 99980], [260, 100020]])
    );
    assert_eq!(before["protection"][0]["underwater_ms"], 240);
    let hit = replay(&t, 480, &c, 20, &log).unwrap();
    let g = &hit["protection"][0];
    assert_eq!(g["cancelled"], 2);
    assert_eq!(g["events"][0]["at"], 480);
    assert_eq!(g["day_locked"], true);
    assert_eq!(hit["balances"][0]["filled"], 1);
    log.push(json!({"at":920,"account":0,"kind":"fill","steps":1}));
    let after = replay(&t, 920, &c, 20, &log).unwrap();
    let a = &after["protection"][0];
    assert_eq!(a["events"][1]["kind"], "day_end");
    assert_eq!(a["day_locked"], false);
    assert_eq!(a["cancelled"], 2);
    assert_eq!(after["balances"][0]["pending"], 0);
    assert_eq!(after["balances"][0]["filled"], 1);
    assert_eq!(after["balances"][0]["locked"], false);
    assert_eq!(after["protection"][1]["cancelled"], 0);
    assert_eq!(before, replay(&t, 260, &c, 20, &log).unwrap());
}

#[test]
fn exact_comparison_survives_recovery_day_roll_and_exit() {
    let (t, mut c, mut log) = fixture();
    // A drop of 60 from 100020 is below 0.06%, even if rounded to two decimals.
    c["drawdown_bps"] = json!(6);
    let almost = replay(&t, 480, &c, 20, &log).unwrap();
    assert_eq!(almost["protection"][0]["session_locked"], false);
    c["drawdown_bps"] = json!(5);
    let hit = replay(&t, 480, &c, 20, &log).unwrap();
    let g = &hit["protection"][0];
    assert_eq!(g["peak"], 100020);
    assert_eq!(g["max_fall_ppm"], 599);
    assert_eq!(g["session_locked"], true);
    assert_eq!(g["events"].as_array().unwrap().len(), 1);
    assert_eq!(g["events"][0]["daily"], true);
    assert_eq!(g["events"][0]["session"], true);
    assert_eq!(g["events"][0]["cancelled"], 2);
    log.push(json!({"at":1110,"account":0,"kind":"close"}));
    log.push(json!({"at":1110,"account":0,"kind":"reserve","steps":1,"risk":100}));
    let done = replay(&t, 1110, &c, 20, &log).unwrap();
    let g = &done["protection"][0];
    assert_eq!(g["day_locked"], false);
    assert_eq!(g["session_locked"], true);
    assert_eq!(g["events"][1]["locked"], true);
    assert_eq!(g["fall_ppm"], 0);
    assert_eq!(g["max_fall_ppm"], 599);
    assert_eq!(g["wins"], 1);
    assert_eq!(done["balances"][0]["locked"], true);
    assert_eq!(done["balances"][0]["pending"], 0);
    assert_eq!(done["balances"][0]["balance"], 100040);
    assert_eq!(done["balances"][1]["locked"], false);
}

#[test]
fn locking_at_entry_does_not_disable_automatic_exit() {
    let (t, mut c, mut log) = fixture();
    c["drawdown_bps"] = json!(2);
    c["daily"]["value"] = json!(1000);
    log[0] = json!({"at":20,"account":0,"kind":"reserve","steps":3,"stop":9970,"target":10050});
    let start = replay(&t, 20, &c, 20, &log).unwrap();
    assert_eq!(start["protection"][0]["cancelled"], 2);
    assert_eq!(start["protection"][0]["session_locked"], true);
    assert_eq!(start["balances"][0]["filled"], 1);
    let done = replay(&t, 1110, &c, 20, &log).unwrap();
    assert_eq!(done["balances"][0]["filled"], 0);
    assert_eq!(done["balances"][0]["locked"], true);
    assert_eq!(done["protection"][0]["events"][1]["reason"], "target");
    assert_eq!(done["protection"][0]["wins"], 1);
}

#[test]
fn one_stop_after_two_fills_is_one_loss_even_with_a_gap() {
    let (t, mut c, mut log) = fixture();
    c["fee"] = json!(1);
    c["daily"]["value"] = json!(65);
    c["loss_streak"] = json!(1);
    log[0] = json!({"at":20,"account":0,"kind":"reserve","steps":2,"stop":9990,"target":10080});
    log.push(log[1].clone());
    let done = replay(&t, 480, &c, 20, &log).unwrap();
    let g = &done["protection"][0];
    assert_eq!(g["losses"], 1);
    assert_eq!(g["warning"], true);
    assert_eq!(g["day_locked"], true);
    assert_eq!(g["events"][1]["reason"], "stop");
    assert_eq!(g["events"][1]["net"], -84);
    assert_eq!(g["events"][2]["kind"], "streak");
    assert_eq!(done["balances"][0]["fee"], 4);
}
