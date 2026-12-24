use serde_json::{json, Value as V};
use trace_domain::{
    exits::{compare, lock},
    Tape,
};

fn data() -> (Tape, V, V) {
    let mut t = Tape::load("Q").unwrap();
    t.duration = 6000;
    // Trigger at exactly +1R net of fees. Then two higher highs, a retrace and a gap.
    t.events = [
        1000, 980, 1100, 990, 1000, 1000, 1063, 1064, 1080, 1090, 1080, 970, 1200,
    ]
    .into_iter()
    .enumerate()
    .map(|(i, b)| json!({"known":i*250,"a":b,"b":b+10}))
    .collect();
    let cfg = json!({"currency":"USD","capital":100000,"fee":1,"position":{"mode":"amount","value":500},
        "portfolio":{"mode":"amount","value":400},"daily":{"mode":"amount","value":300}});
    let p = json!({"stop":960,"target":1150,"seconds":5,"activate":100,"gap":50,"window":5,"multiple":100});
    (t, cfg, p)
}

#[test]
fn trailing_uses_net_trigger_and_never_reopens_or_widens() {
    let (t, c, p) = data();
    let r = compare(&t, &c, &p, 250, 5250).unwrap();
    let a = &r["cases"][0];
    let tr = &a["rows"][4];
    assert_eq!(tr["risk"], 52);
    assert_eq!(
        tr["changes"],
        json!([{"at":1750,"peak":1064,"stop":1038},{"at":2000,"peak":1080,"stop":1054},{"at":2250,"peak":1090,"stop":1064}])
    );
    assert_eq!(tr["exit"]["bid"], 970);
    assert_eq!(tr["exit"]["net_step"], -42);
    assert_eq!(a["rows"][1]["exit"]["reason"], "target");
    assert_eq!(a["rows"][3]["stop"], 980);
    assert_eq!(a["rows"][3]["target"], 1100);
    assert_eq!(a["rows"][3]["exit"]["reason"], "stop");
    assert_eq!(a["rows"][3]["exit"]["net_step"], -42);
    assert_eq!(r["cases"][2]["status"], "expired");
    assert_eq!(r["cases"][3]["status"], "expired");
}

#[test]
fn no_knowledge_of_later_ticks_and_no_retroactive_pivots() {
    let (mut t, c, p) = data();
    let r = compare(&t, &c, &p, 250, 1500).unwrap();
    assert!(r["forecast"].get("end_mid2").is_none());
    assert_eq!(r["cases"][0]["history"]["last"], 1000);
    assert_eq!(r["cases"][0]["rows"][4]["changes"], json!([]));
    assert_eq!(r["cases"][1]["status"], "waiting");
    for x in &mut t.events[7..] {
        x["a"] = json!(1);
        x["b"] = json!(2)
    }
    assert_eq!(r, compare(&t, &c, &p, 250, 1500).unwrap());
    assert_eq!(
        r["cases"][0]["rows"][3]["target"],
        compare(&t, &c, &p, 250, 5250).unwrap()["cases"][0]["rows"][3]["target"]
    );
}

#[test]
fn missing_history_and_insufficient_funds_are_not_zero_returns() {
    let (t, mut c, mut p) = data();
    p["window"] = json!(6);
    let a = compare(&t, &c, &p, 250, 5250).unwrap();
    assert_eq!(a["cases"][0]["complete"], false);
    for i in [2, 3] {
        assert_eq!(
            a["cases"][0]["rows"][i],
            json!({"kind":if i==2{"vol"}else{"pivots"},"status":"history"})
        )
    }
    c["capital"] = json!(10);
    let a = compare(&t, &c, &p, 250, 5250).unwrap();
    assert!(a["cases"][0]["common"].is_null());
    assert!(a["cases"][0]["rows"][0].get("primary").is_none());
}

#[test]
fn input_guards_and_quote_quality() {
    let (mut t, c, p) = data();
    for (key, value) in [
        ("stop", 1000),
        ("target", 990),
        ("multiple", 0),
        ("gap", 0),
        ("activate", 10001),
        ("seconds", 10),
        ("window", 2),
    ] {
        let mut bad = p.clone();
        bad[key] = json!(value);
        assert!(lock(&t, 250, &bad).is_err());
    }
    t.events[6]["b"] = json!(0);
    assert!(compare(&t, &c, &p, 250, 1500).is_err());
    assert!(compare(&t, &c, &p, 250, 1250).is_ok());
}
