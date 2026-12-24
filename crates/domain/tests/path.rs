use serde_json::json;
use trace_domain::{
    evaluation::{
        path::{First, ResultPath},
        Basis, Missing, Outcome, Trial,
    },
    Tape,
};

fn route(seq: [i64; 4]) -> Tape {
    let mut tape = Tape::load("M3").unwrap();
    tape.events.truncate(8);
    for (r, x) in tape.events[3..]
        .iter_mut()
        .zip(std::iter::once(0).chain(seq))
    {
        r["a"] = json!(10000 + x);
        r["market"]["bid"] = json!(9999 + x);
        r["market"]["ask"] = json!(10001 + x);
    }
    tape
}
fn trial(t: &Tape, basis: Basis) -> Trial<'_> {
    Trial::issue(t, 1000, 1, basis, 250, 2).unwrap()
}

#[test]
fn same_end_and_extrema_but_different_order() {
    for (seq, first) in [
        ([-12, 15, 3, 8], First::Lower),
        ([15, -12, 3, 8], First::Upper),
    ] {
        let t = route(seq);
        let run = trial(&t, Basis::Trade);
        let ResultPath::Complete(path) = run.sample_path(2000, 20, 20) else {
            panic!()
        };
        assert_eq!(path.first(), first);
        assert_eq!(path.long_mfe_mae(), (30, 24));
        assert_eq!(path.short_mfe_mae(), (24, 30));
        assert_eq!(path.samples, 4);
        assert!(matches!(
            run.evaluate(2000, 2000, true),
            Outcome::Observed { change: 16, .. }
        ));
    }
}
#[test]
fn missing_interior_cancels_only_path() {
    let mut t = route([1, 30, -10, 20]);
    t.events.remove(5);
    let run = trial(&t, Basis::Mid);
    assert!(matches!(
        run.evaluate(2000, 2000, true),
        Outcome::Observed { change: 40, .. }
    ));
    assert_eq!(run.sample_path(2000, 10, 10), ResultPath::Gap);
}
#[test]
fn no_leakage_and_exact_touch() {
    let t = route([2, 1, 2, 0]);
    let run = trial(&t, Basis::Mid);
    assert_eq!(run.sample_path(1999, 4, 4), ResultPath::Pending);
    let ResultPath::Complete(path) = run.sample_path(2000, 4, 4) else {
        panic!()
    };
    assert_eq!(path.first(), First::Upper);
    assert_eq!(path.peak.known_ms, 1250);
    assert_eq!(path.first_upper.unwrap().event_ms, 1200);
    assert_eq!(path.down, 0);
    let ResultPath::Complete(wide) = run.sample_path(2000, 5, 4) else {
        panic!()
    };
    assert_eq!(wide.first(), First::Neither);
}
#[test]
fn invalid_quote_and_unordered_events_do_not_create_hits() {
    let mut t = route([-3, 8, 9, 10]);
    t.events[5]["market"]["bid"] = json!(0);
    assert_eq!(
        trial(&t, Basis::Mid).sample_path(2000, 2, 2),
        ResultPath::Incomplete(Missing::Invalid)
    );
    assert!(matches!(
        trial(&t, Basis::Trade).sample_path(2000, 2, 2),
        ResultPath::Complete(_)
    ));
    t.events[5]["event"] = t.events[4]["event"].clone();
    assert_eq!(
        trial(&t, Basis::Trade).sample_path(2000, 2, 2),
        ResultPath::InvalidOrder
    );
}
