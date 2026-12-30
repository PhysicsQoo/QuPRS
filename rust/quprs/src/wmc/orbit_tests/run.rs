use super::{
    covariance::Covariance,
    detect,
    gf2::{bit, indices},
    pauli::Plan,
    select,
};
use crate::{
    diagnostics, ir::QuantumOp, precise_weight, precision_count, rawmocs_native, wmc::WmcManager,
    NativeCounterError, PathSum, QuantumCircuit, VerificationStrategy,
};
use anyhow::{bail, ensure, Result};
use sha2::{Digest, Sha256};
use std::{
    env,
    time::{Duration, Instant},
};

/// A projection may be used only at the trace boundary. No projected
/// residual escapes this module. The input and output of the miter both
/// use the output-side image of the common covariance.
fn project(ps: &mut PathSum, plan: Plan) {
    for j in indices(plan.hadamards) {
        QuantumOp::H(j).apply(ps, false);
        QuantumOp::H(j).apply(ps, true);
    }
    if plan.hadamards != 0 {
        ps.full_reduce();
    }
    let n = ps.v.num_qubits;
    let keep = |m: &Vec<u32>| {
        m.iter()
            .all(|&j| j as usize >= n || plan.pins & bit(j as usize) == 0)
    };
    ps.p.terms.retain(|m, _| keep(m));
    for f in &mut ps.f.functions {
        f.retain(keep);
    }
}

fn encode(ps: &PathSum, plan: Plan) -> Result<WmcManager> {
    let mut manager = WmcManager::new(ps);
    let prec = precise_weight::bits_for_distance(1e-8, ps.p.terms.len())?;
    manager.enable_precise_gpmc_weights(prec);
    manager.encode_trace(ps)?;
    for j in indices(plan.pins) {
        // Substitution alone would silently drop the output constraint.
        let v = manager.var_map[&(j as u32)];
        manager.clauses.push(vec![-v]);
    }
    Ok(manager)
}

fn score(ps: &PathSum) -> usize {
    ps.p.terms.keys().map(|m| m.len() + 1).sum::<usize>()
        + ps.f
            .functions
            .iter()
            .flat_map(|f| f.iter())
            .map(|m| m.len() + 1)
            .sum::<usize>()
}

#[derive(Default)]
struct Stats {
    n: usize,
    dim: usize,
    character: u128,
    witness: (u128, u128, u128, u128),
    pins: u128,
    basis: u128,
    read: u128,
    detect: u128,
    select: u128,
    build: u128,
    project: u128,
    rejected: u128,
    encoding: u128,
    serialize: u128,
    solver: u128,
    fallback: &'static str,
    h: usize,
    variables: i32,
    clauses: usize,
    weights: usize,
    bits: usize,
    queries: usize,
    norm: usize,
    state: &'static str,
    real: String,
    imag: String,
    diagnostic: String,
    cnf: String,
    left_sha: String,
    right_sha: String,
}

fn choose(arm: &str, k: Option<&Covariance>, ps: &mut PathSum, s: &mut Stats) -> Plan {
    let Some(k) = k else {
        if arm != "A" {
            s.fallback = "unsupported";
        }
        return Plan::default();
    };
    let t = Instant::now();
    let fixed = select(&k.output, false);
    let n = ps.v.num_qubits;
    let mut plan = match arm {
        "B" => fixed,
        "C" => select(&k.output, true),
        "D" => {
            let useful = ps.p.terms.keys().any(|m| {
                m.iter()
                    .any(|&j| (j as usize) < n && fixed.pins & bit(j as usize) != 0)
            });
            if useful {
                fixed
            } else if k.dimension > 0
                && n <= 16
                && ps.v.path_vars.len() <= 96
                && ps.p.terms.len() <= 2048
            {
                let p = select(&k.output, true);
                if p.hadamards.count_ones() <= 2 {
                    p
                } else {
                    s.fallback = "basis_cap";
                    Plan::default()
                }
            } else {
                s.fallback = if k.dimension == 0 {
                    "no_symmetry"
                } else {
                    "trial_cap"
                };
                Plan::default()
            }
        }
        _ => unreachable!(),
    };
    s.select = t.elapsed().as_nanos();
    if plan.pins == 0 {
        if s.fallback.is_empty() {
            s.fallback = "no_flip";
        }
        return plan;
    }
    let start = Instant::now();
    if arm == "D" && plan.hadamards != 0 {
        let mut trial = ps.clone();
        project(&mut trial, plan);
        if trial.rr_approximate || score(&trial) + plan.pins.count_ones() as usize >= score(ps) {
            s.fallback = "rejected_trial";
            plan = Plan::default();
            s.rejected = start.elapsed().as_nanos();
        } else {
            *ps = trial
        }
    } else {
        project(ps, plan);
    }
    s.project = start.elapsed().as_nanos();
    plan
}

