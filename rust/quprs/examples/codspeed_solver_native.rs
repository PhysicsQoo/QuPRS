//! Benchmark-only production native entry point; no PyO3, no CLI shim for RaWMoCS.
//! All benchmark identities and fixtures are owned by native_solver_matrix.py.
#[cfg(all(feature = "rawmocs-native", not(target_arch = "wasm32")))]
fn main() -> anyhow::Result<()> {
    use anyhow::{anyhow, ensure};
    use quprs::{check_equivalence_with_options, qasm, VerificationMethod, VerificationOptions, VerificationStrategy};
    use std::{env, fs, path::Path};

    let a: Vec<String> = env::args().collect();
    match a.get(1).map(String::as_str) {
        Some("verify") => {
            ensure!(a.len() == 8, "verify SOLVER METHOD STRATEGY LHS RHS EXPECTED");
            let (left, n) = qasm::parse_file(Path::new(&a[5])).map_err(|e| anyhow!("{e}"))?;
            let (right, m) = qasm::parse_file(Path::new(&a[6])).map_err(|e| anyhow!("{e}"))?;
            ensure!(n == m && n > 0, "source width mismatch");
            let method = match a[3].as_str() {
                "hybrid" => VerificationMethod::Hybrid,
                "wmc_only" => VerificationMethod::WmcOnly,
                _ => anyhow::bail!("unsupported method"),
            };
            let strategy = match a[4].as_str() {
                "Difference" => VerificationStrategy::Difference,
                "proportional" => VerificationStrategy::Proportional,
                _ => anyhow::bail!("unsupported strategy"),
            };
            ensure!(matches!(a[2].as_str(), "gpmc" | "rawmocs"), "unsupported solver");
            let options = VerificationOptions {
                method, strategy, tool_name: a[2].clone(),
                timeout_secs: if env::var("QUPRS_RAWMOCS_MATRIX_EXTENDED").as_deref() == Ok("1") {120} else {30},
                rr_tolerance: 1e-10, approximate_distance_tolerance: Some(1e-8),
                wmc_phase_tolerance: 1e-8, phase_tolerance: 1e-8,
                gpmc_precision_digits: 30, ..Default::default()
            };
            let result = check_equivalence_with_options(n, &left, &right, &options)?;
            ensure!(result.solver_invoked && result.tool_name == a[2], "solver not invoked");
            let verdict = result.equivalent();
            ensure!(if a[7] == "positive" {matches!(verdict, "equivalent" | "equivalent*")} else {verdict == a[7]}, "unexpected verdict {verdict}");
            println!("NATIVE_VERIFY {} {} {}", a[2], verdict, result.solver_invoked);
        }
        Some("rawmocs-count") => {
            ensure!(a.len() == 3);
            use rawmocs_mpfr::{solve_text, Precision, SolveOptions};
            let input = fs::read_to_string(&a[2])?;
            let r = solve_text(&input, SolveOptions {
                precision: Precision::Digits30, timeout_ms: Some(120_000), ..Default::default()
            }).map_err(|e| anyhow!("{e}"))?;
            ensure!(r.sat && r.precision == Precision::Digits30);
            ensure!(r.real_mpfr().binary().precision_bits == 100 && r.imag_mpfr().binary().precision_bits == 100);
            println!("NATIVE_COUNT {} {}", r.real, r.imag);
        }
        Some("parse-gpmc") => {
            ensure!(a.len() == 3);
            let out = fs::read_to_string(&a[2])?;
            let precision: Vec<_> = out.lines().filter_map(|l| l.strip_prefix("c o precision ")).collect();
            ensure!(precision.len() == 1 && precision[0].trim() == "30", "unexpected GPMC precision");
            let count = quprs::precision_count::parse_stdout(&out)?;
            println!("NATIVE_COUNT {} {}", count.real, count.imag);
        }
        _ => anyhow::bail!("expected verify, rawmocs-count, or parse-gpmc"),
    }
    Ok(())
}

#[cfg(not(all(feature = "rawmocs-native", not(target_arch = "wasm32"))))]
fn main() {
    panic!("native solver benchmark requires the rawmocs-native feature");
}
