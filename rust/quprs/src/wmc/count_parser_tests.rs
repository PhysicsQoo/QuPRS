use super::{parse_real_count, solver_arguments, WmcManager, Complex};
use crate::pathsum::PathSum;
#[cfg(unix)]
use crate::solver_adapter::SolverAdapter;

#[test]
fn solvers_use_independent_floating_modes() {
    assert_eq!(solver_arguments("ganak").unwrap(), &["--mode=6"]);
    assert_eq!(solver_arguments("gpmc").unwrap(), &["-mode=1"]);
    assert!(solver_arguments("unsupported").is_err());
}

#[test]
fn mode6_complex_scientific_output() {
    use super::*;
    for (value, expected) in [
        ("9.28154511e-01 + 2.42960040e+10i", Complex::new(0.928154511, 2.42960040e10)),
        ("-1.25E+03 - 2.5E-11i", Complex::new(-1250.0, -2.5e-11)),
        ("1e-12 + -2e+03i", Complex::new(1e-12, -2000.0)),
        ("+i", Complex::new(0.0, 1.0)),
        ("-i", Complex::new(0.0, -1.0)),
        ("1\t+\t2i", Complex::new(1.0, 2.0)),
    ] {
        assert_eq!(parse_count_line(&format!("c s exact quadruple float {value}")).unwrap(), Some(expected));
    }
    // Ganak mode 6 prefixes depend on MPFR bits; this only fixes the
    // transport grammar. The value is still converted to f64.
    for label in ["half", "single", "double", "quadruple", "octuple"] {
        let line = format!("c s exact {label} float 1.00000000e+00 - 2.50000000e-21i");
        assert_eq!(parse_count_line(&line).unwrap(), Some(Complex::new(1.0, -2.5e-21)));
    }
    assert!(parse_count_line("c s exact quadruple floating 1").unwrap().is_none());
    assert!(parse_count_line("c s exact octuple floating 1").unwrap().is_none());
    for value in ["nan", "inf", "1e999", "1 + infi", "1e-2-3e+i"] {
        assert!(parse_count_line(&format!("c s exact quadruple float {value}")).is_err());
    }
}


#[test]
fn parses_exact_fraction_and_scientific_notation() {
    assert_eq!(parse_real_count("-3/2").unwrap(), -1.5);
    assert_eq!(parse_real_count("1.25e-10").unwrap(), 1.25e-10);
}

#[test]
fn parses_fraction_with_components_larger_than_f64() {
    let value = format!("1{}", "0".repeat(5000));
    assert_eq!(parse_real_count(&format!("{}/{}", value, value)).unwrap(), 1.0);
}

#[test]
fn rejects_invalid_counts_instead_of_returning_zero() {
    assert!(parse_real_count("malformed").is_err());
    assert!(parse_real_count("1/0").is_err());
    assert!(parse_real_count("inf").is_err());
}
#[test]
fn ganak_exact_complex_counts_match_hand_computed_models() {
    use super::*;
    for (re, im) in [(1.5, 0.25), (-1.5, -0.25), (0.0, 1.0), (0.0, 0.0), (1e-5, -2.5e-6)] {
        let mut manager = WmcManager::new(&PathSum::new(0));
        manager.next_var_id = 2;
        manager.clauses.push(vec![1]);
        manager.weights.insert(1, Complex::new(re, im));
        assert_eq!(manager.solve("ganak").unwrap(), Complex::new(re, im));
    }
    let mut manager = WmcManager::new(&PathSum::new(0));
    manager.next_var_id = 2;
    manager.weights.insert(1, Complex::new(-1.0, 0.0));
    assert_eq!(manager.solve("ganak").unwrap(), Complex::new(0.0, 0.0));
}

#[test]
fn concurrent_ganak_fixtures_keep_their_own_weights() {
    use super::*;
    use std::sync::{Arc, Barrier};

    // Reproduce the parallel cargo-test pattern that can otherwise
    // attribute the answer for a different CNF to this fixture. Include
    // both forced and free variables, which have different exact counts.
    let fixtures = [
        (Complex::new(1.5, 0.25), true),
        (Complex::new(-1.5, -0.25), true),
        (Complex::new(0.0, 1.0), true),
        (Complex::new(0.5, -0.125), true),
        (Complex::new(0.25, 0.75), false),
        (Complex::new(-0.5, 0.5), false),
        (Complex::new(0.0, -1.0), false),
        (Complex::new(1.25, -0.25), false),
    ];
    let barrier = Arc::new(Barrier::new(fixtures.len()));
    std::thread::scope(|scope| {
        let handles: Vec<_> = fixtures.into_iter().map(|(weight, forced)| {
            let barrier = barrier.clone();
            scope.spawn(move || {
                let mut manager = WmcManager::new(&PathSum::new(0));
                manager.next_var_id = 2;
                if forced {
                    manager.clauses.push(vec![1]);
                }
                manager.weights.insert(1, weight);
                barrier.wait();
                let actual = manager.solve("ganak").unwrap();
                let expected = if forced { weight } else { weight + Complex::new(1.0, 0.0) };
                let error = (actual - expected).norm();
                assert!(
                    error <= 1e-8 * expected.norm() + 1e-10,
                    "Cross-fixture solver result: forced={forced}, weight={weight:?}, expected={expected:?}, actual={actual:?}, error={error:e}"
                );
            })
        }).collect();
        for handle in handles {
            handle.join().unwrap();
        }
    });
}

