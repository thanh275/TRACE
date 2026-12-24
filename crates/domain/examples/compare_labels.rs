//! Synthetic sensitivity check only. Every constant below is local to this fixture.
use trace_domain::{evaluation::*, Tape};
fn main() {
    let tape = Tape::load("M").unwrap();
    let end = 120_000u64;
    let horizon = 5;
    let mut n = 0;
    let mut different = 0;
    let mut band_changed = 0;
    let mut example = false;
    let mut counts = [[0u32; 3]; 3];
    println!("SIM_M3 BTCUSDT | horizon 5s | each second from 1s through 115s | age cap 250ms | bands 0 and 0.10 USDT");
    for issue in (1000..=end - horizon * 1000).step_by(1000) {
        let label = |basis, band| {
            let t = Trial::issue(&tape, issue, horizon, basis, 250, band).unwrap();
            let Outcome::Observed { end, direction, .. } =
                t.evaluate(t.target_ms(), t.target_ms(), true)
            else {
                panic!("missing outcome at {issue}")
            };
            (direction, t.start().price, end.price)
        };
        let mid = label(Basis::Mid, 0);
        let trade = label(Basis::Trade, 0);
        let neutral = label(Basis::Mid, 20);
        let index = |d| match d {
            Direction::Down => 0,
            Direction::Flat => 1,
            Direction::Up => 2,
        };
        counts[index(mid.0)][index(trade.0)] += 1;
        if mid.0 != trade.0 {
            different += 1;
            if !example {
                println!(
                    "{}s to {}s | mid {:.3} -> {:.3} {:?} | trade {:.3} -> {:.3} {:?}",
                    issue / 1000,
                    issue / 1000 + horizon,
                    mid.1 as f64 / 200.,
                    mid.2 as f64 / 200.,
                    mid.0,
                    trade.1 as f64 / 200.,
                    trade.2 as f64 / 200.,
                    trade.0
                );
                example = true;
            }
        }
        if mid.0 != neutral.0 {
            band_changed += 1
        }
        n += 1;
    }
    assert_eq!(n, 115);
    println!("different basis labels {different}/{n} | different mid bands {band_changed}/{n}");
    println!("rows mid, columns trade, order down/flat/up {counts:?}");
    println!(
        "Overlapping synthetic windows only. No prediction, calibration or trading performance."
    );
}
