#![doc(html_no_source)]
//! Native path-sum quantum circuit equivalence verification with optional WMC.
//!
//! Use [`QuantumCircuit`] for a validated native gate list, distinct from
//! the symbolic [`PathSum`]. The high-level entry point
//! [`verification::check_equivalence`] accepts borrowed circuits and
//! [`VerificationOptions`] without requiring Python or Qiskit.
//!
//! # Solver-free reduction example
//!
//! ```rust
//! use quprs::{QuantumCircuit, EquivalenceStatus, VerificationMethod, VerificationOptions};
//! use quprs::verification::check_equivalence;
//! let mut original = QuantumCircuit::new(1);
//! original.h(0)?;
//! original.h(0)?;
//! let identity = QuantumCircuit::new(1);
//! let options = VerificationOptions {
//!     method: VerificationMethod::ReductionRules,
//!     ..VerificationOptions::default()
//! };
//! let result = check_equivalence(&original, &identity, &options)?;
//! assert_eq!(result.status, EquivalenceStatus::Equivalent);
//! assert!(!result.wmc_solver_invoked());
//! # Ok::<(), anyhow::Error>(())
//! ```
//!
//! Hybrid and WMC-only methods use the same API. They require external
//! GPMC/Ganak executables whenever a weighted count must be computed.

// Browser clock adaptation; native Instant remains the std implementation.
pub(crate) mod clock {
    pub use web_time::Instant;
    pub use std::time::{Duration,SystemTime,UNIX_EPOCH};
}
#[cfg(test)]
mod clock_contract_tests {
    use super::clock::{Duration, Instant};

    #[test]
    fn deadline_and_elapsed_use_monotonic_native_clock() {
        // web_time delegates to std::time::Instant on native targets.
        let start: std::time::Instant = Instant::now();
        let expired = start.checked_sub(Duration::from_millis(1)).unwrap();
        assert!(Instant::now() >= expired);
        let future = start.checked_add(Duration::from_secs(1)).unwrap();
        assert!(future > Instant::now());
        std::thread::sleep(Duration::from_millis(2));
        assert!(start.elapsed() >= Duration::from_millis(1));
    }
}
#[cfg(feature="browser-transport")]
pub mod browser_transport;
pub mod pathsum;
pub mod circuit;
pub mod verification;
pub mod gates;
pub mod qasm;
pub mod ir;
pub mod rational; 
pub mod reduction;
pub mod strategy;
// Private CPR core; the ordinary API does not select it.
#[allow(dead_code)]
mod cpr;
pub mod stats;    
pub mod wmc;
pub mod precision_count;
mod solver_adapter;
mod wmc_problem;
#[cfg(any(feature="high-precision-gpmc",feature="browser-transport"))]
mod precise_weight;
pub mod solver_result;
mod diagnostics;
pub use diagnostics::ExclusiveLedger;

pub use pathsum::PathSum;
pub use circuit::QuantumCircuit;
pub use rational::{Rational, PhaseCoeff};
pub use strategy::VerificationStrategy;
use ir::QuantumOp;
use wmc::WmcManager;
use anyhow::Result;
use crate::clock::Instant;
use log::{info, debug};
use num_traits::ToPrimitive;
/// Select the native equivalence-verification pipeline.
/// 
/// `ReductionRules` uses symbolic reduction without an external WMC solver.
/// `Hybrid` attempts reduction first, then may fall back to weighted counting.
/// `WmcOnly` selects the counting path, which can still complete analytically
/// without launching a solver process.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VerificationMethod {
    Hybrid,
    ReductionRules,
    WmcOnly,
}

impl VerificationMethod {
    /// Canonical public Python method name.
    pub const fn as_str(&self) -> &'static str {
        match self {
            Self::Hybrid => "hybrid",
            Self::ReductionRules => "reduction_rules",
            Self::WmcOnly => "wmc_only",
        }
    }
}

impl std::fmt::Display for VerificationMethod {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Status returned by native circuit-equivalence verification.
///
/// `Unknown`, `Timeout`, and `MemoryOut` are inconclusive outcomes; callers
/// must not interpret them as `NotEquivalent`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EquivalenceStatus {
    Equivalent,
    EquivalentUpToGlobalPhase, // Python's "equivalent*"
    NotEquivalent,
    Unknown,
    Timeout,
    MemoryOut,
}

impl EquivalenceStatus {
    /// Return the Python-compatible verdict spelling without allocation.
    ///
    /// `Timeout` and `MemoryOut` keep their capitalized public spellings;
    /// callers should prefer the typed variant for status-based control flow.
    pub const fn as_str(&self) -> &'static str {
        match self {
            Self::Equivalent => "equivalent",
            Self::EquivalentUpToGlobalPhase => "equivalent*",
            Self::NotEquivalent => "not_equivalent",
            Self::Unknown => "unknown",
            Self::Timeout => "Timeout",
            Self::MemoryOut => "MemoryOut",
        }
    }
}

impl std::fmt::Display for EquivalenceStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Native Rust result with a typed [`EquivalenceStatus`] verdict.
///
/// This structure exposes the same *concepts* as Python's
/// `EquivalenceCheckResult`, not an identical Python dataclass layout.
/// Rust stores `status: EquivalenceStatus`; [`Self::equivalent`] returns the
/// Python-compatible string spelling. Rust's [`Self::final_pathsum`]
/// returns a borrowed symbolic residual and [`Self::gate_num`] is a
/// read-only accessor for the first circuit count, whereas Python uses
/// attributes `equivalent`, `final_pathsum`, and `gate_num`.
/// [`Self::wmc_solver_invoked`] distinguishes a real external WMC process
/// from an analytic shortcut; numerical solver output is not an exact
/// equality certificate. Error or inconclusive outcomes must not be
/// interpreted as circuit non-equivalence.
#[derive(Debug)]
pub struct EquivalenceCheckResult {
    pub qubit_num: usize,
    pub gate_num1: usize,
    pub gate_num2: usize,
    pub method: VerificationMethod,
    pub strategy: VerificationStrategy,
    pub status: EquivalenceStatus,
    pub verification_time: f64,
    pub pathsum_time: f64,
    pub to_dimacs_time: Option<f64>,
    pub tool_time: Option<f64>,
    pub wmc_time: Option<f64>,
    pub tool_name: String,
    /// Distinguish printed solver evidence from end-to-end certified bounds.
    pub wmc_printed_verdict: Option<&'static str>,
    pub wmc_precision_reason: Option<&'static str>,
    /// Estimated projective-distance print granularity at this Ganak count;
    /// Some only when the requested distance is below the observed granularity.
    /// This is not an upper bound on the solver's arithmetic error.
    pub wmc_print_resolution_distance: Option<f64>,
    /// Requested projective-distance threshold for WMC verification.
    pub approximate_distance_tolerance: Option<f64>,
    /// RR-only/HYBRID used an analytic upper bound for a nonzero residual phase.
    /// This is a tolerance-bounded approximate result, NOT exact source identity.
    pub rr_approximate: bool,
    /// True when a weighted counter was invoked, including an in-process native counter.
    pub solver_invoked: bool,
    pub final_ps: PathSum, 
    /// Present only when QUPRS_STAGE_LEDGER=1, never populated in ordinary runs.
    pub stage_ledger: Option<ExclusiveLedger>,
}

impl EquivalenceCheckResult {
    /// Python-compatible verdict name; the typed status stays authoritative.
    pub fn equivalent(&self) -> &'static str {
        self.status.as_str()
    }

    /// Actual WMC solver invocation, not analytic shortcuts; child spawns are separate diagnostics.
    pub fn wmc_solver_invoked(&self) -> bool {
        self.solver_invoked
    }

    /// Borrow the final symbolic PathSum without cloning it.
    pub fn final_pathsum(&self) -> &PathSum {
        &self.final_ps
    }

    /// Gate count for the first circuit, matching the Python result name.
    pub fn gate_num(&self) -> usize {
        self.gate_num1
    }
}

