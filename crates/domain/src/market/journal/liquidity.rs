//! Historical spot buy then sell at the best displayed prices. No fills,
//! position sizing, or permission to trade are inferred from these estimates.
use super::{json, R, V};
use crate::market::fixed;
use std::collections::{BTreeMap, BTreeSet};

const SCALE: i128 = 100_000_000;
pub(super) fn cost(price: i64, qty: i64, fee: u64, buy: bool) -> i128 {
    let product = i128::from(price) * i128::from(qty);
    let amount = (product + if buy { SCALE - 1 } else { 0 }) / SCALE;
    let fees = (amount * i128::from(fee) + 999_999) / 1_000_000;
    if buy {
        amount + fees
    } else {
        amount - fees
    }
}

pub fn study(data: &V, req: &V, standard: u64, rule: &V) -> R<V> {
    let qty = fixed(&req["quantity"], false)?;
    let fee = req["fee_ppm"]
        .as_u64()
        .filter(|n| *n < 1_000_000)
        .ok_or("Nhập phí mỗi chiều")?;
    let h = req["horizon_s"]
        .as_u64()
        .filter(|n| crate::evaluation::HORIZONS_S.contains(n))
        .ok_or("Sai thời hạn")?;
    if data["partial"] != false || data["more"] != false || data["frame"]["stats"]["mismatch"] != 0
    {
        return Err("Phiên bị gián đoạn hoặc không khớp");
    }
    let breaks: BTreeSet<u64> =
        serde_json::from_value(data["breaks"].clone()).map_err(|_| "Thiếu mốc ngắt")?;
    let mut quotes = BTreeMap::<u64, [i64; 4]>::new();
    let mut trades = BTreeMap::<u64, i64>::new();
    for r in data["quotes"].as_array().ok_or("Thiếu báo giá")? {
        let q: [i64; 4] = serde_json::from_value(r[1].clone()).map_err(|_| "Sai báo giá")?;
        if q[0] >= q[2] || q.iter().any(|a| *a <= 0) {
            return Err("Sai báo giá");
        }
        quotes.insert(r[0].as_u64().ok_or("Thiếu giây")?, q);
    }
    if data["frame"]["stats"]["gap_count"] == 0 {
        for r in data["bars"].as_array().ok_or("Thiếu giá khớp")? {
            trades.insert(
                r[0].as_u64().ok_or("Thiếu giây")?,
                r[1][3].as_i64().ok_or("Thiếu giá")?,
            );
        }
    }
    let mut mid = [0u64; 3];
    let mut last = [0u64; 3];
    let mut run = [0u64; 2];
    let (mut executable, mut short_entry, mut short_exit, mut net) = (0, 0, 0, 0i128);
    let n = data["at"]
        .as_u64()
        .filter(|t| *t <= 4_200_000)
        .ok_or("Sai mốc")?
        / 1000;
    let bin = |a: i64, b: i64| {
        if a < b {
            0
        } else if a > b {
            1
        } else {
            2
        }
    };
    for s in 0..n {
        if breaks.contains(&s) {
            run = [0, 0];
            continue;
        }
        run[0] = if trades.contains_key(&s) {
            run[0] + 1
        } else {
            0
        };
        run[1] = if quotes.contains_key(&s) {
            run[1] + 1
        } else {
            0
        };
        if run[0] > h {
            last[bin(trades[&(s - h)], trades[&s])] += 1
        }
        if run[1] <= h {
            continue;
        }
        let entry = quotes[&(s - h)];
        let exit = quotes[&s];
        mid[bin(entry[0] + entry[2], exit[0] + exit[2])] += 1;
        if entry[3] < qty {
            short_entry += 1;
            continue;
        }
        if exit[1] < qty {
            short_exit += 1;
            continue;
        }
        executable += 1;
        net += cost(exit[0], qty, fee, false) - cost(entry[2], qty, fee, true);
    }
    let comparison = paired(&quotes, &breaks, n, [h, standard], qty, fee, rule)?;
    let avg = (executable > 0).then(|| (net / i128::from(executable)).to_string());
    Ok(
        json!({"trade":last,"mid":mid,"executable":executable,"short_entry":short_entry,
        "short_exit":short_exit,"avg_net_e8":avg,"quantity_e8":qty.to_string(),
        "horizon_s":h,"fee_ppm":fee,"approved":false,"method":"spot_top_only","comparison":comparison}),
    )
}

