//! Test-only trace queries against the existing native encoder and counters.
#[path = "../../examples/query/covariance.rs"]
mod covariance;
#[path = "../../examples/query/gf2.rs"]
mod gf2;
mod pauli;
use crate::{ir::QuantumOp, rational::Angle, QuantumCircuit};
use covariance::{detect, Forms};
use pauli::select;

#[test]
fn signs_at_the_correct_boundary() {
    use QuantumOp::*;
    let qc = |ops| QuantumCircuit::from_ops(1, ops).unwrap();
    let id = qc(vec![]);
    let z = qc(vec![Z(0)]);
    let sign = detect(&id, &z).unwrap();
    assert_ne!(sign.negative, 0);
    let a = qc(vec![T(0), H(0)]);
    let b = qc(vec![TDG(0), H(0)]);
    let k = detect(&a, &b).unwrap();
    assert_eq!((k.dimension, k.negative), (1, 0));
    assert_eq!(select(&k.input, false).pins, 0);
    assert_eq!(select(&k.output, false).pins, 1);
    let k = detect(&qc(vec![H(0), T(0)]), &qc(vec![H(0), TDG(0)])).unwrap();
    assert_eq!(select(&k.input, false).pins, 1);
    assert_eq!(select(&k.output, false).pins, 0);
    assert_eq!(select(&k.output, true).hadamards, 1);
    assert!(detect(&id, &QuantumCircuit::new(2)).is_none());
    assert!(detect(&QuantumCircuit::new(65), &QuantumCircuit::new(65)).is_none());
}

#[test]
fn local_basis_exchanges_match_enumeration() {
    // Greedy x on wire zero strands the other wire. Exchanging it for z
    // permits a second independent pivot.
    let f = Forms {
        x: vec![1, 1],
        z: vec![2, 0],
    };
    assert_eq!(
        select(&f, true),
        pauli::Plan {
            pins: 3,
            hadamards: 1
        }
    );
    let mut seed = 97u64;
    for n in 1..=6 {
        for _ in 0..64 {
            let mut sample = || {
                seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                ((seed >> 37) as u128) & (gf2::bit(n) - 1)
            };
            let f = Forms {
                x: (0..n).map(|_| sample()).collect(),
                z: (0..n).map(|_| sample()).collect(),
            };
            let p = select(&f, true);
            let mut best = 0;
            for mut code in 0..3usize.pow(n as u32) {
                let mut span = std::collections::BTreeSet::from([0]);
                for j in 0..n {
                    let c = match code % 3 {
                        0 => f.x[j],
                        1 => f.z[j],
                        _ => f.x[j] ^ f.z[j],
                    };
                    code /= 3;
                    let new: Vec<_> = span.iter().map(|v| v ^ c).collect();
                    span.extend(new);
                }
                best = best.max(span.len().ilog2());
            }
            assert_eq!(p.pins.count_ones(), best);
            let rows: Vec<_> = gf2::indices(p.pins)
                .map(|j| {
                    if p.hadamards & gf2::bit(j) == 0 {
                        f.x[j]
                    } else {
                        f.z[j]
                    }
                })
                .collect();
            assert!((1..gf2::bit(rows.len())).all(|m| gf2::combine(&rows, m) != 0));
        }
    }
}

#[test]
#[ignore = "pass a tab-separated pair list in QUPRS_ORBIT_INPUT"]
fn scan() -> anyhow::Result<()> {
    let pairs = std::fs::read_to_string(std::env::var("QUPRS_ORBIT_INPUT")?)?;
    for line in pairs.lines() {
        let (l, r) = line.split_once('\t').unwrap();
        let a = QuantumCircuit::from_qasm_file(l)?;
        let b = QuantumCircuit::from_qasm_file(r)?;
        if let Some(c) = detect(&a, &b) {
            let ranks = |f: &Forms| {
                (
                    select(f, false).pins.count_ones(),
                    select(f, true).pins.count_ones(),
                )
            };
            let ((px, pl), (qx, ql)) = (ranks(&c.input), ranks(&c.output));
            println!(
                "PLAN\t{l}\t{r}\t{}\t{}\t{}\t{px}\t{pl}\t{qx}\t{ql}",
                a.num_qubits(),
                c.dimension,
                c.negative
            );
            for i in 0..c.dimension {
                let (x, z) = c.input.masks(i);
                let (u, v) = c.output.masks(i);
                let sign = (c.negative >> i) & 1;
                println!("GEN\t{i}\t{x}\t{z}\t{u}\t{v}\t{sign}");
            }
        }
    }
    Ok(())
}

mod run;
