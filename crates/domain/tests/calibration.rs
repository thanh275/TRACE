use trace_domain::evaluation::{
    probability::{
        calibration::{Calibration, Counts},
        Band, Forecast, Target,
    },
    Basis, Direction,
};

fn target(s: u64) -> Target {
    Target {
        symbol: "BTCUSDT".into(),
        source: "SIM_M3".into(),
        session: "M".into(),
        basis: Basis::Mid,
        method: Band::Fixed,
        rule: "paired-demo-v1".into(),
        band_half_cents: 20,
        issued_ms: 1000 * s,
        horizon_s: 5,
    }
}
fn add(
    c: &mut Calibration,
    t: Target,
    verified: u64,
    label: Option<Direction>,
) -> Result<(), String> {
    let f = Forecast::new(t.clone(), t.issued_ms, [0.60, 0.20, 0.20])?;
    c.observe(&f, &t, verified, label).map(|_| ())
}

#[test]
fn separate_each_class_even_at_identical_probability() {
    let mut c = Calibration::at(120000);
    for s in 1..=120 {
        let truth = match s % 5 {
            0 => Direction::Down,
            1 => Direction::Flat,
            _ => Direction::Up,
        };
        add(&mut c, target(s), (s + 5) * 1000, Some(truth)).unwrap();
    }
    let v = c.coverage();
    assert_eq!((v.scored, v.waiting, v.missing), (115, 5, 0));
    assert_eq!((v.non_overlapping, v.covered_ms), (23, 119000));
    assert_eq!(
        c.counts(Direction::Up, 0.60),
        Some(&Counts {
            observations: 115,
            occurred: 69
        })
    );
    for class in [Direction::Flat, Direction::Down] {
        assert_eq!(
            c.counts(class, 0.20),
            Some(&Counts {
                observations: 115,
                occurred: 23
            })
        );
    }
    assert!(c.counts(Direction::Up, 0.20).is_none());
    assert!(c.counts(Direction::Up, -0.60).is_none());
}
#[test]
fn gaps_unverified_labels_and_wrong_scope_do_not_add_time() {
    let mut c = Calibration::at(20000);
    let truth = Some(Direction::Down);
    add(&mut c, target(1), 6000, truth).unwrap();
    for t in [
        target(1),
        target(0),
        target(21),
        Target {
            basis: Basis::Trade,
            ..target(2)
        },
        Target {
            band_half_cents: 40,
            ..target(2)
        },
        Target {
            horizon_s: 3,
            ..target(2)
        },
    ] {
        assert!(add(&mut c, t, 9000, truth).is_err());
    }
    add(&mut c, target(2), 7000, None).unwrap();
    add(&mut c, target(6), 11000, truth).unwrap();
    add(&mut c, target(12), 17000, truth).unwrap();
    add(&mut c, target(15), 20001, truth).unwrap();
    let v = c.coverage();
    assert_eq!(
        (
            v.scored,
            v.waiting,
            v.missing,
            v.non_overlapping,
            v.covered_ms
        ),
        (3, 1, 1, 3, 15000)
    );
    assert_eq!(c.counts(Direction::Down, 0.20).unwrap().occurred, 3);
}

#[test]
fn a_shared_leader_requires_two_confirmations() {
    use trace_domain::evaluation::horizons::{paired_notice, Verdict::*};
    let pool = [
        Confirmed(300),
        Confirmed(900),
        Leaders(vec![300, 900]),
        Insufficient,
        Disabled,
    ];
    for a in &pool {
        for b in &pool {
            let card = paired_notice(a, b).unwrap();
            let same = matches!(a, Confirmed(_)) && a == b;
            assert_eq!(card["common_s"].is_number(), same);
            if same {
                assert_eq!(card["common_s"], card["mid"]["seconds"]);
            }
        }
    }
    for bad in [
        Confirmed(7),
        Leaders(vec![300, 300]),
        Leaders(vec![300]),
        Leaders(vec![300, 7]),
    ] {
        assert!(paired_notice(&bad, &Confirmed(300)).is_err());
    }
}
