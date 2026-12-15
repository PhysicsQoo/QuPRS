//! Independent exact-integer VE for small controls. No DIMACS conversion.
//! Each caller chooses the variables to sum. Unlisted wires remain live.
use rankcut::*;
use std::collections::BTreeSet;
type Z = (i64, i64);
type Cell = Option<Z>; // hard infeasible is different from feasible zero
#[derive(Debug)]
struct Factor {
    vars: Vec<usize>,
    cells: Vec<Cell>,
}
fn add(x: Cell, y: Cell) -> Cell {
    match (x, y) {
        (Some((a, b)), Some((c, d))) => Some((a + c, b + d)),
        _ => x.or(y),
    }
}
fn mul(x: Cell, y: Cell) -> Cell {
    let (a, b) = x?;
    let (c, d) = y?;
    Some((a * c - b * d, a * d + b * c))
}
const ONE: Cell = Some((1, 0));
impl Factor {
    fn new(vars: Vec<usize>, f: impl Fn(usize) -> Cell) -> Self {
        assert!(vars.len() <= WIDTH);
        let cells = (0..1 << vars.len()).map(f).collect();
        Self { vars, cells }
    }
    fn at(&self, scope: &[usize], m: usize) -> Cell {
        let mut k = 0;
        for (i, v) in self.vars.iter().enumerate() {
            k |= ((m >> scope.iter().position(|u| u == v).unwrap()) & 1) << i;
        }
        self.cells[k]
    }
}
fn factors(net: &Net) -> Vec<Factor> {
    let mut fs = vec![];
    for (i, g) in net.gates.iter().enumerate() {
        let mut vars = match g {
            Gate::And(xs) => xs.clone(),
            Gate::Xor(a, b) => vec![*a, *b],
        };
        let tag = 1 << vars.len();
        vars.push(net.n + 1 + i);
        fs.push(Factor::new(vars, |m| {
            let x = m & (tag - 1);
            let want = match g {
                Gate::And(_) => x == tag - 1,
                Gate::Xor(_, _) => x == 1 || x == 2,
            };
            if (m >= tag) == want {
                ONE
            } else {
                None
            }
        }));
    }
    for &v in &net.forbid {
        fs.push(Factor::new(vec![v], |m| if m == 0 { ONE } else { None }))
    }
    // These small controls use only exact fourth roots and unit weights.
    for (v, (a, b)) in &net.weight {
        let val = |s: &str| s.trim_end_matches(".0").parse::<i64>().unwrap();
        let z = (val(a), val(b));
        assert_eq!(z.0.abs() + z.1.abs(), 1);
        fs.push(Factor::new(
            vec![*v],
            |m| if m == 0 { ONE } else { Some(z) },
        ))
    }
    fs
}
fn eliminate(net: &Net, keep: &[usize]) -> Factor {
    assert!(net.n <= 30);
    let mut fs = factors(net);
    // Reverse wire order is convenient on this deliberately tiny control.
    for v in (1..=net.size()).rev().filter(|v| !keep.contains(v)) {
        let (bucket, rest): (Vec<_>, Vec<_>) = fs.into_iter().partition(|f| f.vars.contains(&v));
        fs = rest;
        let mut scope: Vec<_> = bucket
            .iter()
            .flat_map(|f| f.vars.iter().copied())
            .filter(|&u| u != v)
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect();
        let hi = 1 << scope.len();
        let out = scope.clone();
        scope.push(v);
        fs.push(Factor::new(out, |m| {
            let product = |x| bucket.iter().fold(ONE, |a, f| mul(a, f.at(&scope, x)));
            // An isolated variable has an empty product in BOTH branches.
            add(product(m), product(m | hi))
        }));
    }
    Factor::new(keep.to_vec(), |x| {
        fs.iter().fold(ONE, |a, f| mul(a, f.at(keep, x)))
    })
}
fn main() {
    // F=x0 xor x0*x1. G=y0 xor y0*y1. x4 is absent.
    let mut spec = Spec {
        n: 5,
        hard: vec![Poly::from([5, 7, 8])],
        ..Spec::default()
    };
    for m in [5, 7, 13, 15] {
        spec.soft.push((Poly::from([m]), sign()));
    }
    spec.soft
        .push((Poly::from([5, 7, 4]), ("0".into(), "1".into())));
    spec.soft.push((Poly::from([0]), ("0".into(), "-1".into())));
    let net = spec.lower(3).unwrap().0;
    assert_eq!(net.interface.len(), 1);
    let msg = eliminate(&net, &net.interface);
    let scalar = eliminate(&net, &[]);
    let mut reference = [None; 2];
    for m in 0..32 {
        let f = m & 1 != 0 && m & 2 == 0;
        let y = m & 4 != 0;
        let z = m & 8 != 0;
        if (f && y) != z {
            continue;
        }
        let sign = if f && (y ^ (y && z)) { -1 } else { 1 };
        let weight = if (f && y) ^ y { (sign, 0) } else { (0, -sign) };
        reference[f as usize] = add(reference[f as usize], Some(weight))
    }
    assert_eq!(msg.cells, reference);
    assert_eq!(scalar.cells, [add(reference[0], reference[1])]);
    println!("conditioned={reference:?} scalar={:?}", scalar.cells);
}
#[test]
fn exact_conditional_ve() {
    main();
}
