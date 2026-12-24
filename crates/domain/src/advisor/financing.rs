// Isolated paper accounts. No exchange settings, transfers or real orders.
use super::*;
use chrono::{DateTime, Datelike, Timelike, Utc};

// BTCUSDT USD-M snapshot from Binance's June 2025 notice. Each bracket
// applies to the incremental amount only (equivalent to subtracting cum).
fn maintenance(t: &V, n: f64) -> Option<f64> {
    if let Some(pct) = t["maintenancePct"].as_f64() {
        return Some(n * pct / 100.);
    }
    if t["symbol"] != "BTCUSDT" {
        return None;
    }
    let (mut floor, mut total) = (0., 0.);
    for (cap, bp) in [
        (300000., 40.),
        (800000., 50.),
        (3000000., 65.),
        (12000000., 100.),
        (70000000., 200.),
        (100000000., 250.),
        (230000000., 500.),
        (480000000., 1000.),
        (600000000., 1250.),
        (800000000., 1500.),
        (1200000000., 2500.),
        (1800000000., 5000.),
    ] {
        total += (n.min(cap) - floor) * bp / 10000.;
        if n <= cap {
            return Some(total);
        }
        floor = cap;
    }
    None
}

// Ordinary Pro FX & metals rollover. US daylight saving time has
// already switched at 21/22 UTC on the transition Sundays.
fn nights(at: u64, code: &str) -> u32 {
    let Some(d) = DateTime::<Utc>::from_timestamp(at as i64, 0) else {
        return 0;
    };
    let day = d.weekday().number_from_monday();
    let sunday = d.day() as i32 - (day % 7) as i32;
    let summer = match d.month() {
        3 => sunday >= 8,
        4..=10 => true,
        11 => sunday < 1,
        _ => false,
    };
    if day > 5 || d.minute() != 0 || d.hour() != if summer { 21 } else { 22 } {
        return 0;
    }
    if day == if code == "USDCAD" { 4 } else { 3 } {
        3
    } else {
        1
    }
}