#[test]
fn solver_inputs_preserve_f64_roundtrip_precision() {
    use super::*;
    let re = -1.0 + 1e-12;
    let im = -2.5e-11;
    let mut manager = WmcManager::new(&PathSum::new(0));
    manager.next_var_id = 2;
    manager.weights.insert(1, Complex::new(re, im));
    for solver in ["ganak", "gpmc"] {
        let text = manager.to_dimacs_string(solver);
        let line = text.lines().find(|l| l.starts_with("c p weight 1 ")).unwrap();
        let fields: Vec<_> = line.split_whitespace().collect();
        assert_eq!(fields[4].parse::<f64>().unwrap().to_bits(), re.to_bits(), "{solver}: {line}");
        if solver == "gpmc" {
            assert_eq!(fields[5].parse::<f64>().unwrap().to_bits(), im.to_bits(), "{line}");
        } else {
            assert_eq!(fields[6].trim_end_matches('i').parse::<f64>().unwrap().to_bits(), im.abs().to_bits(), "{line}");
            assert_eq!(fields[5], "-");
        }
    }
}

#[test]
fn floating_solvers_match_complex_and_cancellation_fixtures() {
    use super::*;
    for positive in [
        Complex::new(1.23456789123, -2.34567891234),
        Complex::new(1e-12, -2.5e-11),
        Complex::new(-1.0, 0.0),
        Complex::new(-1.0 + 1e-8, 0.0),
    ] {
        let expected = positive + Complex::new(1.0, 0.0);
        let mut manager = WmcManager::new(&PathSum::new(0));
        manager.next_var_id = 2;
        manager.weights.insert(1, positive);
        let ganak = manager.solve("ganak").unwrap();
        let gpmc = manager.solve("gpmc").unwrap();
        // Keep solver-specific diagnostics: a failing numerical fixture
        // must identify which executable/weight/count breached the budget.
        let tolerance = 1e-8 * expected.norm() + 2e-9;
        for (solver, value) in [("ganak", ganak), ("gpmc", gpmc)] {
            let error = (value - expected).norm();
            assert!(
                error <= tolerance,
                "solver={solver}, input={positive:?}, expected={expected:?}, actual={value:?}, error={error:e}, tolerance={tolerance:e}, cnf={} ",
                manager.to_dimacs_string(solver),
            );
        }
        let cross_error = (ganak - gpmc).norm();
        assert!(
            cross_error <= tolerance,
            "ganak={ganak:?}, gpmc={gpmc:?}, input={positive:?}, cross_error={cross_error:e}, tolerance={tolerance:e}",
        );
    }
}

// Use an immutable system executable and per-call adapter. Writing a
// temporary executable can race with fork/exec in another test thread
// (ETXTBSY); changing the process environment can affect unrelated tests.
#[cfg(unix)]
struct FaultGpmc(&'static [&'static str]);

#[cfg(unix)]
impl crate::solver_adapter::SolverAdapter for FaultGpmc {
    fn id(&self) -> &'static str { "gpmc" }
    fn arguments(&self) -> &'static [&'static str] { self.0 }
    fn executable_path(&self) -> String { "/bin/sh".into() }
    fn capabilities(&self) -> crate::solver_adapter::SolverCapabilities {
        crate::solver_adapter::GpmcAdapter.capabilities()
    }
    fn weight_lines(&self, var: i32, weight: Complex<f64>) -> (String, String) {
        crate::solver_adapter::GpmcAdapter.weight_lines(var, weight)
    }
}

