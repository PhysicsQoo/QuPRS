use quprs::{check_equivalence_cpr_experimental,check_equivalence_with_options, qasm::parse_qasm_str, VerificationOptions};
use std::{env, fs};
fn main() -> anyhow::Result<()> {
  let a:Vec<_>=env::args().collect();
  let read=|p:&str| -> anyhow::Result<_> { parse_qasm_str(&fs::read_to_string(p)?).map_err(|e| anyhow::anyhow!("{e}")) };
  let (l,n)=read(&a[3])?; let (r,m)=read(&a[4])?; assert_eq!(n,m);
  let opts=VerificationOptions{ tool_name:a[2].clone(), timeout_secs:a[5].parse()?, ..Default::default()};
  let r=if a[1]=="on" {check_equivalence_cpr_experimental(n,&l,&r,&opts)?} else {check_equivalence_with_options(n,&l,&r,&opts)?};
  println!("status={:?} solver={} rr_approx={} build={} encode={:?} solve={:?} verify={}",r.status,r.solver_invoked,r.rr_approximate,r.pathsum_time,r.to_dimacs_time,r.tool_time,r.verification_time);
  Ok(())
}
