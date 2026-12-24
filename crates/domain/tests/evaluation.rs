use serde_json::json;
use trace_domain::{evaluation::*, Tape};

fn sample(end: u64) -> Tape {
    let mut tape = Tape::load("L").unwrap();
    tape.events = vec![
        json!({"event":800,"known":900,"a":10000,"b":10001,"id":"base","seq":1}),
        json!({"event":950,"known":1001,"a":11234,"b":11235,"id":"late","seq":2}),
        json!({"event":1999,"known":2010,"a":end,"b":end+1,"id":"end","seq":3}),
        json!({"event":2001,"known":2002,"a":5000,"b":5010,"id":"future","seq":4}),
    ];
    tape
}

#[test]
fn all_horizons_use_elapsed_time_not_candles() {
    let tape = sample(10006);
    assert_eq!(HORIZONS_S.len(), 17);
    for h in HORIZONS_S {
        let t = Trial::issue(&tape, 1000, h, Basis::Mid, 200, 2).unwrap();
        assert_eq!(t.target_ms(), 1000 + h * 1000);
        assert_eq!(
            t.evaluate(t.target_ms() - 1, u64::MAX, true),
            Outcome::Pending
        );
    }
    for h in [0, 2, 61, u64::MAX] {
        assert_eq!(
            Trial::issue(&tape, 1000, h, Basis::Mid, 200, 2).err(),
            Some(Missing::Invalid)
        );
    }
    assert!(Trial::issue(&tape, u64::MAX, 1, Basis::Mid, 200, 2).is_err());
}
#[test]
fn late_arrival_never_rewrites_issue_or_leaks_later_events() {
    let tape = sample(10006);
    let t = Trial::issue(&tape, 1000, 1, Basis::Mid, 200, 2).unwrap();
    assert_eq!(t.start().price, 20001);
    assert_eq!(t.start().id, "base");
    assert_eq!(t.evaluate(2005, 1999, true), Outcome::Pending);
    assert_eq!(
        t.evaluate(2010, 2000, false),
        Outcome::Unscored(Missing::Closed)
    );
    let Outcome::Observed {
        end,
        direction,
        change,
    } = t.evaluate(2500, 2000, true)
    else {
        panic!()
    };
    assert_eq!(end.id, "end");
    assert_eq!(end.known_ms, 2010);
    assert_eq!(direction, Direction::Up);
    assert_eq!(change, 12);
}
#[test]
fn symmetric_neutral_band_includes_both_edges() {
    for (price, expected) in [
        (9998, Direction::Down),
        (9999, Direction::Flat),
        (10000, Direction::Flat),
        (10001, Direction::Flat),
        (10002, Direction::Up),
    ] {
        let tape = sample(price);
        let t = Trial::issue(&tape, 1000, 1, Basis::Mid, 200, 2).unwrap();
        assert!(
            matches!(t.evaluate(2010,2000,true),Outcome::Observed{direction,..} if direction==expected)
        );
    }
}
#[test]
fn no_channel_substitution() {
    for (id, supported) in [
        ("M1", [false, true]),
        ("M2", [true, false]),
        ("M3", [true, true]),
        ("M4", [false, false]),
        ("M5", [false, true]),
        ("M6", [true, false]),
        ("M", [true, true]),
    ] {
        let tape = Tape::load(id).unwrap();
        for (basis, ok) in [Basis::Mid, Basis::Trade].into_iter().zip(supported) {
            let t = Trial::issue(&tape, 45000, 5, basis, 250, 2);
            if ok {
                assert!(matches!(
                    t.unwrap().evaluate(50000, 50000, true),
                    Outcome::Observed { .. }
                ));
            } else {
                assert_eq!(t.err(), Some(Missing::Channel));
            }
        }
    }
}
#[test]
fn no_flat_label_on_stale_missing_or_crossed_quote() {
    let mut tape = sample(10006);
    assert_eq!(
        Trial::issue(&tape, 1000, 1, Basis::Mid, 199, 0).err(),
        Some(Missing::Stale)
    );
    let t = Trial::issue(&tape, 1000, 1, Basis::Mid, 200, 2).unwrap();
    assert_eq!(
        t.evaluate(2005, 2000, true),
        Outcome::Unscored(Missing::Stale)
    );
    tape.events[2]["b"] = json!(10000);
    let t = Trial::issue(&tape, 1000, 1, Basis::Mid, 200, 2).unwrap();
    assert_eq!(
        t.evaluate(2010, 2000, true),
        Outcome::Unscored(Missing::Invalid)
    );
    tape.events.truncate(1);
    let t = Trial::issue(&tape, 1000, 1, Basis::Mid, 2000, 2).unwrap();
    assert_eq!(
        t.evaluate(2010, 2000, true),
        Outcome::Unscored(Missing::Target)
    );
    let long = Trial::issue(&tape, 1000, 604800, Basis::Mid, u64::MAX, 0).unwrap();
    assert_eq!(
        long.evaluate(604801000, 604801000, true),
        Outcome::Unscored(Missing::Target)
    );
}

