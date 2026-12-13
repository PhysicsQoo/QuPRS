use rawmocs::{research_solve_prejoin_and_ordered as candidate,research_solve_prejoin_symbolic as base,Precision};
#[test]
fn signed_inputs_original_pivot_and_parent_first() {
    for p in [-1,1] {
        for q in [-2,2] {
            // out=3 has the unique satisfying extension p AND q.
            let gate=vec![vec![3,-p,-q],vec![-3,p],vec![-3,q]];
            let w=[(3,"3","-2"),(-3,"2","1")];
            for fixed in [None,Some((false,false)),Some((false,true)),Some((true,false)),Some((true,true))] {
                let mut cs=gate.clone();
                if let Some((x,y))=fixed {
                    // Duplicate unit factors balance candidate arity; the unchanged
                    // tie breaker selects the greatest ID, the helper.
                    for _ in 0..2 {cs.extend([vec![if x {1} else {-1}],vec![if y {2} else {-2}]]);}
                }
                let a=base(3,cs.clone(),w,Precision::Digits30,6000,None).unwrap();
                let b=candidate(3,cs,w,Precision::Digits30,6000,None).unwrap();
                assert_eq!(a.sat,b.sat);
                assert_eq!(a.real_mpfr().binary(),b.real_mpfr().binary());
                assert_eq!(a.imag_mpfr().binary(),b.imag_mpfr().binary());
                assert_eq!(b.diagnostics.research_and_sites,Some(usize::from(fixed.is_some())));
                assert_eq!(b.diagnostics.research_xor_fallback_tables,Some(if fixed.is_some() {0}else{4}));
                if let Some((x,y))=fixed {
                    let high=(x==(p>0))&&(y==(q>0));
                    assert_eq!((b.real.parse::<f64>().unwrap(),b.imag.parse::<f64>().unwrap()),if high{(3.,-2.)}else{(2.,1.)});
                }
            }
        }
    }
}
#[test]
fn incomplete_extra_duplicate_and_other_output_orientation_stay_dense() {
    for cs in [
        vec![vec![3,-1,-2],vec![-3,1]],
        vec![vec![3,-1,-2],vec![-3,1],vec![-3,2],vec![3,4]],
        vec![vec![3,-1,-2],vec![-3,1,1],vec![-3,2]],
        vec![vec![-3,-1,-2],vec![3,1],vec![3,2]],
    ] {
        let w=[(3,"3","-2"),(-3,"2","1")];
        let a=base(4,cs.clone(),w,Precision::Digits30,6000,None).unwrap();
        let b=candidate(4,cs,w,Precision::Digits30,6000,None).unwrap();
        assert_eq!(a.real_mpfr().binary(),b.real_mpfr().binary());
        assert_eq!(a.imag_mpfr().binary(),b.imag_mpfr().binary());
        assert_eq!(b.diagnostics.research_and_sites,Some(0));
        assert_eq!(b.diagnostics.research_xor_fallback_tables,Some(0));
    }
}