/// Per-request verification settings for native callers.
///
/// Defaults: Hybrid, Difference, GPMC, requested 600-second timeout,
/// RR tolerance `1e-10`, phase tolerance `1e-8` **radians**,
/// projective-distance tolerance `1e-8`, and GPMC 30 digits.
///
/// RR matching, global-phase classification, and projective distance are
/// distinct numerical criteria; solver print precision certifies none of them.
///
/// # Example
///
/// ```rust
/// use quprs::{VerificationMethod, VerificationOptions};
/// let options = VerificationOptions {
///     method: VerificationMethod::ReductionRules,
///     rr_tolerance: 0.0,
///     ..VerificationOptions::default()
/// };
/// assert_eq!(options.phase_tolerance, 1e-8);
/// assert_eq!(options.approximate_distance_tolerance, Some(1e-8));
/// ```
#[derive(Debug, Clone)]
pub struct VerificationOptions {
    /// `Hybrid` (default), `ReductionRules`, or `WmcOnly`; a runtime choice.
    pub method: VerificationMethod,
    /// `Difference` by default; also `Proportional`, `Naive`, `Straightforward`.
    pub strategy: VerificationStrategy,
    /// `"gpmc"` by default or `"ganak"`. No silent fallback.
    pub tool_name: String,
    /// Requested seconds (default `600`), not a guaranteed hard deadline
    /// for all in-process symbolic operations.
    pub timeout_secs: u64,
    /// Compatibility alias of [`Self::phase_tolerance`] (default `1e-8`
    /// radians). Leave one field at its default when changing the other.
    /// Two non-default, different values are rejected.
    pub wmc_phase_tolerance: f64,
    /// RR coefficient-matching tolerance, default `1e-10`, finite and
    /// nonnegative; **not** an angular threshold.
    pub rr_tolerance: f64,
    /// Global-phase threshold, default `1e-8` **radians**, finite in
    /// the strict range (0, 1). A non-default alias value is used when
    /// this field stays at its default; conflicting non-defaults error.
    pub phase_tolerance: f64,
    /// Projective Hilbert–Schmidt distance, not an angle. Default
    /// `Some(1e-8)`; `Some(x)` requires finite `0 < x < 1`.
    /// `None` uses the same `1e-8` default, **not** disabled checking.
    pub approximate_distance_tolerance: Option<f64>,
    /// GPMC complex working/output decimal digits: `30` (default) or
    /// `90` (GPMC only, not Ganak). Neither certifies solver error bounds.
    pub gpmc_precision_digits: u32,
}

impl Default for VerificationOptions {
    fn default() -> Self {
        Self {
            method: VerificationMethod::Hybrid,
            strategy: VerificationStrategy::Difference,
            tool_name: "gpmc".to_string(),
            timeout_secs: 600,
            wmc_phase_tolerance: 1e-8,
            rr_tolerance: 1e-10,
            phase_tolerance: 1e-8,
            approximate_distance_tolerance: Some(1e-8),
            gpmc_precision_digits: 30,
        }
    }
}

/// Typed entry point for native callers. All entry points share the same
/// validation, Path-sum execution and WMC classification implementation.
pub fn check_equivalence_with_options(
    num_qubits: usize,
    gates1: &[QuantumOp],
    gates2: &[QuantumOp],
    options: &VerificationOptions,
) -> Result<EquivalenceCheckResult> {
    #[cfg(all(feature = "rawmocs-native", not(target_arch = "wasm32")))]
    if options.tool_name == "rawmocs" {
        return check_equivalence_with_counter_impl(num_qubits, gates1, gates2, options, Some(&rawmocs_native::solve));
    }
    check_equivalence_with_counter_impl(num_qubits, gates1, gates2, options, None)
}

#[cfg(all(feature = "rawmocs-native", not(target_arch = "wasm32")))]
mod rawmocs_native;

// Private per-request native bridge. No global registration or fallback.
enum NativeCounterError {
    Timeout,
    Failure(anyhow::Error),
}
type NativeCounter<'a> = dyn Fn(&str, std::time::Duration)
    -> std::result::Result<precision_count::PrintedCount, NativeCounterError> + 'a;

fn check_equivalence_with_counter_impl(
    num_qubits: usize,
    gates1: &[QuantumOp],
    gates2: &[QuantumOp],
    options: &VerificationOptions,
    native_counter: Option<&NativeCounter<'_>>,
) -> Result<EquivalenceCheckResult> {
    anyhow::ensure!(options.tool_name != "rawmocs" || native_counter.is_some(),
        "RaWMoCS native solver unavailable; rebuild with rawmocs-native on a supported native target");
    let effective_phase = validate_verification_options(options)?;
    check_equivalence_with_distance_mode(
        num_qubits, gates1, gates2, options.method, options.strategy,
        &options.tool_name, options.timeout_secs, effective_phase, options.rr_tolerance,
        options.approximate_distance_tolerance, options.gpmc_precision_digits, native_counter,
    )
}

fn validate_verification_options(options: &VerificationOptions) -> Result<f64> {
    if options.gpmc_precision_digits != 30 && options.gpmc_precision_digits != 90 {
        return Err(anyhow::anyhow!("gpmc_precision_digits must be 30 or 90"));
    }
    if options.tool_name != "gpmc" && options.gpmc_precision_digits != 30 {
        return Err(anyhow::anyhow!("gpmc_precision_digits=90 only applies to GPMC"));
    }
    if !options.rr_tolerance.is_finite() || options.rr_tolerance < 0.0 {
        return Err(anyhow::anyhow!("rr_tolerance must be finite and non-negative"));
    }
    if !options.phase_tolerance.is_finite() || options.phase_tolerance <= 0.0
        || options.phase_tolerance >= 1.0 {
        return Err(anyhow::anyhow!("phase_tolerance must be finite in (0, 1) radians"));
    }
    if options.phase_tolerance != 1e-8 && options.wmc_phase_tolerance != 1e-8
        && options.phase_tolerance != options.wmc_phase_tolerance {
        return Err(anyhow::anyhow!("phase_tolerance conflicts with wmc_phase_tolerance"));
    }
    let effective_phase = if options.phase_tolerance != 1e-8 {
        options.phase_tolerance
    } else {
        options.wmc_phase_tolerance
    };
    Ok(effective_phase)
}

/// Conservatively bound a reduced diagonal residual's non-global phase,
/// in *cycles*. A monomial evaluates to 0 or 1. For c in [0,1):
///   |1-exp(2*pi*i*(c+r/pi))| <= 2*pi*min(c,1-c) + 2*|r|.
/// Since pi>3, sum(min(c,1-c)+|r|/3) is a rigorous
/// upper bound in cycles; no f64 PhaseCoeff truncation is performed.
/// This applies ONLY when all path variables have been eliminated and
/// the Boolean output is structurally the identity. Source phases and
/// HH/Omega matching use the per-request RR tolerance.
/// Enclose pi using Machin's formula with exact alternating arctan series.
/// Calculated only when a QASM source phase contains exact decimal radians;
/// pure Clifford/rational phases retain the allocation-free fast path.
fn certified_pi_interval() -> &'static (num_rational::BigRational, num_rational::BigRational) {
    use num_bigint::BigInt;
    use num_rational::BigRational;
    use num_traits::Zero;
    use std::sync::OnceLock;
    static PI: OnceLock<(BigRational, BigRational)> = OnceLock::new();
    PI.get_or_init(|| {
        let atan_interval = |denom: i64| {
            let x = BigRational::new(BigInt::from(1), BigInt::from(denom));
            let x_sq = x.clone() * x.clone();
            let mut power = x;
            let mut sum = BigRational::zero();
            const TERMS: usize = 40; // error < 1e-55 at x=1/5
            for k in 0..TERMS {
                let term = power.clone()
                    / BigRational::from_integer(BigInt::from((2 * k + 1) as u64));
                if k % 2 == 0 { sum += term; } else { sum -= term; }
                power *= x_sq.clone();
            }
            let remainder = power
                / BigRational::from_integer(BigInt::from((2 * TERMS + 1) as u64));
            // TERMS is even: the omitted alternating term is positive.
            (sum.clone(), sum + remainder)
        };
        let (a_lo, a_hi) = atan_interval(5);
        let (b_lo, b_hi) = atan_interval(239);
        let sixteen = BigRational::from_integer(BigInt::from(16));
        let four = BigRational::from_integer(BigInt::from(4));
        // pi = 16 atan(1/5) - 4 atan(1/239).
        (sixteen.clone() * a_lo - four.clone() * b_hi,
         sixteen * a_hi - four * b_lo)
    })
}

/// A rigorous upper bound on the distance of c + r/pi to an integer.
/// Unlike |c| + |r|/3, the interval retains cancellation between source
/// decimal radians and exact rational multiples of pi.
/// Enclose the distance, in phase cycles, from a source coefficient to
/// a requested Clifford target.  The rational source coefficients are never
/// converted to binary64 or rounded to a target during matching.
/// A narrow, rigorously enclosing pi interval with a compact denominator.
/// The expensive Machin interval is computed once, then rounded outwards.
/// This bounds the common RR matches without repeated huge-denominator GCDs.
fn compact_pi_interval() -> &'static (num_rational::BigRational, num_rational::BigRational) {
    use num_bigint::BigInt;
    use num_rational::BigRational;
    use std::sync::OnceLock;
    static COMPACT_PI: OnceLock<(BigRational, BigRational)> = OnceLock::new();
    COMPACT_PI.get_or_init(|| {
        // 40 decimal digits leave substantial resolution below default RR
        // and phase tolerances; exact fallback handles tighter boundaries.
        let scale = BigInt::from(10_u8).pow(40);
        let scaled = BigRational::from_integer(scale.clone());
        let (lo, hi) = certified_pi_interval();
        let lower = (lo.clone() * scaled.clone()).to_integer();
        let upper = (hi.clone() * scaled).to_integer() + BigInt::from(1);
        (BigRational::new(lower, scale.clone()),
         BigRational::new(upper, scale))
    })
}

