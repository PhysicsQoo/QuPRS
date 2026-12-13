use rawmocs::{research_solve_prejoin_once as text, research_solve_prejoin_structured as direct, CancellationToken, Precision};
#[test]
fn agrees_on_precise_signed_exponents_and_free_weights() {
    let re = "-0.130578945943996182418839314054";
    let im = "-7.000000000000000000000000000001e-30";
    let rows = [(1,re,im),(-2,"-0.0","2e+0"),(3,"2.5","-1.25")];
    let cnf=format!("p cnf 4 2\nc t wmc\nc p weight 1 {re} {im} 0\nc p weight -2 -0.0 2e+0 0\nc p weight 3 2.5 -1.25 0\n1 -2 0\n2 -3 0\n");
    for p in [Precision::Digits30, Precision::Digits60] {
        let a=text(&cnf,p,6000,None).unwrap();
        let b=direct(4,vec![vec![1,-2],vec![2,-3]],rows,p,6000,None).unwrap();
        assert_eq!((a.sat,&a.real,&a.imag),(b.sat,&b.real,&b.imag));
        assert_eq!(a.real_mpfr().binary(),b.real_mpfr().binary());
        assert_eq!(a.imag_mpfr().binary(),b.imag_mpfr().binary());
    }
}
#[test]
fn rejects_out_of_range_duplicate_nonfinite_and_cancelled() {
    let p=Precision::Digits30;
    assert!(direct(1,vec![vec![i32::MIN]],[],p,6000,None).is_err());
    assert!(direct(1,vec![],[(1,"1","0"),(1,"1","0")],p,6000,None).is_err());
    assert!(direct(1,vec![],[(1,"NaN","0")],p,6000,None).is_err());
    assert!(direct(4097,vec![],[],p,6000,None).is_err());
    let c=CancellationToken::new(); c.cancel();
    assert_eq!(direct(0,vec![],[],p,6000,Some(&c)).unwrap_err().reason(),"solver cancelled");
    assert_eq!(direct(0,vec![],[],p,0,None).unwrap_err().reason(),"solver deadline");
    assert_eq!(direct(1,vec![vec![1; 1_000_001]],[],p,6000,None).unwrap_err().reason(),"source bytes cap");
    let bad=direct(0,vec![vec![]],[],p,6000,None).unwrap();
    assert!(!bad.sat);
}
