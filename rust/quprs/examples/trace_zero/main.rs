//! Optional trace-zero check followed by the standard Hybrid verifier.
#[path = "../query/covariance.rs"]
mod covariance;
#[path = "../query/gf2.rs"]
mod gf2;

use anyhow::{ensure, Result};
use quprs::{
    ir::QuantumOp, rational::Angle, verification::check_equivalence, EquivalenceStatus,
    QuantumCircuit, VerificationOptions, VerificationStrategy,
};

#[derive(Debug)]
struct Witness {
    input: (u128, u128),
    output: (u128, u128),
}

fn witness(a: &QuantumCircuit, b: &QuantumCircuit) -> Option<Witness> {
    let k = covariance::detect(a, b)?;
    let j = k.negative.trailing_zeros() as usize;
    (j < k.dimension).then(|| Witness {
        input: k.input.masks(j),
        output: k.output.masks(j),
    })
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    ensure!(
        args.len() == 3,
        "expected left.qasm right.qasm gpmc|rawmocs"
    );
    let tool = args[2].to_str().unwrap_or_default();
    ensure!(
        tool == "gpmc"
            || (tool == "rawmocs"
                && cfg!(all(feature = "rawmocs-native", not(target_arch = "wasm32")))),
        "choose gpmc or build with native RaWMoCS support and choose rawmocs"
    );
    let a = QuantumCircuit::from_qasm_file(&args[0])?;
    let b = QuantumCircuit::from_qasm_file(&args[1])?;
    if let Some(w) = witness(&a, &b) {
        // Opposite signs under conjugation force tr(A B†) = 0. No
        // general residual or equality certificate is returned here.
        println!(
            "{} route=zero_trace px={} pz={} qx={} qz={}",
            EquivalenceStatus::NotEquivalent,
            w.input.0,
            w.input.1,
            w.output.0,
            w.output.1
        );
    } else {
        let options = VerificationOptions {
            strategy: VerificationStrategy::Proportional,
            rr_tolerance: 0.0,
            timeout_secs: 8,
            tool_name: tool.into(),
            ..VerificationOptions::default()
        };
        let r = check_equivalence(&a, &b, &options)?;
        println!(
            "{} route=hybrid solver_invoked={}",
            r.status, r.solver_invoked
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use QuantumOp::*;

    #[test]
    fn opposite_sign_and_no_zero_claim_on_miss() {
        let one = |g| QuantumCircuit::from_ops(1, g).unwrap();
        let id = one(vec![]);
        let z = one(vec![Z(0)]);
        let w = witness(&id, &z).unwrap();
        assert_eq!((w.input, w.output), ((1, 0), (1, 0)));
        let a = one(vec![H(0), T(0)]);
        let b = one(vec![H(0), T(0), X(0)]);
        let w = witness(&a, &b).unwrap();
        assert_eq!((w.input, w.output), ((1, 0), (0, 1)));
        assert!(witness(&a, &a).is_none());
        assert!(witness(&one(vec![T(0)]), &id).is_none());
        // A real zero trace can still be missed by a local detector.
        assert!(witness(&one(vec![T(0); 4]), &id).is_none());
        assert!(witness(&id, &QuantumCircuit::new(2)).is_none());
        assert!(witness(&QuantumCircuit::new(65), &QuantumCircuit::new(65)).is_none());
    }

    #[test]
    fn keep_all_128_forms_and_require_exact_clifford_angles() {
        let id = QuantumCircuit::new(64);
        let x = QuantumCircuit::from_ops(64, vec![X(63)]).unwrap();
        let w = witness(&id, &x).unwrap();
        assert_eq!(w.input, (0, 1 << 63));
        let z = QuantumCircuit::from_ops(64, vec![Z(0)]).unwrap();
        let mut near = z.clone();
        near.push(RZ(0, Angle::from_qasm_str("1e-30").unwrap()))
            .unwrap();
        assert!(witness(&id, &z).is_some());
        assert!(witness(&id, &near).is_none());
    }
}
