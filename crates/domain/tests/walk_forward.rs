use trace_domain::evaluation::walk_forward::{partition, Observation};
fn row(id: u64, issue: u64, end: u64) -> Observation {
    Observation {
        id,
        group: id,
        issue_ms: issue,
        inputs_ready_ms: issue,
        target_ms: end,
        verified_ms: Some(end),
    }
}

#[test]
fn purge_crossing_labels_and_late_verifications() {
    let rows = [
        row(1, 10, 50),
        row(2, 90, 120),
        Observation {
            verified_ms: Some(100),
            ..row(3, 70, 95)
        },
        Observation {
            verified_ms: None,
            ..row(4, 80, 90)
        },
        row(5, 100, 160),
        row(6, 190, 200),
        row(7, 220, 290),
        row(8, 300, 320),
    ];
    let plan = partition(&rows, &[100, 200, 300], 300).unwrap();
    assert_eq!(plan[0].train, [1]);
    assert_eq!(plan[0].score, [5]);
    assert_eq!(plan[0].purged, [2, 3, 4, 6]);
    assert_eq!(plan[1].train, [1, 2, 3, 5]);
    assert_eq!(plan[1].score, [7]);
    assert_eq!(plan[1].purged, [4, 6]);
}

#[test]
fn no_splitting_an_event_or_revealing_a_sealed_row() {
    let mut rows = vec![
        row(10, 1, 2),
        Observation {
            group: 10,
            ..row(11, 20, 24)
        },
        row(12, 40, 50),
        Observation {
            group: 12,
            ..row(13, 200, 250)
        },
        row(14, 20, 23),
    ];
    let plan = partition(&rows, &[20, 100, 200], 200).unwrap();
    assert!(plan[0].train.is_empty());
    assert_eq!(plan[0].score, [14]);
    assert_eq!(plan[0].purged, [10, 11, 12]);
    assert_eq!(plan[1].train, [10, 11, 14]);
    assert_eq!(plan[1].purged, [12]);
    rows.reverse();
    assert_eq!(plan, partition(&rows, &[20, 100, 200], 200).unwrap());
}

#[test]
fn reject_bad_clocks_duplicate_ids_and_fold_access_to_final_data() {
    for rows in [
        vec![row(1, 1, 10), row(1, 4, 7)],
        vec![row(1, 5, 5)],
        vec![Observation {
            inputs_ready_ms: 10,
            ..row(1, 5, 15)
        }],
        vec![Observation {
            verified_ms: Some(6),
            ..row(1, 5, 15)
        }],
    ] {
        assert!(partition(&rows, &[10, 20], 20).is_err());
    }
    for ends in [vec![], vec![10], vec![10, 10], vec![15, 10], vec![5, 21]] {
        assert!(partition(&[], &ends, 20).is_err());
    }
}

#[test]
fn two_hour_mock_clock_no_sample_leakage_across_three_horizons() {
    for h in [5, 300, 3600] {
        let rows: Vec<_> = (0..7200)
            .map(|t| row(t, t * 1000, (t + h) * 1000))
            .collect();
        let plan = partition(
            &rows,
            &[600000, 1800000, 3000000, 4200000, 5400000],
            5400000,
        )
        .unwrap();
        for f in plan {
            assert_eq!(f.train.len() as u64, (f.start_ms / 1000).saturating_sub(h));
            assert_eq!(
                f.score.len() as u64,
                ((f.end_ms - f.start_ms) / 1000).saturating_sub(h)
            );
            assert_eq!(
                f.train.len() + f.score.len() + f.purged.len(),
                (f.end_ms / 1000) as usize
            );
            assert!(f.train.iter().all(|id| (id + h) * 1000 < f.start_ms));
            assert!(f
                .score
                .iter()
                .all(|id| id * 1000 >= f.start_ms && (id + h) * 1000 < f.end_ms));
        }
    }
}