fn phase_cycles_upper_target_with_pi(
    coeff: &PhaseCoeff,
    target: crate::rational::Rational,
    pi: &(num_rational::BigRational, num_rational::BigRational),
) -> num_rational::BigRational {
    use num_bigint::BigInt;
    use num_rational::BigRational;
    use num_traits::Signed;

    let c = BigRational::new(
        BigInt::from(coeff.constant.numer), BigInt::from(coeff.constant.denom)
    ) - BigRational::new(
        BigInt::from(target.numer), BigInt::from(target.denom)
    );
    let (lo, hi) = if let Some(r) = &coeff.radians {
        let a = c.clone() + r.clone() / pi.0.clone();
        let b = c + r.clone() / pi.1.clone();
        if a <= b { (a, b) } else { (b, a) }
    } else {
        (c.clone(), c)
    };

    let two = BigRational::from_integer(BigInt::from(2));
    let midpoint_integer = ((lo.clone() + hi.clone()) / two).to_integer();
    // Integer truncation may differ from rounding for a negative midpoint;
    // checking its immediate neighbours covers the nearest integer.
    let mut best: Option<BigRational> = None;
    for offset in -1_i64..=1_i64 {
        let integer = BigRational::from_integer(
            midpoint_integer.clone() + BigInt::from(offset)
        );
        let low_distance = (lo.clone() - integer.clone()).abs();
        let high_distance = (hi.clone() - integer).abs();
        let bound = if low_distance > high_distance { low_distance } else { high_distance };
        if best.as_ref().is_none_or(|old| &bound < old) {
            best = Some(bound);
        }
    }
    best.expect("nearest-integer candidates are nonempty")
}

/// Full-strength exact source-radian interval for residual diagnostics.
pub(crate) fn phase_cycles_upper_target(
    coeff: &PhaseCoeff,
    target: crate::rational::Rational,
) -> num_rational::BigRational {
    phase_cycles_upper_target_with_pi(coeff, target, certified_pi_interval())
}

/// The common fast acceptance path is still a mathematical upper bound:
/// the compact pi interval encloses the true value. A near-boundary case
/// falls back to the original full Machin interval, preserving semantics.

/// Certified fast *acceptance* only. The original full-precision
/// interval remains the deciding fallback for every other case.
/// Neither the source angles nor their tolerance are cast to f64.
fn phase_cycles_compact_integer_accepts(
    coeff: &PhaseCoeff,
    target: crate::rational::Rational,
    tolerance: &num_rational::BigRational,
) -> bool {
    use num_bigint::BigInt;
    use num_traits::Signed;

    let Some(r) = &coeff.radians else { return false; };
    if tolerance.numer() < &BigInt::from(0) { return false; }
    let c_den = BigInt::from(coeff.constant.denom) * BigInt::from(target.denom);
    let c_num = BigInt::from(coeff.constant.numer) * BigInt::from(target.denom)
        - BigInt::from(target.numer) * BigInt::from(coeff.constant.denom);
    let (p0, p1) = compact_pi_interval();
    let scaled = |pi: &num_rational::BigRational| {
        // c + r/pi = n/d with d>0, without normalizing a
        // BigRational or repeatedly invoking a large-number GCD.
        let d = &c_den * r.denom() * pi.numer();
        let n = &c_num * r.denom() * pi.numer()
            + r.numer() * pi.denom() * &c_den;
        (n, d)
    };
    let (n0, d0) = scaled(p0);
    let (n1, d1) = scaled(p1);
    debug_assert!(d0 > BigInt::from(0) && d1 > BigInt::from(0));

    // Most RR targets are already reduced modulo one; test
    // neighbours 0,+1,-1. These are sufficient to certify
    // common matches, but any other integer is handled by the
    // unchanged full-precision fallback below.
    for k in [0_i64, 1, -1] {
        let k = BigInt::from(k);
        let delta0 = (&n0 - &k * &d0).abs();
        let delta1 = (&n1 - &k * &d1).abs();
        if delta0 * tolerance.denom() <= tolerance.numer() * &d0
            && delta1 * tolerance.denom() <= tolerance.numer() * &d1
        {
            return true;
        }
    }
    false
}

pub(crate) fn phase_cycles_within_tolerance(
    coeff: &PhaseCoeff,
    target: crate::rational::Rational,
    tolerance: &num_rational::BigRational,
) -> bool {
    if phase_cycles_compact_integer_accepts(coeff, target, tolerance) {
        return true;
    }
    phase_cycles_upper_target(coeff, target) <= *tolerance
}

fn rr_residual_upper_cycles_with_pi(
    ps: &PathSum,
    pi: &(num_rational::BigRational, num_rational::BigRational),
) -> Option<num_rational::BigRational> {
    use num_rational::BigRational;
    use num_traits::Zero;
    if ps.v.path_vars.iter().any(|&v| (v as usize) >= ps.v.num_qubits) {
        return None;
    }
    if ps.f.functions.iter().enumerate().any(|(qubit, poly)| {
        poly.len() != 1 || !poly.contains(&vec![qubit as u32])
    }) {
        return None;
    }
    let mut upper = BigRational::zero();
    for (monomial, coeff) in &ps.p.terms {
        if monomial.is_empty() { continue; } // scalar phase is classified separately
        if !coeff.symbols.is_empty() { return None; }
        // A mixed exact-decimal/pi coefficient needs a joint interval,
        // otherwise the triangle bound loses nearly all cancellation.
        let term = if coeff.radians.is_some() {
            phase_cycles_upper_target_with_pi(
                coeff, crate::rational::Rational::ZERO, pi,
            )
        } else {
            // The interval is never built for pure rational/Clifford cases.
            let c = num_rational::BigRational::new(
                num_bigint::BigInt::from(coeff.constant.numer),
                num_bigint::BigInt::from(coeff.constant.denom),
            );
            let one = BigRational::from_integer(num_bigint::BigInt::from(1));
            if c <= one.clone() - c.clone() { c } else { one - c }
        };
        upper += term;
    }
    Some(upper)
}

/// Full-precision residual bound retained for diagnostics and boundary fallback.
fn rr_residual_upper_cycles(ps: &PathSum) -> Option<num_rational::BigRational> {
    rr_residual_upper_cycles_with_pi(ps, certified_pi_interval())
}

/// Compare a non-global residual against the per-call RR tolerance.
/// RR-only and Hybrid use the SAME RR acceptance criterion. The
/// independent projective-distance tolerance only applies if WMC runs.
fn rr_within_tolerance(ps: &PathSum, rr_tolerance: f64) -> bool {
    use num_rational::BigRational;
    use num_traits::Zero;
    // Only a nonzero, nonnegative bound strictly below the tolerance can pass.
    // Exact identity has already been checked by the caller.
    if rr_tolerance == 0.0 { return false; }
    let Some(cap) = BigRational::from_float(rr_tolerance) else { return false };
    // The compact interval is outward-rounded and therefore remains a
    // rigorous upper bound for every source-radian coefficient. It can
    // certify acceptance cheaply; only a boundary/rejection candidate pays
    // for the original full Machin interval, preserving prior decisions.
    if let Some(fast_upper) = rr_residual_upper_cycles_with_pi(ps, compact_pi_interval()) {
        if !fast_upper.is_zero() && fast_upper < cap {
            return true;
        }
    }
    let Some(full_upper) = rr_residual_upper_cycles(ps) else { return false };
    !full_upper.is_zero() && full_upper < cap
}

/// Classify an exact (possibly nonzero) residual global phase against
/// the user's *numerical* zero-phase threshold, in physical radians.
/// A symbolic unbound phase cannot be compared against a numeric epsilon.
/// Source coefficients are preserved; this only changes the output label.
fn phase_within_tolerance(coeff: &PhaseCoeff, epsilon_rad: f64) -> bool {
    if coeff.is_zero() { return true; }
    if !coeff.symbols.is_empty() { return false; }

    let source_radians_over_pi = match &coeff.radians {
        Some(r) => match r.to_f64() {
            Some(x) if x.is_finite() => x,
            _ => return false,
        },
        None => 0.0,
    };
    let rational_cycles = coeff.constant.numer as f64 / coeff.constant.denom as f64;
    let cycles = (rational_cycles
        + source_radians_over_pi / std::f64::consts::PI).rem_euclid(1.0);
    if !cycles.is_finite() { return false; }
    let rad = std::f64::consts::TAU * cycles.min(1.0 - cycles);
    rad < epsilon_rad
}

/// Main entry point for equivalence checking with strategy optimization and WMC fallback
pub fn check_equivalence(
    num_qubits: usize,
    gates1: &[QuantumOp],
    gates2: &[QuantumOp],
    method: VerificationMethod,
    strategy: VerificationStrategy,
    tool_name: &str,
    timeout_secs: u64, // Solver subprocess deadline; strategy-stage abort remains cooperative
) -> Result<EquivalenceCheckResult> {
    // Keep the legacy function signature, but use the same documented
    // v0.14.0 default thresholds as the Python and PyO3 entry points.
    check_equivalence_with_options(
        num_qubits, gates1, gates2,
        &VerificationOptions {
            method, strategy, tool_name: tool_name.to_owned(), timeout_secs,
            ..VerificationOptions::default()
        },
    )
}

