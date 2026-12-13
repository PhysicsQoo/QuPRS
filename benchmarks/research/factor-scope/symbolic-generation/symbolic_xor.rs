use rawmocs::{research_solve_prejoin_symbolic as old,research_solve_prejoin_xor as xor,Precision};
#[test]
fn exact_full_parity_and_nonunique_neighbor_refusal() {
    // Forbid odd parity; z uniquely equals x^y. z=0 gets 2+i, z=1 gets 3-2i.
    let group=vec![vec![-1,2,3],vec![1,-2,3],vec![1,2,-3],vec![-1,-2,-3]];
    let p=Precision::Digits30;
    let weights=[(-3,"2","1"),(3,"3","-2")];
    let a=old(3,group.clone(),weights,p,6000,None).unwrap();
    let b=xor(3,group.clone(),weights,p,6000,None).unwrap();
    assert!(a.sat && b.sat);
    assert_eq!((a.real_mpfr().binary(),a.imag_mpfr().binary()),(b.real_mpfr().binary(),b.imag_mpfr().binary()));
    assert_eq!((b.real.parse::<f64>().unwrap(),b.imag.parse::<f64>().unwrap()),(10.,-2.));
    assert_eq!(b.diagnostics.research_xor_sites,Some(1));
    for bad in [vec![vec![-1,2,3],vec![1,-2,3],vec![1,2,-3]],
        {let mut x=group; x.extend([vec![1,2],vec![2,3]]);x}]{
        let a=old(3,bad.clone(),weights,p,6000,None).unwrap();
        let b=xor(3,bad,weights,p,6000,None).unwrap();
        assert_eq!(b.diagnostics.research_xor_sites,Some(0));
        assert_eq!((a.sat,a.real,a.imag),(b.sat,b.real,b.imag));
    }
}
