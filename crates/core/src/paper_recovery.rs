//! T07 storage experiment only. Interrupt a disposable writer on both sides of COMMIT.
//! Use fixture inputs rather than persisting a production account schema before 124/125.
use crate::{json, Store, V};
use std::process::Command;
use trace_domain::paper::{Action, Book, Limits};

fn fixture() -> [V; 3] {
    [
        json!(["reserve", 1, 6, 450, 1000]),
        json!(["fill", 1, 2, 7]),
        json!(["mark", 1, 0, true]),
    ]
}
fn action(row: &V) -> Action {
    let u = |i: usize| row[i].as_u64().unwrap();
    let small = |i| u32::try_from(u(i)).unwrap();
    match row[0].as_str().unwrap() {
        "reserve" => Action::Reserve {
            symbol: small(1),
            steps: small(2),
            risk_per_step: u(3),
            collateral_per_step: u(4),
        },
        "fill" => Action::Fill {
            order: u(1),
            steps: small(2),
            fee: u(3),
        },
        "mark" => Action::Mark {
            day: small(1),
            floating: row[2].as_i64().unwrap(),
            reliable: row[3].as_bool().unwrap(),
        },
        _ => panic!("unknown fixture"),
    }
}
fn restore(store: &Store) -> Book {
    let mut account = Book::new(
        10000,
        1,
        Limits {
            position: 3000,
            portfolio: 3000,
            daily_loss: 5000,
        },
    )
    .unwrap();
    let last = store.get("paper-tail").unwrap().as_u64().unwrap();
    for n in 1..=last {
        let row = store.get(&format!("paper-{n}")).unwrap();
        account.apply(n, action(&row)).unwrap();
    }
    account
}
#[test]
fn restart_partial() {
    let _guard = crate::storage::STORE_PROCESS_TEST.lock().unwrap();
    const FLAG: &str = "TRACE_TEST_PAPER_WAL_TMP";
    if let Some(tmp) = std::env::var_os(FLAG) {
        let dir = std::path::PathBuf::from(tmp);
        let store = Store::new(&dir).unwrap();
        assert_eq!(restore(&store).reserved(), (2700, 6000));
        store
            .transaction(|| {
                store.put("paper-2", &fixture()[1])?;
                if dir.ends_with("before") {
                    std::process::exit(71);
                }
                store.put("paper-tail", &json!(2))
            })
            .unwrap();
        std::process::exit(72);
    }
    let base = std::env::temp_dir().join(format!(
        "trace-paper-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir(&base).unwrap();
    let mut results = Vec::new();
    for (phase, exit) in [("before", 71), ("after", 72)] {
        let dir = base.join(phase);
        {
            let store = Store::new(&dir).unwrap();
            assert!(Store::new(&dir).is_err());
            store
                .transaction(|| {
                    store.put("paper-1", &fixture()[0])?;
                    store.put("paper-tail", &json!(1))
                })
                .unwrap();
        }
        let status = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", "paper_recovery::restart_partial"])
            .env(FLAG, &dir)
            .output()
            .unwrap();
        assert_eq!(status.status.code(), Some(exit), "{status:?}");
        let store = Store::new(&dir).unwrap();
        let mut account = restore(&store);
        if phase == "before" {
            assert!(store.get("paper-2").unwrap().is_null());
            assert_eq!(account.fees(), 0);
            assert_eq!(account.position(1).unwrap().pending, 6);
        } else {
            assert_eq!(account.fees(), 7);
            assert_eq!(account.position(1).unwrap().pending, 4);
        }
        // The upstream replays the same fill after both failures.
        account.apply(2, action(&fixture()[1])).unwrap();
        account.apply(3, action(&fixture()[2])).unwrap();
        assert_eq!(account.balance(), 9993);
        assert_eq!(account.fees(), 7);
        assert_eq!(account.position(1).unwrap().filled, 2);
        assert_eq!(account.reserved(), (2700, 6000));
        results.push(account);
    }
    assert_eq!(results[0], results[1]);
    std::fs::remove_dir_all(base).unwrap();
}