fn check_equivalence_with_distance_mode(
    num_qubits: usize,
    gates1: &[QuantumOp],
    gates2: &[QuantumOp],
    method: VerificationMethod,
    strategy: VerificationStrategy,
    tool_name: &str,
    timeout_secs: u64,
    wmc_phase_tolerance: f64,
    rr_tolerance: f64,
    approximate_distance_tolerance: Option<f64>,
    gpmc_precision_digits: u32,
    native_counter: Option<&NativeCounter<'_>>,
) -> Result<EquivalenceCheckResult> {
    if !rr_tolerance.is_finite() || rr_tolerance < 0.0 {
        return Err(anyhow::anyhow!("rr_tolerance must be finite and non-negative"));
    }
    if !wmc_phase_tolerance.is_finite() || wmc_phase_tolerance <= 0.0
        || wmc_phase_tolerance >= 1.0 {
        return Err(anyhow::anyhow!("WMC phase tolerance must be finite in (0, 1)"));
    }
    let eps = approximate_distance_tolerance.unwrap_or(1e-8);
    if !eps.is_finite() || eps <= 0.0 || eps >= 1.0 {
        return Err(anyhow::anyhow!(
            "approximate_distance_tolerance must be finite and in (0, 1)"
        ));
    }
    let global_start = Instant::now();
    let stage_session = diagnostics::Session::from_environment();
    if timeout_secs == 0 {
        return Err(anyhow::anyhow!("timeout must be a positive number of seconds"));
    }
    let deadline = Some(
        global_start.checked_add(crate::clock::Duration::from_secs(timeout_secs))
            .ok_or_else(|| anyhow::anyhow!("timeout duration cannot be represented"))?
    );
    
    // 1. Initialize PathSum state
    let regs = vec![crate::pathsum::Register::new("q", num_qubits)];
    let mut ps = PathSum::quantum_circuit(&regs, None);
    let reduction_enabled = method != VerificationMethod::WmcOnly;
    ps.set_auto_reduce(reduction_enabled);
    // Hybrid and RR-only use the same tolerance-aware RR gate processing.
    // The final RR residual is also the WMC input whenever RR is inconclusive.
    ps.rr_tolerance = rr_tolerance;

    // 2. Build the Miter Circuit (C1 * C2^\dagger)
    let pathsum_start = Instant::now();
    let mut ps_miter = strategy.run(ps, gates1, gates2);
    ps_miter.rr_tolerance = rr_tolerance;
    
    // Prepare the initial state |0...0> to form the transition amplitude <0|M|0>
    
    if reduction_enabled {
        ps_miter.full_reduce();
    }

    finish_native_verification(
        ps_miter, num_qubits, gates1.len(), gates2.len(), method, strategy,
        tool_name, wmc_phase_tolerance, rr_tolerance, eps,
        gpmc_precision_digits, global_start, pathsum_start, deadline,
        stage_session.as_ref(), None, false, native_counter,
    )
}