/// Equal-quantity diagnostic only. The two clocks start at the same
/// closed second. Later action never pushes the exit past its original target.
fn paired(
    quotes: &BTreeMap<u64, [i64; 4]>,
    breaks: &BTreeSet<u64>,
    n: u64,
    horizons: [u64; 2],
    qty: i64,
    fee: u64,
    rule: &V,
) -> R<V> {
    use crate::evaluation::{eligibility, HORIZONS_S};
    if !HORIZONS_S.contains(&horizons[1]) {
        return Err("Sai chuẩn");
    }
    let delays: Vec<u64> =
        serde_json::from_value(rule["delays"].clone()).map_err(|_| "Sai mức trễ")?;
    let span = horizons[0].max(horizons[1]);
    let mut run = 0;
    let mut starts = vec![];
    for s in 0..n {
        if breaks.contains(&s) || !quotes.contains_key(&s) {
            run = 0;
            continue;
        }
        run += 1;
        if run > span {
            starts.push(s - span)
        }
    }
    let mut rows = vec![];
    for delay in delays {
        let mut executed = [0_u64; 2];
        let mut missed_entry = [0_u64; 2];
        let mut missed_exit = [0_u64; 2];
        let mut expired = [0_u64; 2];
        let mut common = 0_u64;
        let mut delta = 0_i128;
        for &start in &starts {
            let mut pair = [None, None];
            for (i, h) in horizons.iter().enumerate() {
                if delay >= *h {
                    expired[i] += 1;
                    continue;
                }
                let entry = quotes[&(start + delay)];
                let exit = quotes[&(start + h)];
                if entry[3] < qty {
                    missed_entry[i] += 1;
                    continue;
                }
                if exit[1] < qty {
                    missed_exit[i] += 1;
                    continue;
                }
                executed[i] += 1;
                pair[i] = Some(cost(exit[0], qty, fee, false) - cost(entry[2], qty, fee, true));
            }
            if let [Some(a), Some(b)] = pair {
                common += 1;
                delta += a - b;
            }
        }
        let side = |i: usize| {
            json!({"intent":starts.len(),"executed":executed[i],
            "expired":expired[i],"short_entry":missed_entry[i],"short_exit":missed_exit[i]})
        };
        let average = (common > 0).then(|| (delta / i128::from(common)).to_string());
        let mut row = json!({"delay_s":delay,"scheduled":n.saturating_sub(span),"count":common,
            "opportunities":{"valid":starts.len(),"main":side(0),"standard":side(1)},
            "delta_net_e8":average});
        row["rates"] = eligibility::rates(&row, rule);
        rows.push(row)
    }
    Ok(json!({"standard_s":horizons[1],"cases":rows,"eligible":false}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn same_entries_different_exit_liquidity_and_expired_target() {
        let mut quotes: BTreeMap<_, _> = (0..9)
            .map(|s| (s, [100_000_000, 10, 101_000_000, 10]))
            .collect();
        quotes.get_mut(&3).unwrap()[1] = 5;
        quotes.get_mut(&8).unwrap()[0] = 100_500_000;
        let rules = json!({"delays":[1,3,5,10],"main_bp":7500,"standard_bp":10000});
        let r = paired(&quotes, &BTreeSet::new(), 9, [3, 5], 10, 0, &rules).unwrap();
        let one = &r["cases"][0];
        assert_eq!(one["count"], 3);
        assert_eq!(one["opportunities"]["main"]["short_exit"], 1);
        assert_eq!(one["opportunities"]["standard"]["executed"], 4);
        assert_eq!(one["rates"]["main"], true);
        assert_eq!(r["cases"][1]["opportunities"]["main"]["expired"], 4);
        assert!(r["cases"][1]["delta_net_e8"].is_null());
        let broken = paired(&quotes, &BTreeSet::from([4]), 9, [3, 5], 10, 0, &rules).unwrap();
        assert_eq!(broken["cases"][0]["opportunities"]["valid"], 0);
        assert!(broken["cases"][0]["rates"]["main"].is_null());
    }
}