fn read(path: &str) -> Result<(QuantumCircuit, String)> {
    let source = std::fs::read(path)?;
    let sha = format!("{:x}", Sha256::digest(&source));
    Ok((
        QuantumCircuit::from_qasm_str(std::str::from_utf8(&source)?)?,
        sha,
    ))
}

fn query(l: &str, r: &str, arm: &str, solver: &str, limit: Instant, s: &mut Stats) -> Result<()> {
    let t = Instant::now();
    let (left, a) = read(l)?;
    let (right, b) = read(r)?;
    s.left_sha = a;
    s.right_sha = b;
    let n = left.num_qubits();
    s.n = n;
    ensure!(n == right.num_qubits() && n > 0, "invalid pair");
    s.read = t.elapsed().as_nanos();
    let k = if arm == "A" {
        None
    } else {
        let t = Instant::now();
        let k = detect(&left, &right);
        s.detect = t.elapsed().as_nanos();
        k
    };
    if let Some(c) = &k {
        s.dim = c.dimension;
        if c.negative != 0 {
            let i = c.negative.trailing_zeros() as usize;
            let (x, z) = c.input.masks(i);
            let (u, v) = c.output.masks(i);
            s.character = c.negative;
            s.witness = (x, z, u, v);
            s.state = "ZeroTrace";
            s.real = "0".into();
            s.imag = "0".into();
            return Ok(());
        }
    }
    if Instant::now() >= limit {
        return Ok(());
    }
    let t = Instant::now();
    let mut original = PathSum::new(n);
    original.set_auto_reduce(true);
    original.rr_tolerance = 0.0;
    let mut ps =
        VerificationStrategy::Proportional.run(original, left.operations(), right.operations());
    ps.full_reduce();
    s.build = t.elapsed().as_nanos();
    ensure!(!ps.rr_approximate);
    if Instant::now() >= limit {
        return Ok(());
    }
    if let Some(phase) = ps.get_global_phase() {
        (s.real, s.imag) = precise_weight::from_phase(&phase, 128)?;
        s.state = "Scalar";
        return Ok(());
    }
    let plan = choose(arm, k.as_ref(), &mut ps, s);
    ensure!(!ps.rr_approximate);
    s.pins = plan.pins;
    s.basis = plan.hadamards;
    s.h = ps.v.path_vars.len() - n;
    // One representative per orbit. Reinflate the complex count by 2^r
    // through the exponent, before any distance comparison.
    s.norm = 2 * (n - plan.pins.count_ones() as usize) + s.h;
    if Instant::now() >= limit {
        return Ok(());
    }
    let t = Instant::now();
    let manager = encode(&ps, plan)?;
    s.encoding = t.elapsed().as_nanos();
    s.bits = manager.precise_weight_bits;
    s.variables = manager.next_var_id - 1;
    s.clauses = manager.clauses.len();
    s.weights = manager.numerical_weight_count();
    let t = Instant::now();
    s.cnf = manager.try_to_dimacs_string("gpmc")?;
    s.serialize = t.elapsed().as_nanos();
    let t = Instant::now();
    let budget = limit.saturating_duration_since(t);
    if budget.is_zero() {
        return Ok(());
    }
    s.queries = 1;
    let printed = match solver {
        "gpmc" => manager.solve_with_deadline_distance_printed_precision_prepared(
            "gpmc",
            Some(limit),
            30,
            &s.cnf,
        ),
        "rawmocs" => rawmocs_native::solve(&s.cnf, budget).map_err(|e| match e {
            NativeCounterError::Timeout => anyhow::anyhow!(crate::solver_process::SolverTimeout),
            NativeCounterError::Failure(e) => e,
        }),
        _ => bail!("invalid counter"),
    };
    s.solver = t.elapsed().as_nanos();
    let count = match printed {
        Ok(count) => count,
        Err(e) if e.is::<crate::solver_process::SolverTimeout>() => return Ok(()),
        Err(e) => return Err(e),
    };
    let twice = i32::try_from(s.norm)?;
    let observed = precision_count::observed_distance_verdict(&count, twice, "1e-8")?;
    s.diagnostic = format!("{:?}", precision_count::classify(&count, twice, "1e-8")?);
    s.real = count.real.to_string();
    s.imag = count.imag.to_string();
    s.state = match observed {
        precision_count::PrintedVerdict::Equivalent => "Equivalent",
        precision_count::PrintedVerdict::NotEquivalent => "NotEquivalent",
        _ => "Unknown",
    };
    Ok(())
}