// Shared private terminal handoff. The caller owns construction and must
// provide the final trusted residual, with its original normalization.
// No public arbitrary-residual API, gate replay, extra reduction or clone.
// I2a admits terminal extraction only for the private strict CPR caller.
// Untracked Elim remains inadmissible.
#[inline]
fn finish_native_verification(
    ps_miter: PathSum,
    num_qubits: usize,
    gate_num1: usize,
    gate_num2: usize,
    method: VerificationMethod,
    strategy: VerificationStrategy,
    tool_name: &str,
    wmc_phase_tolerance: f64,
    rr_tolerance: f64,
    eps: f64,
    gpmc_precision_digits: u32,
    global_start: Instant,
    pathsum_start: Instant,
    deadline: Option<Instant>,
    stage_session: Option<&diagnostics::Session>,
    cpr_pairs: Option<&[(u32,u32)]>,
    cpr_route: bool,
    native_counter: Option<&NativeCounter<'_>>,
) -> Result<EquivalenceCheckResult> {
    let mut status = EquivalenceStatus::Unknown;
    let mut rr_approximate = false;

    // This is also the complete RR-only reduction state; no terminal probe.
    let rr_view = &ps_miter;
    rr_approximate |= rr_view.rr_approximate;

    // 3. Reduction Rules Check
    if method != VerificationMethod::WmcOnly && (cpr_pairs.is_none() || rr_view.v.path_vars.len()==num_qubits) {
        if rr_view.is_identity_up_to_phase() {
            if let Some(phase_coeff) = rr_view.get_global_phase() {
                // The up-to-global-phase relation is established by RR.
                // phase_tolerance intentionally controls the *equivalent*
                // label even for a provably nonzero but sufficiently small
                // phase; the residual source representation stays intact.
                if phase_coeff.is_zero() {
                    status = EquivalenceStatus::Equivalent;
                } else if phase_within_tolerance(&phase_coeff, wmc_phase_tolerance) {
                    status = EquivalenceStatus::Equivalent;
                } else {
                    status = EquivalenceStatus::EquivalentUpToGlobalPhase;
                    log::debug!("Residual global phase: {} cycles", phase_coeff);
                }
            }
        } else {
            // First allow a conservative, per-request approximate RR success
            // for a *diagonal* residual with exact Boolean identity.
            // The source phase polynomial is NEVER rounded or rewritten.
            if rr_within_tolerance(rr_view, rr_tolerance) {
                rr_approximate = true;
                let global = rr_view.p.terms.get(&Vec::new())
                    .cloned().unwrap_or(PhaseCoeff::ZERO);
                status = if phase_within_tolerance(&global, wmc_phase_tolerance) {
                    EquivalenceStatus::Equivalent
                } else {
                    EquivalenceStatus::EquivalentUpToGlobalPhase
                };
            } else {
                let num_active_vars = rr_view.v.path_vars.len() - num_qubits;
                if method == VerificationMethod::ReductionRules && num_active_vars == 0 {
                    // Strict source-negative, without claiming D>epsilon.
                    status = EquivalenceStatus::NotEquivalent;
                } else {
                    status = EquivalenceStatus::Unknown;
                }
            }
        }
    }

    // Do not replay gates or replace the RR residual. The solver must
    // encode the same reduced PathSum produced by RR-only.
    let ps_time = pathsum_start.elapsed().as_secs_f64();

    // A strategy may overrun its budget; it must never launch an unbounded solver.
    if deadline.is_some_and(|limit| Instant::now() >= limit) {
        status = EquivalenceStatus::Timeout;
    }

    // 4. WMC Fallback (if method is wmc_only, or hybrid returned unknown)
    let mut to_dimacs_time = None;
    let mut tool_time = None;
    let mut wmc_time = None;
    let mut solver_invoked = false;
    let mut wmc_printed_verdict: Option<&'static str> = None;
    let mut wmc_precision_reason: Option<&'static str> = None;
    let mut wmc_print_resolution_distance: Option<f64> = None;

    if status != EquivalenceStatus::Timeout && (method == VerificationMethod::WmcOnly || (method == VerificationMethod::Hybrid && status == EquivalenceStatus::Unknown)) {
        // Encode the final PathSum produced by configured RR, including
        // tolerance-dependent reductions. Never reconstruct the gate stream.

        let _wmc_scope = diagnostics::span("wmc_total");
        let wmc_start = Instant::now();
        let grammar = if native_counter.is_some() { "gpmc" } else { tool_name };
        // Both arms use precisely the native input-weight precision.
        #[cfg(feature="high-precision-gpmc")]
        let bits = if matches!(tool_name, "gpmc" | "rawmocs") {
            Some(if ps_miter.p.terms.is_empty(){96}else{
                crate::precise_weight::bits_for_distance(eps,ps_miter.p.terms.len())?
            })
        }else{None};
        let encode=|view:&PathSum,rows:&[Vec<crate::pathsum::Monomial>]|->Result<WmcManager>{
            let mut mgr=WmcManager::new(view);
            #[cfg(feature="high-precision-gpmc")]
            if let Some(bits)=bits{mgr.enable_precise_gpmc_weights(bits);}
            let _scope=diagnostics::span("cnf_encode");
            if rows.is_empty(){mgr.encode_trace(view)?;}else{mgr.encode_trace_with_zero_constraints(view,rows)?;}
            Ok(mgr)
        };
        let mut prepared=None;
        let mut removed=0usize;
        let wmc_mgr=if let Some(pairs)=cpr_pairs.filter(|p|!p.is_empty()){
            let route_start=Instant::now();
            if let Some((view,rows))=cpr::extract_terminal(&ps_miter,pairs)
                .map_err(|e| e.context(cpr::NormalizationError))?{
                if cpr_route{
                    let raw=encode(&ps_miter,&[])?;
                    let ext=encode(&view,&rows)?;
                    let serial_start=Instant::now();
                    let raw_cnf=raw.try_to_dimacs_string(grammar)?;
                    let ext_cnf=ext.try_to_dimacs_string(grammar)?;
                    to_dimacs_time=Some(serial_start.elapsed().as_secs_f64());
                    let graph_deadline=route_start+crate::clock::Duration::from_millis(250);
                    let graph_deadline=deadline.map_or(graph_deadline,|d|d.min(graph_deadline));
                    let selected=cpr::choose_extracted(&raw_cnf,&ext_cnf,graph_deadline);
                    if selected{
                        removed=rows.len();
                        prepared=Some(ext_cnf);ext
                    }else{prepared=Some(raw_cnf);raw}
                }else{
                    removed=rows.len();
                    encode(&view,&rows)?
                }
            }else{encode(&ps_miter,&[])?}
        }else{encode(&ps_miter,&[])?};

        let num_active_vars = ps_miter.v.path_vars.len() - num_qubits;

        // No path variables alone does NOT prove identity (Tr(X) = 0).
        // Prove the encoded WMC exactly: an unweighted tautological CNF
        // has 2^variables satisfying assignments, which must equal the
        // expected unnormalized trace. Never use a floating shortcut.
        let expected_twice_log2 = num_qubits.checked_mul(2)
            .and_then(|twice_n| twice_n.checked_add(num_active_vars))
            .ok_or_else(|| anyhow::anyhow!("WMC normalization overflow"))?;
        // C_raw = 2^m C_ext. Keep printed count and half-units intact.
        // The denominator exponent is 2n+h-2m, NOT 2n+h-m.
        let count_twice_log2=expected_twice_log2.checked_sub(
            removed.checked_mul(2).ok_or_else(||anyhow::anyhow!("CPR extraction overflow").context(cpr::NormalizationError))?
        ).ok_or_else(||anyhow::anyhow!("CPR normalization underflow").context(cpr::NormalizationError))?;
        // Extracted encodings do not take the analytic identity shortcut.
        let analytic_identity = removed==0 &&
            wmc_mgr.has_exact_unweighted_tautology(count_twice_log2);
        let mut printed_count = None;
        if !analytic_identity {
            // Serialize only when a solver actually needs CNF. Reuse precisely
            // these bytes for the subprocess, rather than rendering twice.
            let cnf_string=match prepared {
                Some(cnf)=>cnf,
                None=>{
                    let dimacs_start=Instant::now();
                    let cnf=wmc_mgr.try_to_dimacs_string(grammar)?;
                    to_dimacs_time=Some(dimacs_start.elapsed().as_secs_f64());
                    cnf
                }
            };
            #[cfg(test)]
            if cpr_route {
                println!("CPR_I2B_ROUTE removed={removed} twice={count_twice_log2} header={}",cnf_string.lines().next().unwrap_or(""));
            }

            solver_invoked = true;
            let tool_start = Instant::now();
            let counted = if let Some(counter) = native_counter {
                let _scope = diagnostics::span("solver_supervision");
                let remaining = deadline.map(|d| d.saturating_duration_since(Instant::now()))
                    .unwrap_or_default();
                if remaining.is_zero() {
                    Err(anyhow::anyhow!(crate::solver_process::SolverTimeout))
                } else {
                    match counter(&cnf_string, remaining) {
                        Ok(_) if deadline.is_some_and(|d| Instant::now() >= d) =>
                            Err(anyhow::anyhow!(crate::solver_process::SolverTimeout)),
                        Ok(value) => Ok(value),
                        Err(NativeCounterError::Timeout) =>
                            Err(anyhow::anyhow!(crate::solver_process::SolverTimeout)),
                        Err(NativeCounterError::Failure(error)) => Err(error),
                    }
                }
            } else {
                wmc_mgr.solve_with_deadline_distance_printed_precision_prepared(
                    tool_name, deadline, gpmc_precision_digits, &cnf_string,
                )
            };
            match counted {
                Ok(value) => { printed_count = Some(value); }
                Err(error) if error.downcast_ref::<crate::solver_process::SolverTimeout>().is_some() => {
                    status = EquivalenceStatus::Timeout;
                }
                Err(error) => return Err(error),
            }
            tool_time = Some(tool_start.elapsed().as_secs_f64());
        }

        if let Some(count) = &printed_count {
            use num_rational::BigRational;
            use num_traits::{Signed, ToPrimitive, Zero};
            // Printed-output numerical classification only. The former
            // input-error allowance was a conjectural estimate, not a
            // bound on native solver arithmetic or weight conversion.
            let twice: i32 = count_twice_log2.try_into()
                .map_err(|_| anyhow::anyhow!("WMC normalization outside exact transport range"))?;
            #[cfg(test)]
            if cpr_route {
                println!("CPR_I2B_COUNT twice={twice} removed={removed} real={} imag={}",count.real,count.imag);
            }
            let observed = crate::precision_count::classify_with_uncertainty(
                count, twice, &eps.to_string(), &BigRational::zero(),
            )?;
            let printed = observed;
            if tool_name == "ganak" {
                wmc_print_resolution_distance =
                    crate::precision_count::ganak_print_resolution_distance(
                        count, twice, &eps.to_string(),
                    )?;
            }
            use crate::precision_count::PrintedVerdict;
            wmc_printed_verdict = Some(match printed {
                PrintedVerdict::Equivalent => "equivalent",
                PrintedVerdict::NotEquivalent => "not_equivalent",
                PrintedVerdict::UnknownResolution => "unknown",
                PrintedVerdict::UnknownDistanceRange => "unknown",
            });
            wmc_precision_reason = Some(match observed {
                PrintedVerdict::UnknownResolution if tool_name == "ganak" =>
                    "ganak_point_estimate_resolution_limited",
                PrintedVerdict::UnknownResolution => "insufficient_printed_resolution",
                PrintedVerdict::UnknownDistanceRange => "distance_interval_outside_tolerance",
                _ => "printed_count_uncertified_solver_arithmetic",
            });
            // Printed-rounding intervals are only diagnostics. Both GPMC
            // and Ganak use the same projective-distance decision based on
            // their finite printed count's center value. An overshoot or
            // coarse stdout can warn, but cannot override the distance.
            // Keep observed for wmc_printed_verdict and precision provenance.
            let numeric = crate::precision_count::observed_distance_verdict(
                count, twice, &eps.to_string(),
            )?;
            status = match numeric {
                PrintedVerdict::NotEquivalent => EquivalenceStatus::NotEquivalent,
                PrintedVerdict::Equivalent => {
                    let r = count.real.clone();
                    let i = count.imag.clone();
                    let scale = r.abs() + i.abs();
                    if scale.is_zero() { EquivalenceStatus::Unknown } else {
                        let x = (r / &scale).to_f64();
                        let y = (i / &scale).to_f64();
                        match (x, y) {
                            (Some(re), Some(im)) if re.is_finite() && im.is_finite() => {
                                if im.atan2(re).abs() < wmc_phase_tolerance {
                                    EquivalenceStatus::Equivalent
                                } else { EquivalenceStatus::EquivalentUpToGlobalPhase }
                            }
                            _ => EquivalenceStatus::Unknown,
                        }
                    }
                }
                PrintedVerdict::UnknownResolution | PrintedVerdict::UnknownDistanceRange =>
                    EquivalenceStatus::Unknown,
            };
            wmc_time = Some(wmc_start.elapsed().as_secs_f64());
        } else if analytic_identity {
            // This is an exact count proof, not a finite-precision observation.
            let _classification_scope = diagnostics::span("classification");
            wmc_time = Some(wmc_start.elapsed().as_secs_f64());
            status = EquivalenceStatus::Equivalent;
            wmc_precision_reason = Some("analytic_unweighted_tautology");
        }
    }

    let total_time = global_start.elapsed().as_secs_f64();
    // Python's public flag indicates an accepted approximate RR verdict;
    // intermediate approximation provenance remains on the residual PathSum.
    let public_rr_approximate = rr_approximate
        && matches!(status, EquivalenceStatus::Equivalent | EquivalenceStatus::EquivalentUpToGlobalPhase)
        && !solver_invoked
        && method != VerificationMethod::WmcOnly;

    Ok(EquivalenceCheckResult {
        qubit_num: num_qubits,
        gate_num1,
        gate_num2,
        method,
        strategy,
        status,
        verification_time: total_time,
        pathsum_time: ps_time,
        to_dimacs_time,
        tool_time,
        wmc_time,
        tool_name: tool_name.to_string(),
        wmc_printed_verdict,
        wmc_precision_reason,
        wmc_print_resolution_distance,
        approximate_distance_tolerance: Some(eps),
        rr_approximate: public_rr_approximate,
        solver_invoked,
        final_ps: ps_miter,
        stage_ledger: stage_session.map(|session| session.snapshot(total_time, ps_time)),
    })
}
mod ganak_distribution;
mod solver_process;

#[cfg(test)]
mod exact_global_phase_verdict_tests {
    use super::*;
    use crate::ir::QuantumOp;
    use crate::rational::{Angle, FreeRational};

