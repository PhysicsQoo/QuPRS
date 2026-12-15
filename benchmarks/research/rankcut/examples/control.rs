//! Nonlinear positive control, 1 free spectator and a global -i.
//! Verify count by enumerating original variables only, independently of the lowering.
use rankcut::*;
use std::path::PathBuf;
fn main() {
    let out = PathBuf::from(std::env::args_os().nth(1).unwrap());
    std::fs::create_dir_all(&out).unwrap();
    let left = [1, 2, 4, 8, 16, 3, 6, 12, 24]; // F
    let right = [32, 64, 128, 256, 512, 96, 192, 384, 768]; // G
    let test = |x: Mask, m: Mask| x & m == m;
    let parity = |x: Mask, m: &[Mask]| m.iter().fold(false, |p, &a| p ^ test(x, a));
    let mut spec = Spec {
        n: 12,
        ..Spec::default()
    };
    for &a in &left {
        for &b in &right {
            spec.soft.push((Poly::from([a | b]), sign()))
        }
    }
    // Hard equation F*y0 xor y5=0. Phase i^(F*y1 xor y2).
    let mut eq = Poly::from([1024]);
    let mut theta = Poly::from([128]);
    for &a in &left {
        eq.insert(a | 32);
        theta.insert(a | 64);
    }
    spec.hard.push(eq);
    spec.soft.push((theta, ("0.0".into(), "1.0".into())));
    spec.soft
        .push((Poly::from([0]), ("0.0".into(), "-1.0".into())));
    let (mut z, mut k) = ((0i64, 0i64), 0);
    for x in 0..(1 << spec.n) {
        let (f, g) = (parity(x, &left), parity(x, &right));
        if (f && test(x, 32)) != test(x, 1024) {
            continue;
        }
        let a = (3 + 2 * (f && g) as usize + ((f && test(x, 64)) ^ test(x, 128)) as usize) % 4;
        let (re, im) = [(1, 0), (0, 1), (-1, 0), (0, -1)][a];
        z.0 += re;
        z.1 += im;
        k += 1;
    }
    println!("oracle {} {} models={k}", z.0, z.1);
    for (arm, cut) in [("direct", 0), ("rank", 31)] {
        let (net, stats) = spec.lower(cut).unwrap();
        if cut != 0 {
            assert_eq!(
                (
                    stats.rows,
                    stats.rank,
                    stats.signs_in,
                    stats.signs_out,
                    stats.shared
                ),
                (9, 1, 81, 1, 1)
            );
        }
        println!("{arm} {} {} {stats:?}", net.size(), net.clauses().len());
        std::fs::write(out.join(format!("control-{arm}.cnf")), net.dimacs()).unwrap();
    }
}
