//! Independent exact checks for the optional support example.
#[path = "../examples/query/gf2.rs"]
mod gf2;
#[path = "../examples/query/support.rs"]
mod support;

use quprs::{ir::QuantumOp::*, PathSum, PhaseCoeff, Rational};
use support::{Query, Support};

/// Coefficients in the power basis 1,z,z^2,z^3 with z^4 = -1.
fn order(mut a: [i64; 4]) -> Option<usize> {
    if a == [0; 4] {
        return None;
    }
    let mut v = 0;
    loop {
        let first = a[0] - a[1] - a[2] - a[3];
        if first % 2 != 0 {
            return Some(v);
        }
        a[0] = first / 2;
        for i in 1..4 {
            a[i] += a[i - 1];
        }
        v += 1;
    }
}

fn hidden(n: usize) -> PathSum {
    let mut ps = PathSum::new(0);
    for _ in 0..n {
        ps.v.get_fresh_var();
    }
    ps
}

#[test]
fn exhaustive_three_path_phases() {
    let mut classes = [0; 3];
    let mut gaps = [false; 2];
    for code in 0..65536u32 {
        let mut ps = hidden(3);
        let mut digits = code;
        let mut exponents = [0usize; 8];
        for monomial in 1..8u32 {
            let step = 1 << (monomial.count_ones() - 1);
            let radix = 8 / step;
            let a = (digits % radix) * step;
            digits /= radix;
            let vars = (0..3).filter(|&v| monomial >> v & 1 == 1).collect();
            ps.p.add_term(vars, PhaseCoeff::new_constant(Rational::new(a as i64, 8)));
            for (x, e) in exponents.iter_mut().enumerate() {
                if x as u32 & monomial == monomial {
                    *e += a as usize;
                }
            }
        }
        let mut sum = [0; 4];
        for e in exponents {
            sum[e % 4] += if e % 8 < 4 { 1 } else { -1 };
        }
        let expected = order(sum);
        match Query::new(&ps).unwrap().at(0, 0) {
            Support::Cancelled => {
                assert_eq!(expected, None, "code {code}");
                classes[0] += 1;
            }
            Support::Nonzero { order } => {
                assert_eq!(expected, Some(order), "code {code}");
                classes[1] += 1;
            }
            Support::Unknown => {
                gaps[usize::from(expected.is_some())] = true;
                classes[2] += 1;
            }
            Support::Unreachable => panic!("the scalar fibre always exists"),
        }
    }
    eprintln!("exact scalar checks [cancelled, nonzero, unknown] {classes:?}");
    assert!(classes.iter().all(|&n| n != 0));
    assert_eq!(gaps, [true; 2]);
}

#[test]
fn preserve_external_bits_interference_and_wire_order() {
    let mut ps = PathSum::new(2);
    ps.set_auto_reduce(false);
    for op in [H(1), CX(0, 1), H(1)] {
        op.apply(&mut ps, false);
    }
    let q = Query::new(&ps).unwrap();
    for i in 0..4 {
        for o in 0..4 {
            let expected = if i == o {
                Support::Nonzero { order: 4 }
            } else if i & 1 != o & 1 {
                Support::Unreachable
            } else {
                Support::Cancelled
            };
            assert_eq!(q.at(i, o), expected);
        }
    }
    assert_eq!(q.at(4, 0), Support::Unknown);
    ps.set_auto_reduce(true);
    ps.full_reduce();
    assert_eq!(
        Query::new(&ps).unwrap().at(0, 0),
        Support::Nonzero { order: 0 }
    );
}