#[test]
#[ignore = "opt-in comparison, requires source pair and installed counter"]
fn trace() -> Result<()> {
    let arm = env::var("QUPRS_ORBIT_ARM")?;
    let solver = env::var("QUPRS_ORBIT_SOLVER")?;
    let l = env::var("QUPRS_ORBIT_LEFT")?;
    let r = env::var("QUPRS_ORBIT_RIGHT")?;
    let ms = env::var("QUPRS_ORBIT_MS")?.parse::<u64>()?;
    ensure!(
        matches!(arm.as_str(), "A" | "B" | "C" | "D")
            && matches!(solver.as_str(), "gpmc" | "rawmocs")
            && ms > 0
    );
    let mut s = Stats {
        state: "Timeout",
        ..Default::default()
    };
    let ledger = diagnostics::Session::from_environment();
    let start = Instant::now();
    let limit = start
        .checked_add(Duration::from_millis(ms))
        .ok_or_else(|| anyhow::anyhow!("invalid budget"))?;
    let result = query(&l, &r, &arm, &solver, limit, &mut s);
    let total = start.elapsed();
    if result.is_err() {
        s.state = "Error";
    } else if total >= Duration::from_millis(ms) {
        s.state = "Timeout";
    }
    let rr = ledger.map(|x| {
        x.snapshot(total.as_secs_f64(), (s.build + s.project) as f64 * 1e-9)
            .seconds["reduction"]
    });
    let digest = format!("{:x}", Sha256::digest(s.cnf.as_bytes()));
    if let Some(path) = env::var_os("QUPRS_ORBIT_SAVE") {
        std::fs::write(path, &s.cnf)?;
    }
    println!(
        concat!("ORBIT arm={} solver={} state={} n={} dim={} pins={} basis={} fallback={} ",
        "read_ns={} detect_ns={} select_ns={} build_ns={} project_ns={} rejected_ns={} rr_ns={} ",
        "encoding_ns={} serialize_ns={} solver_ns={} native_ns={} queries={} h={} twice={} ",
        "vars={} clauses={} weights={} bits={} bytes={} real={} imag={} diagnostic={} ",
        "character={} px={} pz={} qx={} qz={} cnf_sha={} left_sha={} right_sha={}"),
        arm,
        solver,
        s.state,
        s.n,
        s.dim,
        s.pins,
        s.basis,
        s.fallback,
        s.read,
        s.detect,
        s.select,
        s.build,
        s.project,
        s.rejected,
        rr.map(|v| (v * 1e9).round() as i64).unwrap_or(-1),
        s.encoding,
        s.serialize,
        s.solver,
        total.as_nanos(),
        s.queries,
        s.h,
        s.norm,
        s.variables,
        s.clauses,
        s.weights,
        s.bits,
        s.cnf.len(),
        s.real,
        s.imag,
        s.diagnostic,
        s.character,
        s.witness.0,
        s.witness.1,
        s.witness.2,
        s.witness.3,
        digest,
        s.left_sha,
        s.right_sha
    );
    result
}

