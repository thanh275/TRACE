use serde_json::json;
use trace_domain::{session::replay, Tape};

#[test]
fn first_known_quote_of_new_year_resets_only_the_local_day() {
    let mut tape = Tape::load("Q").unwrap();
    tape.start = "2026-12-31T16:59:59.600Z".into();
    let mut config = json!({
        "currency":"USD", "capital":100000, "fee":1, "zone":"Asia/Ho_Chi_Minh",
        "position":{"mode":"amount","value":2000},
        "portfolio":{"mode":"amount","value":2000},
        "daily":{"mode":"pct","value":1000}
    });
    let log = [
        json!({"at":20,"account":0,"kind":"reserve","steps":1,"risk":200}),
        json!({"at":20,"account":0,"kind":"fill","steps":1}),
    ];
    let before = replay(&tape, 260, &config, 20, &log).unwrap();
    assert_eq!(before["day"], 20261231);
    assert_eq!(before["daily_limits"][0], 10000);
    let after = replay(&tape, 480, &config, 20, &log).unwrap();
    assert_eq!(after["day"], 20270101);
    assert_eq!(after["daily_limits"], json!([9995, 10000, 10000]));
    assert_eq!(after["balances"][0]["filled"], 1);
    assert_eq!(before, replay(&tape, 260, &config, 20, &log).unwrap());
    config["zone"] = json!("Asia/Kuala_Lumpur");
    let same_day = replay(&tape, 480, &config, 20, &log).unwrap();
    assert_eq!(same_day["day"], 20270101);
    assert_eq!(same_day["daily_limits"][0], 10000);
}