    // Rz(theta) = exp(-i*theta/2) P(theta), as complete 2x2 unitaries.
    // A nonzero rational multiple of pi is exactly nonzero mod 2*pi;
    // using floating sin/cos acceptance to call it exactly equal is unsound.
    #[test]
    fn red_near_nonzero_global_phase_is_not_exact_equality() {
        for denom in [1000_i64, 10_000_000_i64] {
            let theta = Angle::new_constant(FreeRational::new(1, denom));
            let rz = vec![QuantumOp::RZ(0, theta.clone())];
            let p_gate = vec![QuantumOp::P(0, theta)];
            for (left, right, direction) in [
                (&rz, &p_gate, "RZ_vs_P"),
                (&p_gate, &rz, "P_vs_RZ"),
            ] {
                let r = check_equivalence(
                    1, left, right,
                    VerificationMethod::ReductionRules,
                    VerificationStrategy::Naive,
                    "gpmc", 30,
                ).unwrap();
                assert!(
                    r.final_ps.is_identity_up_to_phase(),
                    "{direction} must be scalar equivalent: {denom}"
                );
                let phase = r.final_ps.get_global_phase().unwrap();
                assert!(!phase.is_zero(),
                        "exact nonzero phase must not disappear: {denom} {direction}");
                assert_eq!(
                    r.status, EquivalenceStatus::EquivalentUpToGlobalPhase,
                    "{direction} at pi/{denom} must not be labeled exactly equal"
                );
                assert!(r.tool_time.is_none(), "Reduction solved; do not run WMC");
            }
        }
    }

    #[test]
    fn exact_phase_zero_clifford_controls_preserved() {
        let theta = Angle::new_constant(FreeRational::new(1, 8));
        let same = vec![QuantumOp::P(0, theta)];
        let r = check_equivalence(
            1, &same, &same,
            VerificationMethod::ReductionRules,
            VerificationStrategy::Naive,
            "gpmc", 30,
        ).unwrap();
        assert!(r.final_ps.get_global_phase().unwrap().is_zero());
        assert_eq!(r.status, EquivalenceStatus::Equivalent);
        assert!(r.tool_time.is_none());
    }
}

#[cfg(test)]
mod verification_options_contract_tests {
    use super::*;

    #[test]
    fn compact_pi_interval_is_certified_and_strictly_bounded() {
        use num_bigint::BigInt;
        use num_rational::BigRational;
        let (full_lo, full_hi) = certified_pi_interval();
        let (fast_lo, fast_hi) = compact_pi_interval();
        assert!(fast_lo <= full_lo && full_hi <= fast_hi);
        assert!(fast_hi - fast_lo < BigRational::new(BigInt::from(1), BigInt::from(10_u8).pow(39)));
    }

    #[test]
    fn compact_rr_decision_matches_full_pi_near_and_below_threshold() {
        use num_bigint::BigInt;
        use num_rational::BigRational;
        use crate::rational::Rational;
        let phases = [
            (1_i64, 1_000_000_000_i64),
            (1, 100_000_000_000),
            (-1, 10_000_000_000),
            (1, 10_000_000_000_000),
        ];
        for (numer, denom) in phases {
            let coeff = PhaseCoeff {
                constant: Rational::QUARTER,
                radians: Some(BigRational::new(BigInt::from(numer), BigInt::from(denom))),
                symbols: Default::default(),
            };
            for eps in [1e-8_f64, 1e-12, 1e-16, 1e-20, 1e-30, 1e-45] {
                let tolerance = BigRational::from_float(eps).unwrap();
                let full = phase_cycles_upper_target(&coeff, Rational::QUARTER) <= tolerance;
                let compact = phase_cycles_within_tolerance(&coeff, Rational::QUARTER, &tolerance);
                assert_eq!(full, compact, "failed phase {numer}/{denom} at epsilon {eps}");
            }
        }
    }

    #[test]
    fn compact_aggregate_rr_bound_preserves_full_precision_decisions() {
        use num_traits::Zero;
        use crate::rational::{Angle, Rational};
        use num_bigint::BigInt;
        use num_rational::BigRational;
        let mut ps = PathSum::new(16);
        for (i, literal) in [
            "3.1415926535897931", "3.1415926535897911",
        ].into_iter().cycle().take(8).enumerate() {
            let angle = Angle::from_qasm_str(literal).unwrap();
            let radians = angle.radians.unwrap()
                / BigRational::from_integer(BigInt::from(-2));
            ps.p.add_term(vec![i as u32], PhaseCoeff {
                constant: Rational::HALF,
                radians: Some(radians),
                symbols: Default::default(),
            });
        }
        let compact = rr_residual_upper_cycles_with_pi(&ps, compact_pi_interval()).unwrap();
        let full = rr_residual_upper_cycles(&ps).unwrap();
        assert!(compact >= full, "outward compact interval must not understate the full bound");
        for epsilon in [1e-8_f64, 1e-10, 1e-12, 1e-16, 1e-20, 1e-30, 1e-45] {
            let cap = BigRational::from_float(epsilon).unwrap();
            let expected = !full.is_zero() && full < cap;
            assert_eq!(
                rr_within_tolerance(&ps, epsilon),
                expected,
                "aggregate RR decision changed at epsilon {epsilon}"
            );
        }
    }

    #[test]
    fn native_default_thresholds_match_python_public_defaults() {
        let options = VerificationOptions::default();
        assert_eq!(options.method, VerificationMethod::Hybrid);
        assert_eq!(options.strategy, VerificationStrategy::Difference);
        assert_eq!(options.tool_name, "gpmc");
        assert_eq!(options.timeout_secs, 600);
        assert_eq!(options.wmc_phase_tolerance, 1e-8);
        assert_eq!(options.approximate_distance_tolerance, Some(1e-8));
        assert_eq!(options.gpmc_precision_digits, 30);
    }

    #[test]
    fn legacy_and_typed_native_entrypoints_share_reduction_results() {
        let old = check_equivalence(
            1, &[], &[], VerificationMethod::ReductionRules,
            VerificationStrategy::Naive, "gpmc", 20,
        ).expect("legacy native verification");
        let typed = check_equivalence_with_options(
            1, &[], &[],
            &VerificationOptions {
                method: VerificationMethod::ReductionRules,
                strategy: VerificationStrategy::Naive,
                timeout_secs: 20,
                ..VerificationOptions::default()
            },
        ).expect("typed native verification");
        assert_eq!(old.status, EquivalenceStatus::Equivalent);
        assert_eq!(typed.status, old.status);
        assert!(old.tool_time.is_none());
        assert!(typed.tool_time.is_none());
    }

    #[test]
    fn typed_approximate_distance_preserves_rr_fast_path_and_strict_negative() {
        use crate::ir::QuantumOp;
        use crate::rational::{Angle, FreeRational};
        let opts = VerificationOptions {
            method: VerificationMethod::ReductionRules,
            strategy: VerificationStrategy::Naive,
            approximate_distance_tolerance: Some(2e-4),
            ..VerificationOptions::default()
        };
        let exact = check_equivalence_with_options(1, &[], &[], &opts).unwrap();
        assert_eq!(exact.status, EquivalenceStatus::Equivalent);
        assert!(exact.wmc_time.is_none());
        assert!(exact.tool_time.is_none());
        // RR-only reports source-exact inequivalence; it does not infer
        // projective-distance separation from that strict verdict.
        // Hybrid/WMC-only retain the independent distance predicate.
        let rotated = vec![QuantumOp::RZ(
            0, Angle::new_constant(FreeRational::new(1, 20_000)),
        )];
        let unresolved = check_equivalence_with_options(
            1, &[], &rotated, &opts,
        ).unwrap();
        assert_eq!(unresolved.status, EquivalenceStatus::NotEquivalent);
        assert!(unresolved.wmc_time.is_none());
        assert!(unresolved.tool_time.is_none());
    }

    #[test]
    fn zero_rr_tolerance_is_valid_and_retains_exact_clifford_identity() {
        let mut options = VerificationOptions {
            method: VerificationMethod::ReductionRules,
            strategy: VerificationStrategy::Naive,
            rr_tolerance: 0.0,
            ..VerificationOptions::default()
        };
        let exact = check_equivalence_with_options(1, &[], &[], &options)
            .expect("zero RR tolerance must be accepted");
        assert_eq!(exact.status, EquivalenceStatus::Equivalent);
        assert!(!exact.rr_approximate);
        assert!(!exact.solver_invoked);
        options.rr_tolerance = -1e-10;
        assert!(check_equivalence_with_options(1, &[], &[], &options).is_err());
        options.rr_tolerance = f64::NAN;
        assert!(check_equivalence_with_options(1, &[], &[], &options).is_err());
    }

