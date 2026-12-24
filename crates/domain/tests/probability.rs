use trace_domain::evaluation::{probability::*, Basis, Direction};
fn target() -> Target {
    Target {
        symbol: "BTCUSDT".into(),
        source: "SIM_M3".into(),
        session: "M".into(),
        basis: Basis::Mid,
        method: Band::Fixed,
        rule: "M4-sim-2".into(),
        band_half_cents: 20,
        issued_ms: 3000,
        horizon_s: 5,
    }
}

#[test]
fn r10_three_class_example_and_other_possible_outcomes() {
    let t = target();
    let f = Forecast::new(t.clone(), 2900, [0.60, 0.25, 0.15]).unwrap();
    for (truth, expected, p) in [
        (Direction::Up, 0.245, 0.60_f64),
        (Direction::Flat, 0.945, 0.25),
        (Direction::Down, 1.145, 0.15),
    ] {
        let Assessment::Scored(score) = f.assess(&t, 8000, 8000, Some(truth)).unwrap() else {
            panic!()
        };
        assert!((score.brier - expected).abs() < 1e-12);
        assert!((score.log_loss + p.ln()).abs() < 1e-12);
    }
}
#[test]
fn absent_truth_is_not_flat_and_unverified_data_remains_pending() {
    let t = target();
    let f = Forecast::new(t.clone(), 3000, [0.1, 0.8, 0.1]).unwrap();
    assert_eq!(
        f.assess(&t, 7999, 8000, Some(Direction::Up)).unwrap(),
        Assessment::Waiting
    );
    assert_eq!(
        f.assess(&t, 8000, 8001, Some(Direction::Up)).unwrap(),
        Assessment::Waiting
    );
    assert_eq!(f.assess(&t, 8001, 8001, None).unwrap(), Assessment::Missing);
    assert!(f.assess(&t, 8000, 7999, Some(Direction::Up)).is_err());
}
#[test]
fn invalid_inputs_cannot_score() {
    for bad in [
        [0.4, 0.3, 0.2],
        [0.5, -0.1, 0.6],
        [1.0, f64::NAN, 0.0],
        [f64::INFINITY, 0., 0.],
    ] {
        assert!(Forecast::new(target(), 2999, bad).is_err());
    }
    assert!(Forecast::new(target(), 3001, [1., 0., 0.]).is_err());
    let f = Forecast::new(target(), 2900, [1., 0., 0.]).unwrap();
    assert_eq!(
        f.assess(&target(), 8000, 8000, Some(Direction::Down))
            .unwrap(),
        Assessment::Scored(Score {
            brier: 2.,
            log_loss: f64::INFINITY
        })
    );
}
#[test]
fn different_targets_never_share_a_score() {
    let f = Forecast::new(target(), 2999, [0.6, 0.25, 0.15]).unwrap();
    for changed in [
        Target {
            basis: Basis::Trade,
            ..target()
        },
        Target {
            method: Band::Adaptive,
            ..target()
        },
        Target {
            session: "M3".into(),
            ..target()
        },
        Target {
            rule: "other".into(),
            ..target()
        },
        Target {
            band_half_cents: 24,
            ..target()
        },
        Target {
            horizon_s: 3,
            ..target()
        },
        Target {
            issued_ms: 2000,
            ..target()
        },
        Target {
            symbol: "XAUUSD".into(),
            ..target()
        },
        Target {
            source: "SIM_QUOTE".into(),
            ..target()
        },
    ] {
        assert!(f
            .assess(&changed, 10000, 9000, Some(Direction::Flat))
            .is_err());
    }
}

#[test]
fn only_compare_like_for_like_issued_directions() {
    let up = |t| Forecast::new(t, 2900, [0.60, 0.25, 0.15]).unwrap();
    let down = |t| Forecast::new(t, 2900, [0.15, 0.25, 0.60]).unwrap();
    let f = up(target());
    let t = Target {
        basis: Basis::Trade,
        ..target()
    };
    assert_eq!(
        Forecast::compare(&f, &down(t.clone())).unwrap(),
        Comparison::Conflict {
            mid: Direction::Up,
            trade: Direction::Down
        }
    );
    assert_eq!(
        Forecast::compare(&f, &up(t.clone())).unwrap(),
        Comparison::Agreement(Direction::Up)
    );
    let tie = Forecast::new(t.clone(), 2900, [0.40, 0.20, 0.40]).unwrap();
    assert_eq!(Forecast::compare(&f, &tie).unwrap(), Comparison::Tied);
    for other in [
        target(),
        Target {
            session: "M3".into(),
            ..t.clone()
        },
        Target {
            horizon_s: 10,
            ..t.clone()
        },
        Target {
            band_half_cents: 22,
            ..t.clone()
        },
        Target {
            issued_ms: 4000,
            ..t.clone()
        },
        Target {
            method: Band::Adaptive,
            ..t.clone()
        },
        Target {
            rule: "v2".into(),
            ..t.clone()
        },
    ] {
        assert!(Forecast::compare(&f, &down(other)).is_err());
    }
    let a = up(Target {
        method: Band::Adaptive,
        ..target()
    });
    let b = up(Target {
        method: Band::Adaptive,
        band_half_cents: 22,
        ..t
    });
    assert_eq!(
        Forecast::compare(&a, &b).unwrap(),
        Comparison::Agreement(Direction::Up)
    );
}