#[test]
fn reject_bad_promises_even_when_a_low_order_probe_looks_good() {
    let mut ps = hidden(4);
    for (term, a) in [(vec![0], 2), (vec![1], 4), (vec![0, 2], 2), (vec![1, 3], 2)] {
        ps.p.add_term(term, PhaseCoeff::new_constant(Rational::new(a, 8)));
    }
    assert_eq!(
        Query::new(&ps).unwrap().at(0, 0),
        Support::Nonzero { order: 4 }
    );
    ps.p.add_term(vec![0, 1, 2], PhaseCoeff::QUARTER);
    assert!(Query::new(&ps).is_none());
    let mut ps = PathSum::new(3);
    CCX(0, 1, 2).apply(&mut ps, false);
    assert!(Query::new(&ps).is_none());
    for coeff in [
        PhaseCoeff::new_constant(Rational::new(1, 16)),
        PhaseCoeff::new_symbolic(0, quprs::rational::FreeRational::HALF),
    ] {
        let mut ps = hidden(1);
        ps.p.add_term(vec![0], coeff);
        assert!(Query::new(&ps).is_none());
    }
    let mut ps = hidden(1);
    ps.rr_approximate = true;
    assert!(Query::new(&ps).is_none());
}

#[test]
fn conditional_derivative_must_be_recomputed() {
    let mut ps = PathSum::new(1);
    let x = ps.v.get_fresh_var();
    let y = ps.v.get_fresh_var();
    ps.p.add_term(vec![x], PhaseCoeff::HALF);
    ps.p.add_term(vec![0, x, y], PhaseCoeff::HALF);
    let q = Query::new(&ps).unwrap();
    assert_eq!(q.at(0, 0), Support::Cancelled);
    assert_eq!(q.at(1, 1), Support::Nonzero { order: 4 });
}

#[test]
fn full_output_including_spectators_is_the_interference_key() {
    let mut ps = PathSum::new(2);
    ps.set_auto_reduce(false);
    for op in [H(0), Z(0), CX(0, 1)] {
        op.apply(&mut ps, false);
    }
    let q = Query::new(&ps).unwrap();
    assert_eq!(q.at(0, 0), Support::Nonzero { order: 0 });
    assert_eq!(q.at(0, 3), Support::Nonzero { order: 0 });
    assert_eq!(q.at(0, 2), Support::Unreachable);
}

#[test]
fn exhaustive_real_cubics_keep_relative_slice_signs() {
    let mut found = [false; 2];
    for code in 0u32..1 << 14 {
        let mut ps = hidden(4);
        let mut truth = [1i64; 16];
        for m in 1..15usize {
            if code >> (m - 1) & 1 != 0 {
                let vars = (0..4).filter(|i| m >> i & 1 != 0).collect();
                ps.p.add_term(vars, PhaseCoeff::HALF);
                for (v, s) in truth.iter_mut().enumerate() {
                    if v & m == m {
                        *s = -*s;
                    }
                }
            }
        }
        let q = Query::new(&ps).unwrap();
        let (sum, count) = q.signed(0, 0).unwrap();
        assert_eq!(sum, truth.iter().sum::<i64>(), "code {code}");
        if count > 1 && q.at(0, 0) == Support::Unknown {
            found[usize::from(sum != 0)] = true;
        }
    }
    assert_eq!(found, [true; 2]);
}

#[test]
fn signed_slices_have_strict_limits() {
    let mut ps = hidden(15);
    for i in (0..12).step_by(3) {
        ps.p.add_term(vec![i, i + 1, i + 2], PhaseCoeff::HALF);
    }
    assert_eq!(
        Query::new(&ps).unwrap().signed(0, 0),
        Some((6i64.pow(4) * 8, 16))
    );
    ps.p.add_term(vec![12, 13, 14], PhaseCoeff::HALF);
    assert_eq!(Query::new(&ps).unwrap().signed(0, 0), None);
    ps = hidden(1);
    ps.p.add_term(vec![0], PhaseCoeff::QUARTER);
    assert_eq!(Query::new(&ps).unwrap().signed(0, 0), None);
    assert_eq!(Query::new(&hidden(21)).unwrap().signed(0, 0), None);

    let mut ps = PathSum::new(1);
    ps.set_auto_reduce(false);
    for op in [H(0), Z(0), H(0)] {
        op.apply(&mut ps, false);
    }
    let q = Query::new(&ps).unwrap();
    for x in 0..2 {
        for y in 0..2 {
            assert_eq!(q.signed(x, y), Some((if x == y { 0 } else { 2 }, 1)));
        }
    }
    assert_eq!(q.signed(0, 2), None);
}
