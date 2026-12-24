//! As-of macro releases for a selected symbol. Times are UTC milliseconds.
//! Fixed-point numbers use the scale declared by the series. No price direction.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Series<'a> {
    pub symbol: &'a str,
    pub release_id: &'a str,
    pub measure: &'a str,
    pub period: &'a str,
    pub unit: &'a str,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Fact<'a> {
    Survey(i64),
    Model(i64),
    Number {
        actual: i64,
        prior: Option<i64>,
        revised_prior: Option<i64>,
    },
    Statement(&'a str),
    Unconfirmed(&'a str),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Record<'a> {
    pub series: Series<'a>,
    pub source: &'a str,
    pub published: u64,
    pub received: u64,
    // Unconfirmed records never enter the verified set.
    pub verified: Option<u64>,
    pub fact: Fact<'a>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Gap {
    Survey(i128),
    Model(i128),
}

#[derive(Default, Debug)]
pub struct Snapshot<'a> {
    pub original: Option<Record<'a>>,
    pub latest: Option<Record<'a>>,
    pub reference: Option<Record<'a>>,
    pub original_gap: Option<Gap>,
    pub notices: Vec<Record<'a>>,
    pub conflict: bool,
}

pub fn snapshot<'a>(
    selected: Option<Series<'a>>,
    now: u64,
    show_unconfirmed: bool,
    records: &[Record<'a>],
) -> Snapshot<'a> {
    let mut result = Snapshot::default();
    let Some(key) = selected else { return result };
    let mut known = Vec::new();
    for &r in records {
        if r.series != key || r.source.is_empty() || r.published > r.received || r.received > now {
            continue;
        }
        if let Fact::Unconfirmed(_) = r.fact {
            if show_unconfirmed
                && !result
                    .notices
                    .iter()
                    .any(|n| n.source == r.source && n.fact == r.fact)
            {
                result.notices.push(r);
            }
        } else if r.verified.is_some_and(|t| r.received <= t && t <= now) {
            known.push(r);
        }
    }
    known.sort_by_key(|r| (r.published, r.verified, r.source));
    for &r in &known {
        if matches!(r.fact, Fact::Number { .. } | Fact::Statement(_)) {
            if let Some(last) = result.latest {
                if r.published == last.published {
                    if r.fact != last.fact {
                        result.conflict = true;
                    }
                    continue;
                }
            }
            result.original.get_or_insert(r);
            result.latest = Some(r);
        }
    }
    if result.conflict {
        return result;
    }
    if let Some(Record {
        fact: Fact::Number { actual, .. },
        published,
        ..
    }) = result.original
    {
        // Freeze the benchmark at publication, even if we received the number late.
        for survey in [true, false] {
            let mut chosen: Option<Record<'a>> = None;
            for &r in &known {
                if !r.verified.is_some_and(|t| t < published)
                    || !matches!(
                        (survey, r.fact),
                        (true, Fact::Survey(_)) | (false, Fact::Model(_))
                    )
                {
                    continue;
                }
                if chosen.is_some_and(|p| p.published == r.published && p.fact != r.fact) {
                    result.conflict = true;
                    return result;
                }
                chosen = Some(r);
            }
            if let Some(r) = chosen {
                result.reference = Some(r);
                result.original_gap = match r.fact {
                    Fact::Survey(x) => Some(Gap::Survey(i128::from(actual) - i128::from(x))),
                    Fact::Model(x) => Some(Gap::Model(i128::from(actual) - i128::from(x))),
                    _ => None,
                };
                break;
            }
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    const CPI: Series<'static> = Series {
        symbol: "XAUUSD",
        release_id: "demo",
        measure: "CPI MoM",
        period: "M1",
        unit: "bp",
    };
    fn item(fact: Fact<'static>, t: u64) -> Record<'static> {
        Record {
            series: CPI,
            source: "fixture",
            published: t,
            received: t + 1,
            verified: Some(t + 2),
            fact,
        }
    }
    fn number(actual: i64) -> Fact<'static> {
        Fact::Number {
            actual,
            prior: None,
            revised_prior: None,
        }
    }
    #[test]
    fn cpi_different_period_or_late_is_not_consensus() {
        let rows = [
            item(number(30), 20),
            item(Fact::Survey(22), 18),
            item(Fact::Model(25), 14),
            Record {
                series: Series {
                    period: "M0",
                    ..CPI
                },
                ..item(Fact::Survey(15), 10)
            },
        ];
        assert!(snapshot(Some(CPI), 21, false, &rows).original.is_none());
        assert_eq!(
            snapshot(Some(CPI), 22, false, &rows).original_gap,
            Some(Gap::Model(5))
        );
        assert!(snapshot(None, 23, false, &rows).latest.is_none());
        assert!(snapshot(
            Some(Series {
                symbol: "BTCUSDT",
                ..CPI
            }),
            40,
            true,
            &rows
        )
        .latest
        .is_none());
    }
    #[test]
    fn revision_preserves_payroll_release_and_gap() {
        let series = Series {
            measure: "NFP",
            unit: "jobs",
            ..CPI
        };
        let rows = [
            item(number(14), 40),
            item(Fact::Survey(145), 5),
            item(
                Fact::Number {
                    actual: 147,
                    prior: Some(98),
                    revised_prior: Some(91),
                },
                20,
            ),
        ]
        .map(|r| Record { series, ..r });
        let old = snapshot(Some(series), 41, false, &rows);
        let new = snapshot(Some(series), 42, false, &rows);
        assert_eq!(old.latest, new.original);
        assert_eq!(new.original_gap, Some(Gap::Survey(2)));
        assert_eq!(new.latest, Some(rows[0]));
    }
    #[test]
    fn statement_is_text_and_rumours_opt_in_only() {
        let series = Series {
            measure: "FOMC",
            unit: "text",
            ..CPI
        };
        let rows = [
            item(Fact::Unconfirmed("rumour"), 1),
            item(Fact::Unconfirmed("rumour"), 2),
            item(Fact::Statement("demo"), 10),
        ]
        .map(|r| Record { series, ..r });
        assert!(snapshot(Some(series), 20, false, &rows).notices.is_empty());
        let s = snapshot(Some(series), 20, true, &rows);
        assert_eq!(s.notices.len(), 1);
        assert_eq!(s.original, Some(rows[2]));
        assert_eq!(s.original_gap, None);
    }
    #[test]
    fn conflicting_values_block_comparison() {
        let rows = [
            item(number(1), 14),
            item(number(3), 14),
            item(Fact::Survey(0), 8),
        ];
        let s = snapshot(Some(CPI), 17, false, &rows);
        assert!(s.conflict && s.original_gap.is_none());
    }
}
