use quprs::{check_equivalence_with_options, qasm::parse_qasm_str, EquivalenceStatus,
    VerificationMethod, VerificationOptions, VerificationStrategy};
fn main() -> anyhow::Result<()> {
    let args: Vec<_> = std::env::args().collect();
    anyhow::ensure!(args.len() == 4 && matches!(args[1].as_str(), "gpmc" | "rawmocs"));
    let (left, n) = parse_qasm_str(&std::fs::read_to_string(&args[2])?).map_err(anyhow::Error::msg)?;
    let (right, m) = parse_qasm_str(&std::fs::read_to_string(&args[3])?).map_err(anyhow::Error::msg)?;
    anyhow::ensure!(n == m);
    let opt = VerificationOptions { method: VerificationMethod::Hybrid,
        strategy: VerificationStrategy::Proportional, tool_name: args[1].clone(),
        timeout_secs: 40, ..Default::default() };
    let r = check_equivalence_with_options(n, &left, &right, &opt)?;
    let eq = std::env::var_os("DAG_KNOWN_EQ").is_some();
    if eq {
        anyhow::ensure!(matches!(r.status, EquivalenceStatus::Equivalent | EquivalenceStatus::EquivalentUpToGlobalPhase));
    } else {
        anyhow::ensure!(r.status == EquivalenceStatus::NotEquivalent && r.solver_invoked, "{:?}", r.status);
    }
    println!("DAG_CHECK {} solver_invoked={}", r.status.as_str(), r.solver_invoked);
    Ok(())
}
