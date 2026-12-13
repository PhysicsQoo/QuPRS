use rawmocs::{research_solve_prejoin_symbolic as base,research_solve_prejoin_xor_ordered as ordered,Precision};
#[test]
fn order_preserving_path_and_dense_fallback() {
 let clauses=vec![vec![-1,2,3],vec![1,-2,3],vec![1,2,-3],vec![-1,-2,-3]];
 let p=Precision::Digits30;
 for expected in [1,0] {
  let mut clauses=clauses.clone();
  if expected==1 {clauses.extend([vec![1],vec![2]]);}
  let lit=3;
  let w=[(lit,"3","-2"),(-lit,"2","1")];
  let a=base(3,clauses.clone(),w,p,6000,None).unwrap();
  let b=ordered(3,clauses.clone(),w,p,6000,None).unwrap();
  assert_eq!(a.sat,b.sat);
  assert_eq!(a.real_mpfr().binary(),b.real_mpfr().binary());
  assert_eq!(a.imag_mpfr().binary(),b.imag_mpfr().binary());
  assert_eq!(b.diagnostics.research_xor_sites,Some(expected));
  assert_eq!(b.diagnostics.research_xor_fallback_tables,Some(if expected==1 {0}else{5}));
 }
}
