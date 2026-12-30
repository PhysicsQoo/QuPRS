//! Small pointwise oracle for the optional direction analyzer.
#[path = "../examples/query/directions.rs"]
mod directions;
#[path = "../examples/query/gf2.rs"]
mod gf2;
use directions::analyze;
use gf2::{bit, combine, dot, indices, Bits};
use quprs::{PathSum, PhaseCoeff, Rational};
use std::collections::BTreeMap;

fn paths(n: usize, h: usize) -> PathSum {
    let mut ps = PathSum::new(n);
    for _ in 0..h {
        ps.v.get_fresh_var();
    }
    ps
}

fn pointwise(n: usize, h: usize, table: &[(u8, u8)]) -> BTreeMap<Bits, Bits> {
    let mut result = BTreeMap::new();
    for v in (0..bit(h)).map(|x| x << n) {
        let delta = |z: Bits| {
            let (p, _) = table[z as usize];
            let (q, _) = table[(z ^ v) as usize];
            (8 + q - p) & 7
        };
        let linear = (n..n + h)
            .filter(|&i| delta(bit(i)) != delta(0))
            .map(bit)
            .sum::<Bits>();
        if (0..bit(n + h)).all(|z| {
            table[z as usize].1 == table[(z ^ v) as usize].1
                && delta(z) == (delta(z & (bit(n) - 1)) ^ (4 * u8::from(dot(z, linear))))
        }) {
            result.insert(v, linear);
        }
    }
    result
}

#[test]
fn compare_every_translation_to_function_values() {
    let mut seed = 17u64;
    let mut rnd = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        seed >> 31
    };
    let (n, h) = (2, 5);
    let mut ranks = [0usize; 6];
    for _ in 0..160 {
        let mut ps = paths(n, h);
        let mut values: Vec<_> = (0..1 << (n + h)).map(|x| (0u8, (x & 3) as u8)).collect();
        let count = rnd() % 15;
        for _ in 0..count {
            let mask = (rnd() % 127 + 1) as Bits;
            let term = indices(mask).map(|i| i as u32).collect::<Vec<_>>();
            let c = (rnd() % 7 + 1) as u8;
            let mode = rnd() % 4;
            if mode == 0 {
                let f = &mut ps.f.functions[(c & 1) as usize];
                if !f.insert(term.clone()) {
                    f.remove(&term);
                }
            } else {
                ps.p.add_term(term, PhaseCoeff::new_constant(Rational::new(c.into(), 8)));
            }
            for (i, v) in values.iter_mut().enumerate() {
                if i as Bits & mask == mask {
                    if mode == 0 {
                        v.1 ^= 1 << (c & 1);
                    } else {
                        v.0 = (v.0 + c) & 7;
                    }
                }
            }
        }
        let found = analyze(&ps, 1 << 20).unwrap();
        assert!(found.restrictions <= h && found.charged <= 1 << 20);
        assert_eq!(found.ids, (0..7).collect::<Vec<_>>());
        let shifts: Vec<_> = found.basis.iter().map(|v| v.shift).collect();
        let linear: Vec<_> = found.basis.iter().map(|v| v.linear).collect();
        ranks[shifts.len()] += 1;
        let got = (0..bit(shifts.len()))
            .map(|v| (combine(&shifts, v), combine(&linear, v)))
            .collect::<BTreeMap<_, _>>();
        assert_eq!(got.len() as Bits, bit(shifts.len()));
        assert_eq!(got, pointwise(n, h, &values));
    }
    assert!(ranks.iter().all(|&c| c != 0), "{ranks:?}");
}

#[test]
fn nonlinear_outputs_external_phases_and_resource_bounds() {
    let mut ps = paths(2, 48);
    ps.f.functions[0].insert(vec![2, 3]);
    ps.p.add_term(vec![0, 1, 4], PhaseCoeff::HALF);
    // Translating x4 changes only an external sign. Translating x5
    // would introduce an external-dependent hidden sign.
    ps.p.add_term(vec![0, 5, 6], PhaseCoeff::HALF);
    let a = analyze(&ps, 1 << 20).unwrap();
    assert_eq!(a.basis.len(), 44);
    assert!(a.basis.iter().any(|v| v.shift == bit(4)));
    assert!(analyze(&ps, 1).is_none());
    ps.p.add_term(vec![7], PhaseCoeff::new_constant(Rational::new(1, 7)));
    assert!(analyze(&ps, 1 << 20).is_none());
    assert!(analyze(&paths(1, 128), 1 << 20).is_none());
}

#[test]
fn preserve_non_coordinate_directions() {
    let mut ps = paths(1, 3);
    for i in [1, 2] {
        ps.f.functions[0].insert(vec![i, 3]);
    }
    ps.p.add_term(vec![1, 3], PhaseCoeff::HALF);
    let a = analyze(&ps, 1024).unwrap();
    assert_eq!(a.basis.len(), 1);
    assert_eq!(a.basis[0].shift, bit(1) | bit(2));
    assert_eq!(a.basis[0].linear, bit(3));
}

#[test]
fn conditional_translation_on_unreduced_gate_outputs() {
    use quprs::ir::QuantumOp::*;
    let mut ps = PathSum::new(3);
    ps.set_auto_reduce(false);
    for gate in [H(0), H(1), H(2), H(2), CCX(0, 1, 2)] {
        gate.apply(&mut ps, false);
    }
    assert!(ps.f.functions[2].iter().any(|term| term.len() == 2));
    let a = analyze(&ps, 4096).unwrap();
    assert_eq!(a.basis.len(), 1);
    assert_eq!(a.basis[0].shift, bit(5));
    assert_eq!(a.basis[0].linear, bit(6));
}
