"""Stage an isolated RaWMoCS research overlay on the pinned source, not dev/main."""
from pathlib import Path
import sys

def edit(path, rules):
    data = path.read_text()
    for old, new in rules:
        if data.count(old) != 1:
            raise ValueError(f"unexpected source anchor in {path}: {old[:90]!r}")
        data = data.replace(old,new)
    return data

root=Path(sys.argv[1]) / "src"
lib,pre=root/"lib.rs",root/"factor_prejoin.rs"
lib_next=edit(lib,[
("""fn parse_emitted_control(
    raw: &str,
    bits: u32,
    token: Option<&CancellationToken>,
) -> Result<Problem, String> {
    check_cancel(token)?;""",
"""fn parse_emitted_control(
    raw: &str,
    bits: u32,
    token: Option<&CancellationToken>,
) -> Result<Problem, String> {
    parse_emitted_once(raw, bits, token, None)
}

fn parse_emitted_once(
    raw: &str,
    bits: u32,
    token: Option<&CancellationToken>,
    mut exact: Option<&mut Vec<[factor_prejoin::R; 2]>>,
) -> Result<Problem, String> {
    check_cancel(token)?;"""),
("""    let mut assigned = vec![[false; 2]; n];
    let mut clauses = Vec::with_capacity(declared);
    let mut clause_started = false;
    for line in lines {""",
"""    let mut weights = if let Some(table) = &mut exact {
        table.resize_with(n, || [factor_prejoin::one(), factor_prejoin::one()]);
        Vec::new()
    } else {
        weights
    };
    let mut assigned = vec![[false; 2]; n];
    let mut clauses = Vec::with_capacity(declared);
    let mut clause_started = false;
    for line in lines {"""),
# Avoid building then dropping the unused MPFR table on the exact arm.
("""    let mut weights = vec![
        Weights {
            positive: C::one(bits),
            negative: C::one(bits)
        };
        n
    ];
    let mut weights = if let Some(table) = &mut exact {""",
"""    let mut weights = if let Some(table) = &mut exact {"""),
("""        Vec::new()
    } else {
        weights
    };
    let mut assigned""",
"""        Vec::new()
    } else {
        vec![Weights { positive: C::one(bits), negative: C::one(bits) }; n]
    };
    let mut assigned"""),
("""            // Strict exact decimal grammar shared with the contraction kernel.
            factor_prejoin::decimal(f[4])?;
            factor_prejoin::decimal(f[5])?;
            let value = C::decimal(bits, f[4], f[5])?;
            if side == 0 {
                weights[var - 1].positive = value;
            } else {
                weights[var - 1].negative = value;
            }
        } else {
            clause_started = true;
            if f.last() != Some(&"0") {
                return Err("unterminated clause".into());
            }
            let mut clause""",
"""            // Parse the same exact decimal grammar, but retain the rationals
            // only on the explicitly requested exact-only research arm.
            if let Some(table) = &mut exact {
                table[var - 1][1 - side] = (factor_prejoin::decimal(f[4])?, factor_prejoin::decimal(f[5])?);
            } else {
                factor_prejoin::decimal(f[4])?;
                factor_prejoin::decimal(f[5])?;
                let value = C::decimal(bits, f[4], f[5])?;
                if side == 0 {
                    weights[var - 1].positive = value;
                } else {
                    weights[var - 1].negative = value;
                }
            }
        } else {
            clause_started = true;
            if f.last() != Some(&"0") {
                return Err("unterminated clause".into());
            }
            let mut clause"""),
("    Text(&'a str),\n}", "    Text(&'a str),\n    ResearchExactPrejoin(&'a str),\n}"),
("""/// Cooperative cancellation for file input; blocking OS I/O cannot be interrupted.""",
"""/// Explicit, isolated Prejoin input experiment. No Auto/General fallback:
/// the exact-only problem does not contain approximate MPFR input weights.
#[doc(hidden)]
pub fn research_solve_prejoin_once(
    raw: &str, precision: Precision, timeout_ms: u64, token: Option<&CancellationToken>,
) -> Result<SolveReport, SolveFailure> {
    let options = SolveOptions { mode: SolverMode::Prejoin, precision,
        timeout_ms: Some(timeout_ms), large_general: false };
    solve_source(Source::ResearchExactPrejoin(raw), options.into(),
        SolveDiagnostics::default(), token)
}

/// Cooperative cancellation for file input; blocking OS I/O cannot be interrupted."""),
("""            Source::Text(text) => {
                if text.len() as u64 > MAX_SOURCE_BYTES""",
"""            Source::Text(text) | Source::ResearchExactPrejoin(text) => {
                if text.len() as u64 > MAX_SOURCE_BYTES"""),
("""    let parsed = if large_general {""",
"""    let mut exact = matches!(source, Source::ResearchExactPrejoin(_)).then(Vec::new);
    let parsed = if large_general {"""),
("""            Source::Text(text) => {
                parse_large_control""",
"""            Source::Text(text) | Source::ResearchExactPrejoin(text) => {
                parse_large_control"""),
("""        parse_emitted_control(&raw, bits, token)
    };
    let problem""",
"""        parse_emitted_once(&raw, bits, token, exact.as_mut())
    };
    let problem"""),
("""    } else {
        solve_until(&problem, &raw, bits, mode, deadline, diagnostics)?
    };""",
"""    } else if let Some(weights) = exact {
        deadline.check("solver deadline")?;
        (factor_prejoin::solve_weight_input(&problem, factor_prejoin::WeightInput::Exact(weights),
            bits, deadline, false, diagnostics)?, "prejoin")
    } else {
        solve_until(&problem, &raw, bits, mode, deadline, diagnostics)?
    };"""),
])
pre_next=edit(pre,[
("type R = (Rational, Rational);","pub(crate) type R = (Rational, Rational);"),
("fn one() -> R {","pub(crate) fn one() -> R {"),
("        p,\n        raw,\n        d,\n        LocalPolicy {\n            incremental,","        p,\n        WeightInput::Text(raw),\n        d,\n        LocalPolicy {\n            incremental,"),
("""fn local_frontier_diagnostic<const PROFILE: bool, const ADJ: bool>(
    p: &Problem,
    raw: &str,""",
"""pub(crate) enum WeightInput<'a> {
    Text(&'a str),
    Exact(Vec<[R; 2]>),
}

fn local_frontier_diagnostic<const PROFILE: bool, const ADJ: bool>(
    p: &Problem,
    weight_input: WeightInput<'_>,"""),
("""    let mut weights = vec![[one(), one()]; p.n];
    for line in raw.lines() {
        let a: Vec<_> = line.split_whitespace().collect();
        if a.len() == 7 && a[..3] == ["c", "p", "weight"] {
            let l: i32 = a[3].parse().map_err(|_| "weight literal")?;
            weights[l.unsigned_abs() as usize - 1][usize::from(l > 0)] =
                checked((decimal(a[4])?, decimal(a[5])?))?;
        }
    }""",
"""    let weights = match weight_input {
        WeightInput::Text(raw) => {
            let mut weights = vec![[one(), one()]; p.n];
            for line in raw.lines() {
                let a: Vec<_> = line.split_whitespace().collect();
                if a.len() == 7 && a[..3] == ["c", "p", "weight"] {
                    let l: i32 = a[3].parse().map_err(|_| "weight literal")?;
                    weights[l.unsigned_abs() as usize - 1][usize::from(l > 0)] =
                        checked((decimal(a[4])?, decimal(a[5])?))?;
                }
            }
            weights
        }
        WeightInput::Exact(weights) => {
            debug_assert_eq!(weights.len(), p.n);
            for pair in &weights {
                for (re, im) in pair {
                    if [re, im].iter().any(|r| r.numer().significant_bits().max(r.denom().significant_bits()) > EXACT_BITS) {
                        return Err("exact local bit cap".into());
                    }
                }
            }
            weights
        }
    };"""),
("""    let start = Instant::now();
    let planning_budget =
        (d.deadline.saturating_duration_since(start) * 2 / 3)""",
"""    solve_weight_input(p, WeightInput::Text(raw), bits, d, frontier, diagnostics)
}

pub(crate) fn solve_weight_input(
    p: &Problem, input: WeightInput<'_>, bits: u32, d: Control<'_>,
    frontier: bool, diagnostics: &mut SolveDiagnostics,
) -> Result<Outcome, String> {
    let start = Instant::now();
    let planning_budget =
        (d.deadline.saturating_duration_since(start) * 2 / 3)"""),
("""    let (fs, nodes, scalar, local) = local_frontier_diagnostic::<false, true>(
        p,
        raw,""",
"""    let (fs, nodes, scalar, local) = local_frontier_diagnostic::<false, true>(
        p,
        input,"""),
])
lib.write_text(lib_next)
pre.write_text(pre_next)
