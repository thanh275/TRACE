//! Compare recorded touches for the same illustrative 3s -> 8s example as Build 7.
use trace_domain::{
    evaluation::{labels::report, path::ResultPath, Basis, Trial},
    Tape,
};
fn main() {
    let tape = Tape::load("M").unwrap();
    let d = report(&tape, 8000, 5).unwrap();
    for (key, basis) in [("mid", Basis::Mid), ("trade", Basis::Trade)] {
        let trial = Trial::issue(&tape, 3000, 5, basis, 250, 20).unwrap();
        let width = d["rows"][2][key]["adaptive_band"].as_u64().unwrap();
        for band in [20, width] {
            let ResultPath::Complete(p) = trial.sample_path(8000, band, band) else {
                panic!()
            };
            println!("SIM_M3 3s -> 8s {key} | band {:.3} | rise {:.3} decline {:.3} | first {:?} | upper known ms {:?} lower known ms {:?}",band as f64/200.,p.up as f64/200.,p.down as f64/200.,p.first(),p.first_upper.map(|v|v.known_ms),p.first_lower.map(|v|v.known_ms));
        }
    }
}