/// Decode the eight supported MPFR strings by exact table lookup. Sum
/// satisfying assignments in Z[z]/(z^4+1), with no solver or float tolerance.
fn exact_units(ps: &PathSum, plan: Plan) -> (i64, i64, usize) {
    let manager = encode(ps, plan).unwrap();
    assert!(manager.next_var_id <= 18);
    let units: Vec<_> = (0..8)
        .map(|i| {
            precise_weight::from_phase(
                &crate::PhaseCoeff::new_constant(crate::Rational::new(i, 8)),
                manager.precise_weight_bits,
            )
            .unwrap()
        })
        .collect();
    let powers: Vec<_> = manager
        .precise_weights
        .as_ref()
        .unwrap()
        .iter()
        .map(|(&i, w)| (i, units.iter().position(|u| u == w).unwrap()))
        .collect();
    let mut sum = [0; 4];
    for mask in 0..1u32 << (manager.next_var_id - 1) {
        let value = |i: i32| mask & (1 << (i - 1)) != 0;
        if !manager
            .clauses
            .iter()
            .all(|clause| clause.iter().any(|&lit| value(lit.abs()) == (lit > 0)))
        {
            continue;
        }
        let power = powers
            .iter()
            .filter(|(i, _)| value(*i))
            .map(|(_, p)| p)
            .sum::<usize>()
            % 8;
        sum[power % 4] += if power < 4 { 1 } else { -1 };
    }
    let mut twice = ps.v.path_vars.len() + ps.v.num_qubits - 2 * plan.pins.count_ones() as usize;
    // Omega may leave an odd power of sqrt(2). Multiply numerator and
    // denominator by sqrt(2) = z - z^3 before testing the Gaussian integer.
    if twice % 2 == 1 {
        let [a, b, c, d] = sum;
        sum = [b - d, a + c, b + d, c - a];
        twice += 1;
    }
    assert_eq!((sum[1], sum[3]), (0, 0), "{plan:?} {ps:?}");
    (sum[0], sum[2], twice)
}

#[test]
fn trace_preserves_complex_phase_and_orbit_multiplicity() {
    use QuantumOp::*;
    for (left, right, expected) in [
        (vec![T(0)], vec![TDG(0)], (1, 1)),
        (vec![H(0), T(0)], vec![H(0), TDG(0)], (1, 1)),
        (vec![T(0), H(0)], vec![TDG(0), H(0)], (1, 1)),
        (vec![TDG(0)], vec![T(0)], (1, -1)),
        (vec![X(0)], vec![], (0, 0)),
        (vec![S(0), S(0)], vec![], (0, 0)),
        (vec![Y(0), Z(0)], vec![X(0)], (0, -2)),
    ] {
        let a = QuantumCircuit::from_ops(1, left).unwrap();
        let b = QuantumCircuit::from_ops(1, right).unwrap();
        let k = detect(&a, &b).unwrap();
        let mut start = PathSum::new(1);
        start.set_auto_reduce(true);
        let base = VerificationStrategy::Proportional.run(start, a.operations(), b.operations());
        if k.negative != 0 {
            assert_eq!((expected.0, expected.1), (0, 0));
        }
        for plan in [
            Plan::default(),
            select(&k.output, false),
            select(&k.output, true),
        ] {
            if plan.pins != 0 && k.negative != 0 {
                continue;
            }
            let mut ps = base.clone();
            project(&mut ps, plan);
            let (re, im, twice) = exact_units(&ps, plan);
            assert_eq!(twice % 2, 0);
            assert_eq!(
                (re << 1, im << 1),
                (expected.0 << (twice / 2), expected.1 << (twice / 2))
            );
        }
    }
}

#[test]
fn fallback_keeps_the_original_trace_query() {
    use QuantumOp::*;
    let a = QuantumCircuit::from_ops(1, vec![T(0)]).unwrap();
    let b = QuantumCircuit::new(1);
    let k = detect(&a, &b).unwrap();
    let mut ps = PathSum::new(1);
    ps.set_auto_reduce(true);
    T(0).apply(&mut ps, false);
    let before = encode(&ps, Plan::default())
        .unwrap()
        .to_dimacs_string("gpmc");
    let mut s = Stats::default();
    let plan = choose("D", Some(&k), &mut ps, &mut s);
    assert_eq!(plan, Plan::default());
    assert_eq!(s.fallback, "rejected_trial");
    assert_eq!(before, encode(&ps, plan).unwrap().to_dimacs_string("gpmc"));
    let mut s = Stats::default();
    assert_eq!(choose("D", None, &mut ps, &mut s), Plan::default());
    assert_eq!(s.fallback, "unsupported");
}