#[test]
#[cfg(unix)]
fn timed_out_gpmc_solver_is_not_a_weighted_count() {
    use crate::clock::{Duration, Instant};
    let started = Instant::now();
    let result = WmcManager::new(&PathSum::new(0)).solve_with_adapter(
        &FaultGpmc(&["-c", "exec sleep 30"]),
        Some(started + Duration::from_millis(250)),
    );
    let error = result.expect_err("hanging solver must not yield a count");
    assert!(error.downcast_ref::<crate::solver_process::SolverTimeout>().is_some(),
        "{error:#}");
    assert!(started.elapsed() < Duration::from_secs(4));
}

#[test]
#[cfg(unix)]
fn nonzero_solver_exit_cannot_become_a_weighted_count() {
    use crate::solver_result::{SolverFailure, SolverFailureKind};
    use SolverFailureKind::{NonzeroExit, MissingCount, MalformedCount};
    let scenarios: [(&'static [&'static str], SolverFailureKind, &str); 5] = [
        (&["-c", "echo 'c s exact quadruple float 999'; exit 7"], NonzeroExit, "status="),
        (&["-c", "echo 'c s exact quadruple float 999'; kill -TERM $$"], NonzeroExit, "status="),
        (&["-c", "echo 'no count'"], MissingCount, "Error!"),
        (&["-c", "echo 'c s exact quadruple float nan'"], MalformedCount, "Non-finite"),
        (&["-c", "echo 'c s exact quadruple float malformed'"], MalformedCount, "Invalid decimal"),
    ];
    for (args, kind, message) in scenarios {
        let result = WmcManager::new(&PathSum::new(0)).solve_with_adapter(
            &FaultGpmc(args), None,
        );
        let error = result.expect_err("failed solver must not yield a count");
        let typed = error.downcast_ref::<SolverFailure>().expect("typed solver failure");
        assert_eq!(typed.kind, kind, "{error:#}");
        assert_eq!(typed.solver_id, "gpmc");
        assert!(error.to_string().contains(message), "{error:#}");
    }
}

#[test]
fn typed_invalid_solver_does_not_dispatch() {
    use crate::solver_result::{SolverFailure, SolverFailureKind};
    let manager = WmcManager::new(&PathSum::new(0));
    let err=manager.observe_with_deadline("missing_solver", None).unwrap_err();
    let typed=err.downcast_ref::<SolverFailure>().unwrap();
    assert_eq!(typed.kind, SolverFailureKind::Unsupported);
    assert_eq!(typed.solver_id, "missing_solver");
}

#[test]
#[cfg(unix)]
fn typed_numeric_observation_and_negative_failures() {
    use crate::solver_adapter::{SolverAdapter, SolverCapabilities, WeightGrammar};
    use crate::solver_result::{SolverFailure, SolverFailureKind};
    struct Mock(&'static str);
    impl SolverAdapter for Mock {
        fn id(&self) -> &'static str { "mock" }
        fn arguments(&self) -> &'static [&'static str] {
            match self.0 {
                "ok" => &["-c", "printf 'c s exact quadruple float 1.5 - 0.25i\\n'"],
                "nonzero" => &["-c", "echo 'c s exact quadruple float 9'; exit 7"],
                "missing" => &["-c", "echo 'no weighted count'"],
                "conflict" => &["-c", "printf 'c s exact quadruple float 1.5 - 0.25i\\nc s exact quadruple float 7.5 - 0.25i\\n'"],
                _ => &["-c", "echo 'c s exact quadruple float nan'"],
            }
        }
        fn capabilities(&self) -> SolverCapabilities {
            SolverCapabilities { complex_weights:true,exact_count_certificate:false,grammar:WeightGrammar::Pair }
        }
        fn executable_path(&self) -> String { "sh".into() }
        fn weight_lines(&self, var:i32, weight:Complex<f64>)->(String,String) {
            crate::solver_adapter::GpmcAdapter.weight_lines(var,weight)
        }
    }
    let manager=WmcManager::new(&PathSum::new(0));
    let deadline=|| Some(crate::clock::Instant::now()+crate::clock::Duration::from_secs(10));
    let selected=Mock("ok");
    let result=manager.solve_with_adapter(&selected,deadline()).unwrap();
    assert_eq!(result,Complex::new(1.5,-0.25));
    for (case,kind) in [
        ("nonzero",SolverFailureKind::NonzeroExit),
        ("missing",SolverFailureKind::MissingCount),
        ("malformed",SolverFailureKind::MalformedCount),
        ("conflict",SolverFailureKind::MalformedCount)
    ] {
        let err=manager.solve_with_adapter(&Mock(case),deadline()).unwrap_err();
        let typed=err.downcast_ref::<SolverFailure>().expect("category must be typed");
        assert_eq!(typed.kind,kind,"case={case}");
        assert_eq!(typed.solver_id,"mock");
    }
}

