//! Experiment-only adapter. Both arms build into one binary and share input/options.
use quprs::{
    check_equivalence_cpr_experimental, check_equivalence_with_options, qasm::parse_qasm_str,
    CprErrorKind, VerificationMethod, VerificationOptions, VerificationStrategy,
};
use std::{env, fs};

fn main() -> anyhow::Result<()> {
    let args: Vec<_> = env::args().collect();
    anyhow::ensure!(args.len() == 4 && matches!(args[1].as_str(), "off" | "on"));
    let (left, n) = parse_qasm_str(&fs::read_to_string(&args[2])?)
        .map_err(|err| anyhow::anyhow!("{err}"))?;
    let (right, m) = parse_qasm_str(&fs::read_to_string(&args[3])?)
        .map_err(|err| anyhow::anyhow!("{err}"))?;
    anyhow::ensure!(n == m && n > 0);
    let options = VerificationOptions {
        method: VerificationMethod::Hybrid,
        strategy: VerificationStrategy::Difference,
        tool_name: "gpmc".into(),
        timeout_secs: 27,
        rr_tolerance: 0.0,
        phase_tolerance: 1e-8,
        wmc_phase_tolerance: 1e-8,
        approximate_distance_tolerance: Some(1e-8),
        gpmc_precision_digits: 90,
    };
    let result = if args[1] == "on" {
        check_equivalence_cpr_experimental(n, &left, &right, &options)
    } else {
        check_equivalence_with_options(n, &left, &right, &options)
    };
    match result {
        Ok(r) => println!(
            "CPR_E2E {} {:?} {} pathsum_s={} dimacs_s={:?} solver_s={:?}",
            args[1], r.status, r.solver_invoked, r.pathsum_time, r.to_dimacs_time, r.tool_time
        ),
        Err(e) if e.downcast_ref::<CprErrorKind>() == Some(&CprErrorKind::BuildDeadline) => {
            println!("CPR_E2E {} BuildDeadline false", args[1]);
        }
        Err(e) => return Err(e),
    }
    Ok(())
}
