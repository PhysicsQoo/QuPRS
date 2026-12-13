use quprs::{check_equivalence_with_options, qasm::parse_qasm_str, VerificationMethod,
    VerificationOptions, VerificationStrategy};

fn main() -> anyhow::Result<()> {
    let args: Vec<_> = std::env::args().collect();
    anyhow::ensure!(args.len() == 6 && matches!(args[1].as_str(), "gpmc" | "rawmocs"));
    let strategy = match args[2].as_str() {
        "naive" => VerificationStrategy::Naive,
        "straightforward" => VerificationStrategy::Straightforward,
        "proportional" => VerificationStrategy::Proportional,
        _ => anyhow::bail!("unexpected strategy"),
    };
    let launched = std::env::var_os("QUPRS_E2E_STAGE_TRACE").is_some().then(std::time::Instant::now);
    if launched.is_some() { eprintln!("E2E_STAGE qasm_start"); }
    let (left, n) = parse_qasm_str(&std::fs::read_to_string(&args[3])?).map_err(anyhow::Error::msg)?;
    let (right, m) = parse_qasm_str(&std::fs::read_to_string(&args[4])?).map_err(anyhow::Error::msg)?;
    anyhow::ensure!(n == m, "incompatible qubit counts");
    if let Some(t) = launched { eprintln!("E2E_STAGE qasm_end elapsed_us={}", t.elapsed().as_micros()); }
    let opt = VerificationOptions { method: VerificationMethod::Hybrid,
        strategy, tool_name: args[1].clone(), timeout_secs: args[5].parse()?,
        ..Default::default() };
    let r = match check_equivalence_with_options(n, &left, &right, &opt) {
        Err(err) if std::env::var_os("DAG_ROUTE_ONLY").is_some()
            && err.to_string() == "DAG_ROUTE_ONLY_COMPLETE" => return Ok(()),
        result => result?,
    };
    if launched.is_some() {
        eprintln!("E2E_STAGE returned pathsum={:.6} serialization={:?} solve={:?} wmc={:?} total={:.6}", r.pathsum_time, r.to_dimacs_time, r.tool_time, r.wmc_time, r.verification_time);
    }
    if let Some(ledger) = &r.stage_ledger {
        eprintln!("E2E_LEDGER overlap={} closure_s={} seconds={:?}",
                  ledger.has_stage_overlap, ledger.closure_error_seconds, ledger.seconds);
        if ledger.elim_timing_enabled || ledger.other_rule_timing_enabled {
            // These durations are nested inside Reduction. Never add them to E2E.
            let mut rows = std::collections::BTreeMap::<_, (usize, u128)>::new();
            for sample in &ledger.elim_attempt_timings {
                let row = rows.entry(("elim", sample.success)).or_default();
                row.0 += 1;
                row.1 += u128::from(sample.elapsed_ns);
            }
            for sample in &ledger.other_rule_timings {
                if !sample.within_reduction {
                    continue;
                }
                let row = rows.entry((sample.rule, sample.success)).or_default();
                row.0 += 1;
                row.1 += u128::from(sample.elapsed_ns);
            }
            for ((rule, success), (attempts, ns)) in rows {
                eprintln!("RR_RULE rule={rule} success={success} attempts={attempts} inclusive_ns={ns}");
            }
        }
    }
    println!("DAG_CHECK {} solver_invoked={}", r.status.as_str(), r.solver_invoked);
    Ok(())
}
