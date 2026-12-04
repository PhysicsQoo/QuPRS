use quprs::{check_equivalence_cpr_experimental, check_equivalence_with_options,
    qasm::parse_qasm_str, EquivalenceStatus, VerificationOptions};
use std::{env, fs};
fn main() -> anyhow::Result<()> {
    let a: Vec<_> = env::args().collect();
    anyhow::ensure!(a.len() == 5 && matches!(a[1].as_str(), "off" | "on")
        && matches!(a[2].as_str(), "gpmc" | "rawmocs"));
    let read = |p: &str| -> anyhow::Result<_> {
        parse_qasm_str(&fs::read_to_string(p)?).map_err(|e| anyhow::anyhow!("{e}"))
    };
    let (left,n) = read(&a[3])?;
    let (right,m) = read(&a[4])?;
    anyhow::ensure!(n == m && n > 0);
    let opts = VerificationOptions { tool_name:a[2].clone(), rr_tolerance:0.0,
        timeout_secs:8, gpmc_precision_digits:30, ..VerificationOptions::default() };
    let r = if a[1]=="on" { check_equivalence_cpr_experimental(n,&left,&right,&opts)? }
            else { check_equivalence_with_options(n,&left,&right,&opts)? };
    println!("CPR_JOINT {} {} {:?} {}", a[1], a[2], r.status, r.solver_invoked);
    anyhow::ensure!(matches!(r.status, EquivalenceStatus::Equivalent | EquivalenceStatus::EquivalentUpToGlobalPhase));
    Ok(())
}