    #[test]
    fn custom_rr_tolerance_changes_near_identity_without_mutating_source() {
        use crate::ir::QuantumOp;
        use crate::rational::{Angle, FreeRational};
        // Source-exact Rz(pi/1e9) is not the identity, but has a
        // non-global phase residual much smaller than a 1e-8 cycle
        // RR coefficient threshold.
        let near = vec![QuantumOp::RZ(
            0, Angle::new_constant(FreeRational::new(1, 1_000_000_000)),
        )];
        let mut settings = VerificationOptions {
            method: VerificationMethod::ReductionRules,
            strategy: VerificationStrategy::Naive,
            rr_tolerance: 1e-8,
            ..VerificationOptions::default()
        };
        let accepted = check_equivalence_with_options(1, &[], &near, &settings).unwrap();
        assert_eq!(accepted.status, EquivalenceStatus::Equivalent);
        assert!(accepted.rr_approximate);
        assert!(!accepted.solver_invoked);
        assert!(accepted.tool_time.is_none());
        assert!(accepted.final_ps.p.terms.keys().all(|monomial| monomial.is_empty()),
                "Approximate RR may discard non-global working terms, not scalar phase");
        assert!(accepted.final_ps.p.terms.contains_key(&Vec::new()),
                "Rz global phase must remain unrounded");
        settings.rr_tolerance = 1e-12;
        let strict = check_equivalence_with_options(1, &[], &near, &settings).unwrap();
        assert_eq!(strict.status, EquivalenceStatus::NotEquivalent);
        assert!(!strict.rr_approximate);
        assert!(!strict.solver_invoked);
    }

    #[test]
    fn hybrid_fallback_wmc_consumes_final_tolerant_rr_residual() {
        use crate::ir::QuantumOp;
        use crate::rational::{Angle, FreeRational};
        // RZ creates a tiny non-global phase that tolerant RR removes.
        // X keeps the miter non-identity, forcing Hybrid to use WMC.
        let source = vec![
            QuantumOp::RZ(0, Angle::new_constant(FreeRational::new(1, 1_000_000_000))),
            QuantumOp::X(0),
        ];
        let mut settings = VerificationOptions {
            method: VerificationMethod::ReductionRules,
            strategy: VerificationStrategy::Naive,
            rr_tolerance: 1e-8,
            ..VerificationOptions::default()
        };
        let reduced = check_equivalence_with_options(1, &[], &source, &settings)
            .expect("RR-only residual");
        assert!(reduced.final_ps.rr_approximate,
                "RR must have actually removed a tiny non-global phase");
        assert!(!reduced.solver_invoked);

        settings.method = VerificationMethod::Hybrid;
        settings.rr_tolerance = 1e-8;
        let hybrid = check_equivalence_with_options(1, &[], &source, &settings)
            .expect("Hybrid one-qubit fallback");
        settings.method = VerificationMethod::WmcOnly;
        let original = check_equivalence_with_options(1, &[], &source, &settings)
            .expect("WMC-only original-source control");

        assert!(hybrid.solver_invoked, "unresolved Hybrid must invoke WMC");
        assert!(hybrid.final_ps.rr_approximate,
                "WMC must receive the final tolerance-reduced RR residual");
        assert!(!hybrid.rr_approximate,
                "public RR approximation flag identifies RR-decided positives");
        assert_eq!(hybrid.final_ps.p.terms, reduced.final_ps.p.terms,
                "Hybrid WMC must encode the RR-only residual as-is");
        assert_eq!(hybrid.final_ps.f.functions, reduced.final_ps.f.functions);
        assert_eq!(hybrid.status, original.status,
                "this robustly negative oracle must remain unchanged");
    }

    #[test]
    fn rr_residual_aggregate_bound_is_shared_by_rr_only_and_hybrid() {
        use crate::rational::Rational;
        let mut ps = PathSum::new(2);
        let coeff = PhaseCoeff::new_constant(Rational::new(1, 100_000_000));
        ps.p.add_term(vec![0], coeff.clone());
        ps.p.add_term(vec![1], coeff);
        assert!(!rr_within_tolerance(&ps, 1.5e-8),
                "sum of two 1e-8 cycle terms must exceed 1.5e-8");
        assert!(rr_within_tolerance(&ps, 3e-8),
                "RR uses its own aggregate bound, independent of the WMC distance");
        assert!(!rr_within_tolerance(&ps, 1.9e-8),
                "RR must reject aggregate phase bounds above its tolerance");
        ps.p.add_term(
            vec![0, 1], PhaseCoeff::new_symbolic(42, crate::rational::FreeRational::new(1, 10))
        );
        assert!(rr_residual_upper_cycles(&ps).is_none(),
                "unbound symbolic phase must fail closed");
    }

    #[test]
    fn source_radian_pi_cancellation_uses_certified_rr_interval() {
        use crate::rational::{Angle, Rational};
        let mut ps = PathSum::new(16);
        // Four terms each for the two exact decimal literals in the
        // Qiskit-transpiled Graphstate16 source contract.
        for (i, literal) in [
            "3.1415926535897931", "3.1415926535897911"
        ].into_iter().cycle().take(8).enumerate() {
            let angle = Angle::from_qasm_str(literal).expect("exact decimal source");
            let rad = angle.radians.expect("decimal radian coefficient")
                / num_rational::BigRational::from_integer(num_bigint::BigInt::from(-2));
            let coeff = PhaseCoeff {
                constant: Rational::HALF,
                radians: Some(rad),
                symbols: Default::default(),
            };
            ps.p.add_term(vec![i as u32], coeff);
        }
        assert!(rr_within_tolerance(&ps, 1e-10),
                "source-exact pi cancellation is below the public RR tolerance");
        assert!(!rr_within_tolerance(&ps, 1e-18),
                "nonzero source residual must not be classified as exact");
        let mut outside = PathSum::new(1);
        let angle = Angle::from_qasm_str("3.1415936535897931").unwrap();
        outside.p.add_term(vec![0], PhaseCoeff {
            constant: Rational::HALF,
            radians: angle.radians.map(|r| -r / num_rational::BigRational::from_integer(
                num_bigint::BigInt::from(2)
            )),
            symbols: Default::default(),
        });
        assert!(!rr_within_tolerance(&outside, 1e-10),
                "a genuine 1e-6 radian mismatch cannot pass the RR guard");
    }

    #[test]
    fn typed_approximate_distance_rejects_conflicting_inputs() {
        let invalid = VerificationOptions {
            approximate_distance_tolerance: Some(f64::NAN),
            ..VerificationOptions::default()
        };
        assert!(check_equivalence_with_options(1, &[], &[], &invalid).is_err());
        let defaulted = VerificationOptions {
            approximate_distance_tolerance: None,
            ..VerificationOptions::default()
        };
        let result = check_equivalence_with_options(1, &[], &[], &defaulted).unwrap();
        assert_eq!(result.approximate_distance_tolerance, Some(1e-8));
    }

    #[test]
    fn typed_options_reject_invalid_thresholds_before_solver() {
        let bad = VerificationOptions {
            wmc_phase_tolerance: 0.0,
            ..VerificationOptions::default()
        };
        assert!(check_equivalence_with_options(1, &[], &[], &bad).is_err());
    }
}


#[cfg(test)]
mod rr_integer_compact_candidate_tests {
    use super::*;
    #[test]
    fn candidate_agrees_with_original_boundary_and_phase_domains() {
        let sources = [
            "0.0000000001", "0.000000001", "0.0000000010000000001",
            "-0.0000000001", "1.6198837120072371",
            "-2.5802058126763807", "2.0330832984526417",
            "1.1085093551371514", "-3.141592653589793",
            "3.141592653589793", "0.39269908169872414",
            "-0.39269908169872414", "6.283185307179586",
            "-6.283185307179586", "100.12345678901234",
            "-100.12345678901234", "pi/8", "pi/2", "0",
        ];
        let targets = [
            crate::rational::Rational::ZERO,
            crate::rational::Rational::HALF,
            crate::rational::Rational::QUARTER,
            crate::rational::Rational::THREE_QUARTERS,
        ];
        let tolerances = [0.0, 1e-20, 1e-16, 1e-12, 1e-10, 1e-8, 1e-4];
        for source in sources {
            let coeff = crate::rational::Angle::from_qasm_str(source)
                .unwrap().to_phase_coeff();
            for target in targets {
                for eps in tolerances {
                    let bound = num_rational::BigRational::from_float(eps).unwrap();
                    let original = (coeff.radians.is_some()
                        && phase_cycles_upper_target_with_pi(
                            &coeff, target, compact_pi_interval()) <= bound)
                        || phase_cycles_upper_target(&coeff, target) <= bound;
                    let candidate = phase_cycles_within_tolerance(&coeff, target, &bound);
                    assert_eq!(candidate, original,
                        "source={source} target={target:?} eps={eps}");
                }
            }
        }
    }
}

#[cfg(test)]
mod cpr_native_handoff_tests {
    use super::*;
    use crate::ir::QuantumOp;
    use crate::rational::{Angle, FreeRational};

