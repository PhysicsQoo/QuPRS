use rawmocs::{research_solve_prejoin_once, solve_text, Precision, SolveOptions, SolverMode};

fn check(input: &str) {
    let opts = SolveOptions { mode: SolverMode::Prejoin, precision: Precision::Digits30,
        timeout_ms: Some(6000), large_general: false };
    match (solve_text(input, opts), research_solve_prejoin_once(input, Precision::Digits30, 6000, None)) {
        (Ok(a), Ok(b)) => {
            assert_eq!((a.sat, a.real, a.imag), (b.sat, b.real, b.imag));
        }
        (Err(a), Err(b)) => assert_eq!(a.reason(), b.reason()),
        (a,b) => panic!("split outcome: {a:?} vs {b:?}"),
    }
}

#[test]
fn parity_with_legacy_parser_and_count() {
    for fixture in [
        "p cnf 3 3\nc t wmc\nc p weight 2 0 -0.5 0\nc p weight -2 2 1 0\n1 2 0\n-1 -2 0\n1 -1 0\n",
        "p cnf 3 0\nc t wmc\nc p weight -2 0 0 0\nc p weight 2 1 1 0\n",
        "p cnf 1 2\nc t wmc\n1 0\n-1 0\n",
        "p cnf 0 0\nc t wmc\n",
        "p cnf 1 1\nc t wmc\nc p weight -1 4e-4096 -0 0\n-1 0\n",
        "p cnf 1 0\nc t wmc\nc p weight 1 1 0 0\nc p weight 1 2 0 0\n",
        "p cnf 1 1\nc t wmc\n2 0\n",
        "p cnf 1 0\nc t wmc\nc p weight 1 NaN 0 0\n",
        "p cnf 1 1\nc t wmc\n0\n",
        "p cnf 1 1\nc t wmc\n1\n",
    ] {
        check(fixture);
    }
}

#[test]
fn limits_and_cancellation() {
    use rawmocs::CancellationToken;
    let input = "p cnf 1 0\nc t wmc\n";
    let token = CancellationToken::new();
    token.cancel();
    assert_eq!(research_solve_prejoin_once(input, Precision::Digits30, 6000, Some(&token)).unwrap_err().reason(), "solver cancelled");
    assert_eq!(research_solve_prejoin_once(input, Precision::Digits30, 0, None).unwrap_err().reason(), "solver deadline");
}
