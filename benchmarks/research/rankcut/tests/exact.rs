use rankcut::*;
use std::collections::BTreeMap;

type Z = (i128, i128);
fn mul((a, b): Z, (c, d): Z) -> Z {
    (a * c - b * d, a * d + b * c)
}
fn integer(x: &str) -> i128 {
    x.trim_end_matches(".0").parse().unwrap()
}
fn value((r, i): &Token) -> Z {
    (integer(r), integer(i))
}
fn eval(p: &Poly, x: u128) -> bool {
    p.iter().fold(false, |v, &m| v ^ (x & m == m))
}
fn oracle(spec: &Spec, x: u128) -> Option<Z> {
    if spec.hard.iter().any(|p| eval(p, x)) {
        return None;
    }
    Some(
        spec.soft
            .iter()
            .filter(|(p, _)| eval(p, x))
            .fold((1, 0), |a, (_, t)| mul(a, value(t))),
    )
}
// Exhaust the serialized CNF, independently of its net or source polynomials.
fn rows(dimacs: &str, n: usize) -> Vec<(usize, Z)> {
    let mut vars = 0;
    let mut ncs = 0;
    let mut weights = BTreeMap::new();
    let mut clauses = vec![];
    for line in dimacs.lines() {
        let w = line.split_whitespace().collect::<Vec<_>>();
        match w.as_slice() {
            ["p", "cnf", v, c] => {
                vars = v.parse::<usize>().unwrap();
                ncs = c.parse::<usize>().unwrap()
            }
            ["c", "t", "wmc"] => {}
            ["c", "p", "weight", id, a, b, "0"] => {
                let id = id.parse::<i32>().unwrap();
                assert!(id != 0 && id.unsigned_abs() <= vars as u32);
                assert!(weights.insert(id, (integer(a), integer(b))).is_none());
            }
            [lits @ .., "0"] => {
                let (mut pos, mut neg) = (0usize, 0usize);
                for lit in lits {
                    let id = lit.parse::<i32>().unwrap();
                    assert!(id != 0 && id.unsigned_abs() <= vars as u32);
                    let v = 1 << (id.unsigned_abs() - 1);
                    if id > 0 {
                        pos |= v
                    } else {
                        neg |= v
                    }
                }
                clauses.push((pos, neg))
            }
            _ => panic!("{line}"),
        }
    }
    assert_eq!(ncs, clauses.len());
    assert!((n..=23).contains(&vars));
    let mut out = vec![(0, (0, 0)); 1 << n];
    for x in 0..1usize << vars {
        if clauses.iter().all(|&(p, m)| (x & p) | (!x & m) != 0) {
            let mut z = (1, 0);
            for (&id, &t) in &weights {
                if (x & (1 << (id.unsigned_abs() - 1)) != 0) == (id > 0) {
                    z = mul(z, t)
                }
            }
            let (k, (r, i)) = &mut out[x % (1 << n)];
            *k += 1;
            *r += z.0;
            *i += z.1;
        }
    }
    out
}
fn checked(s: &Spec, cut: Mask) -> (Stats, Z) {
    let (net, stats) = s.lower(cut).unwrap();
    let mut total = (0, 0);
    for (x, (k, z)) in rows(&net.dimacs(), s.n).into_iter().enumerate() {
        let v = oracle(s, x as u128);
        assert_eq!(k, usize::from(v.is_some()), "nonunique x={x} {stats:?}");
        assert_eq!(z, v.unwrap_or_default(), "weight x={x} {stats:?}");
        total.0 += z.0;
        total.1 += z.1;
    }
    (stats, total)
}
fn tok(a: i128, b: i128) -> Token {
    (a.to_string(), b.to_string())
}
#[test]
fn all_nonlinear_3_by_3_sign_matrices() {
    for code in 0..512 {
        let mut s = Spec {
            n: 4,
            ..Spec::default()
        };
        for i in 0..3 {
            for j in 0..3 {
                if code >> (3 * i + j) & 1 == 1 {
                    s.soft
                        .push((Poly::from([(i + 1) | ((j + 1) << 2)]), sign()))
                }
            }
        }
        let (stat, z) = checked(&s, 3);
        let image = (0..8)
            .map(|row| {
                (0..3).fold(0, |v, i| {
                    v ^ if row >> i & 1 == 1 {
                        (code >> (3 * i)) & 7
                    } else {
                        0
                    }
                })
            })
            .collect::<std::collections::BTreeSet<_>>();
        assert_eq!(1usize << stat.rank, image.len());
        assert_eq!(z, checked(&s, 0).1);
        assert_eq!(z, checked(&s, 12).1);
    }
}
#[test]
fn shared_non_affine_mixed_lanes() {
    // F=x0 xor x0*x1; F*y used by the sign lane, a hard equation
    // and two unrelated complex weights. Some rows are inconsistent.
    let f = Poly::from([5, 7]);
    let s = Spec {
        n: 5,
        hard: vec![Poly::from([5, 7, 8])],
        soft: vec![
            (Poly::from([5]), sign()),
            (Poly::from([7]), sign()),
            (f.clone(), tok(-2, 3)),
            (f, tok(1, -1)),
            (Poly::from([0]), tok(0, -1)),
        ],
    };
    let (st, z) = checked(&s, 3);
    assert_eq!((st.rank, st.rows, st.shared, st.nonlinear), (1, 2, 1, 1));
    assert_eq!(checked(&s, 0).1, z);
    assert_ne!(z, (0, 0));
    let mut wrong = s.clone();
    wrong.soft.pop();
    assert_ne!(checked(&wrong, 3).1, z);
    let mut wrong = s.clone();
    wrong.n -= 1;
    let (a, b) = checked(&wrong, 3).1;
    assert_eq!(z, (2 * a, 2 * b));
}
#[test]
fn offsets_constants_and_special_values() {
    for bits in 0..128 {
        let mut p = Poly::new();
        for (i, m) in [0, 1, 3, 4, 5, 6, 7].into_iter().enumerate() {
            if bits >> i & 1 == 1 {
                p.insert(m);
            }
        }
        let s = Spec {
            n: 3,
            hard: vec![Poly::from([1, 4, 0])],
            soft: vec![
                (p.clone(), tok(2, -1)),
                (p, sign()),
                (Poly::from([6]), tok(0, 0)),
            ],
        };
        assert_eq!(checked(&s, 0).1, checked(&s, 3).1);
    }
    for hard in [vec![], vec![Poly::from([0])]] {
        let s = Spec {
            n: 2,
            hard,
            soft: vec![(Poly::from([1]), sign())],
        };
        assert_eq!(checked(&s, 1).1, (0, 0)); // SAT-but-zero vs UNSAT verified row by row
    }
    let s = Spec {
        n: 0,
        hard: vec![],
        soft: vec![(Poly::from([0]), tok(0, -1))],
    };
    assert_eq!(checked(&s, 0).1, (0, -1));
}
#[test]
fn reject_bad_domains_and_rank_twenty() {
    let mut s = Spec {
        n: 40,
        ..Spec::default()
    };
    for j in 0..20 {
        s.soft
            .push((Poly::from([(1 << j) | (1 << (20 + j))]), sign()))
    }
    assert_eq!(s.lower((1 << 20) - 1).unwrap_err(), "interface rank cap");
    assert_eq!(s.lower((1 << 19) - 1).unwrap().1.rank, 19);
    assert!(s.lower(1 << 40).is_err());
    s.n = 39;
    assert!(s.lower(0).is_err());
    s.n = 128;
    assert!(s.lower(0).is_err());
}
#[test]
fn distinguish_early_projection_and_mutations() {
    let s = Spec {
        n: 3,
        hard: vec![],
        soft: vec![(Poly::from([5]), sign()), (Poly::from([6]), sign())],
    };
    let (net, stat) = s.lower(3).unwrap();
    assert_eq!(stat.rank, 1);
    let out = rows(&net.dimacs(), 3);
    assert_eq!(out[5], (1, (-1, 0)));
    let mut free = net.clone();
    free.n += 1; // test instead by declaring an extra unreferenced CNF variable
    let text = net.dimacs().replacen(
        &format!("p cnf {} ", net.size()),
        &format!("p cnf {} ", free.size()),
        1,
    );
    assert_eq!(rows(&text, 3)[5], (2, (-2, 0)));
    let mut early = net.clone();
    early.weight.clear();
    assert_ne!(rows(&early.dimacs(), 3), out);
    // Swapping an iff direction must be observable even if the total cancels.
    let mut bad = net.dimacs();
    let line = bad
        .lines()
        .find(|x| x.starts_with("1 2 -"))
        .unwrap()
        .to_owned();
    bad = bad.replace(&line, &format!("-{}", line));
    assert_ne!(rows(&bad, 3), out);
    let mut nonsign = s.clone();
    nonsign.soft[1].1 = tok(0, 1);
    assert_eq!(checked(&nonsign, 3).0.rank, 2);
    // A wrong token can hide behind exact cancellation in a scalar comparison.
    assert_eq!(checked(&nonsign, 3).1, checked(&s, 3).1);
    assert_ne!(rows(&nonsign.lower(3).unwrap().0.dimacs(), 3), out);
    // Conditioning x0=0 exposes the scalar discrepancy.
    let mut limited = s.clone();
    limited.hard.push(Poly::from([1]));
    nonsign.hard = limited.hard.clone();
    assert_ne!(checked(&nonsign, 3).1, checked(&limited, 3).1);
}
#[test]
fn no_decimal_reformat_or_approximate_sign_test() {
    let mut s = Spec {
        n: 2,
        hard: vec![],
        soft: vec![(
            Poly::from([3]),
            ("-1.000000000000000000000000000001".into(), "1e-400".into()),
        )],
    };
    let (net, stats) = s.lower(1).unwrap();
    assert_eq!(stats.signs_in, 0);
    assert_eq!(net.weight[0].1, s.soft[0].1);
    for t in ["NaN", "0\n-3 0", "1e4097", "1ee2", ".", "--1", "1.1.2"] {
        s.soft[0].1 .0 = t.into();
        assert!(s.lower(1).is_err());
    }
}
