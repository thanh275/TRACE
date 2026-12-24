use trace_domain::paper::{Action::*, Book, Error::*, Limits};

fn book(capital: u64) -> Book {
    Book::new(
        capital,
        1,
        Limits {
            position: 3000,
            portfolio: 3000,
            daily_loss: 5000,
        },
    )
    .unwrap()
}
fn reserve(symbol: u32) -> trace_domain::paper::Action {
    Reserve {
        symbol,
        steps: 6,
        risk_per_step: 450,
        collateral_per_step: 1000,
    }
}
fn mark(day: u32, floating: i64) -> trace_domain::paper::Action {
    Mark {
        day,
        floating,
        reliable: true,
    }
}
#[test]
fn t01_separate_capital_and_t03_single_writer() {
    let mut a = book(10000);
    let mut b = book(3000);
    let c = a.clone();
    a.apply(1, reserve(1)).unwrap();
    assert_eq!(a.apply(2, reserve(2)), Err(Risk));
    assert_eq!(a.apply(3, reserve(1)), Err(PositionExists));
    assert_eq!(b.apply(1, reserve(1)), Err(Funds));
    assert_eq!(a.reserved(), (2700, 6000));
    assert_eq!(c.reserved(), (0, 0));
    a.apply(4, Cancel { order: 1 }).unwrap();
    assert_eq!(a.apply(2, reserve(2)), Err(Risk));
    assert_eq!(a.reserved(), (0, 0));
}
#[test]
fn t07_rebuild_by_replaying_partial_fill() {
    let log = [
        reserve(1),
        Fill {
            order: 1,
            steps: 2,
            fee: 7,
        },
        mark(1, 0),
    ];
    let mut a = book(10000);
    for (i, op) in log.into_iter().enumerate() {
        a.apply(i as u64 + 1, op).unwrap()
    }
    let mut resumed = book(10000);
    for (i, op) in log.into_iter().enumerate() {
        resumed.apply(i as u64 + 1, op).unwrap()
    }
    resumed.apply(2, log[1]).unwrap();
    assert_eq!(a, resumed);
    assert_eq!(resumed.apply(2, reserve(2)), Err(DuplicateId));
    assert_eq!(resumed.apply(5, reserve(1)), Err(OutOfSequence));
    assert_eq!(resumed.balance(), 9993);
    assert_eq!(resumed.fees(), 7);
    assert_eq!(resumed.reserved(), (2700, 6000));
    resumed.apply(4, Cancel { order: 1 }).unwrap();
    assert_eq!(resumed.reserved(), (900, 2000));
    assert_eq!(resumed.position(1).unwrap().filled, 2);
    assert_eq!(
        resumed.apply(
            5,
            Close {
                order: 1,
                steps: 3,
                gross: 1,
                fee: 9
            }
        ),
        Err(NoInventory)
    );
    assert_eq!(resumed.balance(), 9993);
}
#[test]
fn t09_loss_cancels_unfilled_keeps_exit_and_drawdown() {
    let mut a = book(10000);
    a.apply(1, reserve(1)).unwrap();
    a.apply(
        2,
        Fill {
            order: 1,
            steps: 2,
            fee: 0,
        },
    )
    .unwrap();
    assert!(a.reduce_only());
    a.apply(3, mark(1, -5000)).unwrap();
    assert_eq!(a.reserved(), (900, 2000));
    assert_eq!(a.apply(4, reserve(2)), Err(Locked));
    a.apply(
        5,
        Close {
            order: 1,
            steps: 2,
            gross: -7100,
            fee: 50,
        },
    )
    .unwrap();
    assert_eq!(a.balance(), 2850);
    assert!(a.reduce_only());
    a.apply(
        6,
        Mark {
            day: 2,
            floating: 0,
            reliable: false,
        },
    )
    .unwrap();
    assert!(a.reduce_only());
    a.apply(7, mark(2, 0)).unwrap();
    assert!(!a.reduce_only());
    assert_eq!(a.max_drawdown(), 7150);
    assert_eq!(a.apply(8, mark(1, 0)), Err(OutOfSequence));
    assert_eq!(a.apply(9, reserve(1)), Err(Funds));
}
#[test]
fn reduced_equity_and_overflow() {
    let mut a = book(6900);
    a.apply(
        1,
        Reserve {
            symbol: 1,
            steps: 1,
            risk_per_step: 100,
            collateral_per_step: 100,
        },
    )
    .unwrap();
    a.apply(
        2,
        Fill {
            order: 1,
            steps: 1,
            fee: 1,
        },
    )
    .unwrap();
    a.apply(3, mark(1, -1000)).unwrap();
    assert_eq!(a.apply(4, reserve(2)), Err(Funds));
    assert_eq!(
        a.apply(
            5,
            Reserve {
                symbol: 2,
                steps: u32::MAX,
                risk_per_step: u64::MAX,
                collateral_per_step: 1
            }
        ),
        Err(Risk)
    );
}
