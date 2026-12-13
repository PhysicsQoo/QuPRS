use rawmocs::{research_solve_prejoin_once, research_solve_prejoin_components, Precision};
#[test]
fn keeps_joint_sat_and_complex_weight() {
    // (x1 OR x2) and (x3 iff x4), plus unconstrained x5.
    // x3 is supported by a uniquely extending helper x4. x5 contributes
    // (2+i) + (3-i)=5, not 2. x1 OR x2 contributes 3; x3 weights sum 1-i.
    let raw="p cnf 5 3\nc t wmc\nc p weight 3 0 -1 0\nc p weight -3 1 0 0\nc p weight 5 2 1 0\nc p weight -5 3 -1 0\n1 2 0\n-3 4 0\n3 -4 0\n";
    let a=research_solve_prejoin_once(raw,Precision::Digits30,6000,None).unwrap();
    let b=research_solve_prejoin_components(raw,Precision::Digits30,6000,None).unwrap();
    assert!(a.sat && b.sat);
    assert_eq!((&a.real,&a.imag),(&b.real,&b.imag));
    assert_eq!(b.real.parse::<f64>().unwrap(),15.0);
    for (sat, clauses) in [(true,"1 2 0\n"),(false,"0\n")] {
        let raw=format!("p cnf 3 1\nc t wmc\nc p weight 3 1 0 0\nc p weight -3 -1 0 0\n{clauses}");
        let a=research_solve_prejoin_components(&raw,Precision::Digits30,6000,None).unwrap();
        assert_eq!(a.sat,sat);
        assert_eq!(a.real.parse::<f64>().unwrap(),0.0);
    }
}
