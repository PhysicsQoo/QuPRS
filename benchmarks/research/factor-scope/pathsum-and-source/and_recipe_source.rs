use rawmocs::{research_solve_prejoin_and_recipes as direct,research_solve_prejoin_xor_and_ordered as both,Precision};
#[test]
fn recipe_uses_same_pivot_and_fallback() {
    let w=[(3,"1.2345678901234567890123456789","-0.9999999999999999999999999999"),(-3,"2","0")];
    for pins in [(1,2),(-1,2),(1,-2),(-1,-2)] {
        let (a,b)=pins;
        for forced in [false,true] {
            let mut dense=vec![vec![-3,a],vec![-3,b],vec![3,-a,-b]];
            let mut compact=vec![vec![],vec![],vec![]];
            if forced {for cs in [&mut dense,&mut compact]{cs.extend([vec![1],vec![2],vec![1],vec![2]]);}}
            let old=both(3,dense,w,Precision::Digits30,6000,None).unwrap();
            let new=direct(3,compact,&[(0,[3,a,b])],w,Precision::Digits30,6000,None).unwrap();
            assert_eq!(old.sat,new.sat);
            assert_eq!(old.real_mpfr().binary(),new.real_mpfr().binary());
            assert_eq!(old.imag_mpfr().binary(),new.imag_mpfr().binary());
            assert_eq!(old.diagnostics.research_and_sites,new.diagnostics.research_and_sites);
            assert_eq!(new.diagnostics.research_inline_and_clauses,Some(3));
            assert_eq!(old.diagnostics.research_xor_fallback_tables,new.diagnostics.research_xor_fallback_tables);
        }
    }
}
#[test]
fn malformed_metadata_fails_closed() {
    let rejected=|c,rec:&[(usize,[i32;3])]|{
        assert!(direct(3,c,rec,[(3,"2","0")],Precision::Digits30,6000,None).is_err());
    };
    rejected(vec![vec![];3],&[(1,[3,1,2])]);
    rejected(vec![vec![];3],&[(0,[3,1,1])]);
    rejected(vec![vec![];3],&[(0,[3,1,4])]);
    rejected(vec![vec![];4],&[(0,[3,1,2]),(1,[3,1,2])]);
    rejected(vec![vec![1],vec![],vec![]],&[(0,[3,1,2])]);
}