pub(super) fn advance(p: &mut Position, tab: &V, b: Bar, row: &V) -> Result<(), &'static str> {
    let um = match tab["product"].as_str() {
        Some("futures") => true,
        Some("metal" | "forex") => false,
        _ => return Ok(()),
    };
    if p.margin <= 0. {
        return Err("Thiếu ký quỹ gốc");
    }
    let long = p.side > 0.;
    let held = b.t > p.issued;
    let (open, worst, flow, units) = if um {
        let m = row[7]
            .as_array()
            .filter(|v| v.len() == 4 || v.len() == 6)
            .ok_or("Thiếu Mark Price M1")?;
        let val = |i: usize| m[i].as_f64().ok_or("Thiếu dữ liệu hợp đồng");
        let (rate, price) = if held {
            if m.len() != 6 {
                return Err("Chưa xác minh funding");
            }
            (val(4)?, val(5)?)
        } else {
            (0., 0.)
        };
        (
            val(0)?,
            val(if long { 2 } else { 1 })?,
            -p.side * p.qty * price * rate,
            u64::from(price > 0.),
        )
    } else {
        let count = if held {
            nights(b.t, tab["symbol"].as_str().unwrap_or(""))
        } else {
            0
        };
        let cost = if count > 0 {
            let per = tab[if long { "swapLong" } else { "swapShort" }]
                .as_f64()
                .ok_or("Chưa xác nhận swap qua đêm")?;
            per * p.qty * count as f64 / if tab["symbol"] == "XAUUSD" { 100. } else { 1. }
        } else {
            0.
        };
        (b.o, if long { b.l } else { b.h }, cost, count as u64)
    };
    let mm = |x: f64| {
        if um {
            maintenance(tab, x * p.qty).ok_or("Thiếu bậc ký quỹ duy trì")
        } else {
            Ok(0.)
        }
    };
    for (e, early) in [(&mut p.fixed, false), (&mut p.managed, p.early)] {
        if e.price.is_some() {
            continue;
        }
        e.carry += flow;
        e.units += units;
        let balance = p.collateral + e.carry;
        let equity = |x: f64| balance + p.qty * p.side * (x - p.entry);
        e.maintenance = mm(worst)?;
        if !um && equity(worst) <= 0.30 * p.margin {
            e.warned = true;
        }
        if equity(worst) > e.maintenance {
            continue;
        }
        let at_open = equity(open) <= mm(open)?;
        let stop = if long { b.l <= e.stop } else { b.h >= e.stop };
        let target = if long {
            b.h >= p.target
        } else {
            b.l <= p.target
        };
        // Contract SL/TP and Mark can diverge. M1 cannot resolve their order.
        if stop || target || early {
            return Err("Chưa rõ thứ tự thoát và thanh lý trong M1");
        }
        let (mut safe, mut hit) = (open, worst);
        if at_open {
            hit = open
        } else {
            for _ in 0..54 {
                let mid = (safe + hit) / 2.;
                if equity(mid) <= mm(mid)? {
                    hit = mid
                } else {
                    safe = mid
                }
            }
        }
        e.maintenance = mm(hit)?;
        e.price = Some(hit);
        e.when = b.t + 60;
        e.reason = if um {
            "Thanh lý ước tính"
        } else {
            "Stop out ước tính"
        }
        .into();
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample(side: f64) -> Position {
        Position {
            issued: 60,
            entry: 100.,
            qty: 2.,
            side,
            margin: 20.,
            collateral: 20.,
            target: 100. + side * 30.,
            fixed: Exit {
                stop: 100. - side * 25.,
                ..Default::default()
            },
            managed: Exit {
                stop: 100. - side * 25.,
                ..Default::default()
            },
            ..Default::default()
        }
    }
    #[test]
    fn settlement_and_mark() {
        let t = json!({"product":"futures","symbol":"BTCUSDT"});
        assert_eq!(maintenance(&t, 400000.), Some(1700.));
        let r = json!([
            120,
            100,
            101,
            99,
            100,
            1,
            1,
            [100, 101, 99, 100, 0.001, 100]
        ]);
        let b = Bar::parse(&r).unwrap();
        let mut p = sample(-1.);
        p.fixed.price = Some(101.);
        advance(&mut p, &t, b, &r).unwrap();
        assert_eq!((p.fixed.carry, p.managed.carry), (0., 0.2));
        let mut p = sample(1.);
        assert!(advance(&mut p, &t, b, &V::Null).is_err());
        let r = json!([
            120,
            100,
            101,
            99,
            100,
            1,
            1,
            [100, 101, 86, 100, 0.001, 100]
        ]);
        advance(&mut p, &t, b, &r).unwrap();
        assert_eq!(p.fixed.carry, -0.2);
        assert!((p.fixed.price.unwrap() - 90.1 / 0.996).abs() < 1e-8);
        let mut pair = Pair {
            position: Some(sample(1.)),
            ..Default::default()
        };
        pair.tick(b, &t, 0., &r);
        assert_eq!(pair.settled, 1);
        assert!((pair.fixed - ((90.1 / 0.996 - 100.) * 2. - 0.2)).abs() < 1e-8);
    }
    #[test]
    fn rollover() {
        let at = |s: &str| DateTime::parse_from_rfc3339(s).unwrap().timestamp() as u64;
        let t = at("2026-12-16T22:00:00Z");
        assert_eq!(nights(t, "XAUUSD"), 3);
        assert_eq!(nights(t, "USDCAD"), 1);
        assert_eq!(nights(at("2026-07-01T21:00:00Z"), "XAUUSD"), 3);
        assert_eq!(nights(at("2026-07-04T21:00:00Z"), "XAUUSD"), 0);
        let tab = json!({"product":"metal","symbol":"XAUUSD","swapLong":-5.});
        let mut p = sample(1.);
        let b = Bar {
            t,
            o: 100.,
            h: 101.,
            l: 92.,
            c: 100.,
            ..Default::default()
        };
        advance(&mut p, &tab, b, &V::Null).unwrap();
        assert_eq!(p.fixed.carry, -0.3);
        assert!(p.fixed.warned);
        let mut p = sample(-1.);
        assert!(advance(&mut p, &tab, b, &V::Null).is_err());
        advance(
            &mut p,
            &tab,
            Bar {
                t: t + 60,
                h: 112.,
                ..b
            },
            &V::Null,
        )
        .unwrap();
        assert_eq!(p.fixed.price, Some(110.));
    }
}