#[test]
fn explicit_target_ticks_cover_all_seventeen_horizons_without_waiting() {
    // Sparse endpoints only. This fixture makes no statement about an intervening path.
    let mut tape = Tape::load("M3").unwrap();
    let issue = 3000;
    tape.duration = issue + 604800000;
    tape.events.clear();
    for (i, h) in std::iter::once(0).chain(HORIZONS_S).enumerate() {
        let at = issue + h * 1000;
        tape.events.push(
            json!({"id":format!("v{i}"),"seq":i,"event":at-50,"known":at,
            "a":10050-i,"market":{"bid":9900+i,"ask":10100+i}}),
        );
    }
    for h in HORIZONS_S {
        for (basis, expect) in [(Basis::Trade, Direction::Down), (Basis::Mid, Direction::Up)] {
            let t = Trial::issue(&tape, issue, h, basis, 250, 0).unwrap();
            let at = t.target_ms();
            assert_eq!(t.evaluate(at - 1, at, true), Outcome::Pending);
            assert_eq!(t.evaluate(at, at - 1, true), Outcome::Pending);
            assert!(
                matches!(t.evaluate(at,at,true),Outcome::Observed{end,direction,..} if direction==expect && end.known_ms==at)
            );
        }
    }
}

#[test]
fn holes_in_past_do_not_erase_a_valid_fixed_label_or_use_the_other_basis() {
    use trace_domain::evaluation::labels::report;
    let mut tape = Tape::load("M3").unwrap();
    let reference = report(&tape, 8000, 5).unwrap();
    tape.events[7]["market"]["ask"] = json!(0);
    let damaged = report(&tape, 8000, 5).unwrap();
    let a = &reference["rows"][2];
    let b = &damaged["rows"][2];
    assert_eq!(a["trade"], b["trade"]);
    assert_eq!(a["mid"]["fixed"], b["mid"]["fixed"]);
    assert!(a["mid"]["adaptive"].is_string() && b["mid"]["adaptive"].is_null());
    assert_eq!(damaged["summary"]["all_four"], 0);
    tape.events[31]["a"] = json!(0);
    let bad = report(&tape, 8000, 5).unwrap();
    assert_eq!(bad["rows"][2]["trade"]["status"], "invalid");
    assert_eq!(bad["rows"][2]["mid"], b["mid"]);
}

#[test]
fn appending_or_revising_future_events_cannot_change_past_reports() {
    use trace_domain::evaluation::labels::report;
    let mut tape = Tape::load("M").unwrap();
    let reference = report(&tape, 8000, 5).unwrap();
    for r in &mut tape.events[32..] {
        r["a"] = json!(555);
        r["market"]["bid"] = json!(12);
        r["market"]["ask"] = json!(19);
    }
    assert_eq!(report(&tape, 8000, 5).unwrap(), reference);
    let later = report(&tape, 12000, 5).unwrap();
    for i in 0..3 {
        assert_eq!(reference["rows"][i], later["rows"][i]);
    }
    let origin = &reference["rows"][3]["mid"];
    assert!(origin["adaptive_band"].is_number());
    assert_eq!(
        origin["adaptive_band"],
        later["rows"][3]["mid"]["adaptive_band"]
    );
}
