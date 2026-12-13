use rawmocs::{research_solve_prejoin_structured as dense,
             research_solve_prejoin_symbolic as symbolic,Precision};

#[test]
fn no_cancelled_support_or_lost_free_multiplicity() {
    let p=Precision::Digits30;
    // x1 is constrained by x1 OR x2; x2/x3 have equal weights of 2-i/1.
    // The tautology does not constrain x4.
    for (sat,cs,weights,expected) in [
        (true,vec![vec![1,2],vec![4,-4,-1]],vec![(2,"2","-1"),(-2,"2","-1")],(24.,-12.)),
        (true,vec![vec![1,2],vec![4,-4]],vec![(3,"0","0"),(-3,"0","0")],(0.,0.)),
        (false,vec![vec![],vec![4,-4]],vec![(2,"2","-1"),(-2,"2","-1")],(0.,0.)),
        (true,vec![vec![1,2],vec![4,-4]],vec![(3,"1","0"),(-3,"-1","0")],(0.,0.)),
    ] {
        let a=dense(4,cs.clone(),weights.iter().copied(),p,6000,None).unwrap();
        let b=symbolic(4,cs,weights,p,6000,None).unwrap();
        assert_eq!(a.sat,sat);assert_eq!(a.sat,b.sat);
        assert_eq!(a.real_mpfr().binary(),b.real_mpfr().binary());
        assert_eq!(a.imag_mpfr().binary(),b.imag_mpfr().binary());
        assert_eq!((b.real.parse::<f64>().unwrap(),b.imag.parse::<f64>().unwrap()),expected);
        assert!(b.diagnostics.research_symbolic_skip.unwrap().0>0);
    }
}

#[test]
fn admission_is_not_softened_by_tautologies() {
   let mut wide:Vec<_>=(1..=10).collect();wide.push(-1);
   let a=symbolic(10,vec![wide],[],Precision::Digits30,6000,None).unwrap_err();
   assert_eq!(a.reason(),"clause width cap");
}