    // Construct an exact inverse-HH output lift on a trusted original
    // residual. This exercises raw native WMC with h+2, no extracted
    // integrator or Elim event, and no research fixed-precision solver.
    fn output_lift(mut ps: PathSum) -> PathSum {
        let old = ps.f.functions[0].clone();
        let u = ps.v.get_fresh_var();
        let z = ps.v.get_fresh_var();
        ps.p.add_term(vec![u,z], PhaseCoeff::HALF);
        for mut m in old {
            m.push(z);
            m.sort_unstable();
            m.dedup();
            ps.p.add_term(m, PhaseCoeff::HALF);
        }
        ps.f.functions[0] = [vec![u]].into_iter().collect();
        ps
    }

    #[test]
    fn i1a_raw_lift_uses_native_phase_verdict_and_error_contract() {
        let theta=Angle::new_constant(FreeRational::new(1,2));
        let cases: [(&str,Vec<QuantumOp>,Vec<QuantumOp>,EquivalenceStatus);3] = [
            ("identity",vec![QuantumOp::H(0),QuantumOp::H(0)],vec![],EquivalenceStatus::Equivalent),
            ("global_phase",vec![QuantumOp::RZ(0,theta.clone())],vec![QuantumOp::P(0,theta)],EquivalenceStatus::EquivalentUpToGlobalPhase),
            ("negative",vec![QuantumOp::X(0)],vec![],EquivalenceStatus::NotEquivalent),
        ];
        for (name,a,b,expected) in cases {
            let opts=VerificationOptions{
                method:VerificationMethod::Hybrid,
                strategy:VerificationStrategy::Difference,
                rr_tolerance:0.0,timeout_secs:27,
                gpmc_precision_digits:90,
                ..VerificationOptions::default()
            };
            let ordinary=check_equivalence_with_options(1,&a,&b,&opts).expect("native source");
            assert_eq!(ordinary.status,expected,"{name}: ordinary source");
            assert!(!ordinary.rr_approximate);
            let raw=output_lift(ordinary.final_ps);
            assert_eq!(raw.v.path_vars.len(),3,"{name}: exactly two fresh bits");
            let phase=raw.p.terms.clone();
            let f=raw.f.functions.clone();
            let start=Instant::now();
            let result=finish_native_verification(
                raw.clone(),1,a.len(),b.len(),VerificationMethod::Hybrid,
                VerificationStrategy::Difference,"gpmc",1e-8,0.0,1e-8,90,
                start,start,start.checked_add(std::time::Duration::from_secs(27)),None,None,false,None
            ).expect("native lifted WMC");
            assert_eq!(result.status,expected,"{name}: native lifted");
            assert!(result.solver_invoked&&!result.rr_approximate);
            assert_eq!(result.final_ps.p.terms,phase);
            assert_eq!(result.final_ps.f.functions,f);
            assert_eq!(result.final_ps.v.path_vars,raw.v.path_vars);
            assert_eq!((result.qubit_num,result.gate_num1,result.gate_num2),(1,a.len(),b.len()));
            assert_eq!(result.approximate_distance_tolerance,Some(1e-8));
            assert!(result.wmc_precision_reason.is_some());
            let start=Instant::now();
            let timed=finish_native_verification(
                raw.clone(),1,a.len(),b.len(),VerificationMethod::Hybrid,
                VerificationStrategy::Difference,"gpmc",1e-8,0.0,1e-8,90,
                start,start,Some(start),None,None,false,None
            ).expect("expired native handoff");
            assert_eq!(timed.status,EquivalenceStatus::Timeout);
            assert!(!timed.solver_invoked);
            let start=Instant::now();
            let error=finish_native_verification(
                raw,1,a.len(),b.len(),VerificationMethod::Hybrid,
                VerificationStrategy::Difference,"unsupported-cpr-i1a",1e-8,0.0,1e-8,90,
                start,start,start.checked_add(std::time::Duration::from_secs(27)),None,None,false,None
            );
            assert!(error.is_err(),"{name}: unsupported solver is an error, not a verdict");
            println!("CPR_I1A_CASE case={name} status={expected:?} raw_lift=true native_solver=true timeout_no_solver=true unsupported_solver_error=true");
        }
        println!("CPR_I1A_GATE cases=3 native_handoff=true phase=true timeout=true error=true");
    }
}


#[cfg(test)]
mod cpr_native_extraction_tests {
    use super::*;
    use crate::rational::{Angle,FreeRational};
    #[test]
    fn i2a_extraction_uses_original_native_handoff(){
        use QuantumOp::*;
        let theta=Angle::new_constant(FreeRational::new(1,2));
        let cases=[
            ("identity",vec![H(0),H(0)],vec![],EquivalenceStatus::Equivalent),
            ("global_phase",vec![RZ(0,theta.clone())],vec![P(0,theta)],EquivalenceStatus::EquivalentUpToGlobalPhase),
            ("negative",vec![X(0)],vec![],EquivalenceStatus::NotEquivalent),
        ];
        for (name,a,b,expected) in cases{
            let built=cpr::build_difference(1,&a,&b,Instant::now()+std::time::Duration::from_secs(15)).unwrap();
            assert!(built.pairs.is_empty());
            for m in [1usize,2] {
                let mut raw=built.residual.clone();
                let pairs:Vec<_>=(0..m).map(|_|cpr::lift_output(&mut raw,0)).collect();
                let (view,rows)=cpr::extract_terminal(&raw,&pairs).unwrap().unwrap();
                assert_eq!(rows.len(),m);
                assert_eq!(view.v.path_vars.len()+m,raw.v.path_vars.len());
                let phase=raw.p.terms.clone();
                #[cfg(feature = "rawmocs-native")]
                let solvers: [(&str, Option<&NativeCounter<'_>>); 2] =
                    [("gpmc", None), ("rawmocs", Some(&rawmocs_native::solve))];
                #[cfg(not(feature = "rawmocs-native"))]
                let solvers: [(&str, Option<&NativeCounter<'_>>); 1] = [("gpmc", None)];
                for (solver, counter) in solvers {
                    for mode in [None,Some(pairs.as_slice())]{
                        let start=Instant::now();
                        let result=finish_native_verification(
                            raw.clone(),1,a.len(),b.len(),VerificationMethod::Hybrid,VerificationStrategy::Difference,
                            solver,1e-8,0.0,1e-8,30,start,start,
                            start.checked_add(std::time::Duration::from_secs(27)),None,mode,false,counter
                        ).unwrap();
                        assert_eq!(result.status,expected,"{name} m={m}");
                        assert!(result.solver_invoked&&!result.rr_approximate);
                        assert_eq!(result.final_ps.p.terms,phase);
                        assert_eq!(result.final_ps.f.functions,raw.f.functions);
                        assert_eq!(result.final_ps.v.path_vars,raw.v.path_vars);
                    }
                }
                println!("CPR_I2A_CASE case={name} raw_and_extracted={expected:?} m={m}");
            }
        }
        println!("CPR_I2A_GATE cases=6 raw_extracted_native_parity=true");
    }
}

#[cfg(test)]
mod cpr_native_router_tests {
    use super::*;
    #[test]
    #[ignore = "source-locked G2b harness supplies one QASM pair and pinned GPMC"]
    fn i2b_locked_source_worker(){
        // One subprocess per original heavy coordinate, no synthetic lift.
        let source=std::env::var("CRR_SOURCE").expect("run through the G2b source-locked harness");
        let target=std::env::var("CRR_TARGET").expect("run through the G2b source-locked harness");
        let (a,n)=crate::qasm::parse_qasm_str(&std::fs::read_to_string(source).unwrap()).unwrap();
        let (b,m)=crate::qasm::parse_qasm_str(&std::fs::read_to_string(target).unwrap()).unwrap();
        assert_eq!(n,m);
        let start=Instant::now();
        let build_deadline=start+crate::clock::Duration::from_secs(15);
        let deadline=start+crate::clock::Duration::from_secs(27);
        let built=cpr::build_difference(n,&a,&b,build_deadline).unwrap();
        assert_eq!(built.gates_applied,a.len()+b.len());
        let pairs=built.pairs;
        let twice=n+built.residual.v.path_vars.len();
        println!("CPR_I2B_BUILD pairs={} twice={twice} gates={}",pairs.len(),built.gates_applied);
        let result=finish_native_verification(
            built.residual,n,a.len(),b.len(),VerificationMethod::Hybrid,VerificationStrategy::Difference,
            "gpmc",1e-8,0.0,1e-8,90,start,start,Some(deadline),None,Some(&pairs),true,None
        ).unwrap();
        assert!(result.solver_invoked&&!result.rr_approximate);
        assert_eq!(n+result.final_ps.v.path_vars.len(),twice);
        println!("CPR_I2B_RESULT status={:?} total_s={} pathsum_s={} solve_s={:?} precision_reason={:?}",result.status,result.verification_time,result.pathsum_time,result.tool_time,result.wmc_precision_reason);
    }
}

// Explicit experimental interface. No arbitrary residual or default selection.
#[cfg(all(feature="experimental-cpr", not(target_arch="wasm32")))]
mod cpr_optin;
#[cfg(all(feature="experimental-cpr", not(target_arch="wasm32")))]
#[doc(hidden)]
pub use cpr_optin::{check_equivalence_cpr_experimental, CprErrorKind};
