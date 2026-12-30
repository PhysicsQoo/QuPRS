//! Test-only, bounded last resort for affine fibres with real signs.
use super::super::gf2::{bit, combine, indices, Bits};
use super::Query;

/// Sum a Boolean quadratic sign over a subspace, retaining its sign.
/// Split off a hyperbolic pair, then work in its orthogonal complement.
fn quadratic(mut basis: Vec<Bits>, f: impl Fn(Bits) -> bool) -> i64 {
    let c = f(0);
    let q = |x| f(x) ^ c;
    let polar = |x, y| q(x ^ y) ^ q(x) ^ q(y);
    let mut factor = if c { -1 } else { 1 };
    while let Some(v) = basis.pop() {
        let Some(i) = basis.iter().position(|&w| polar(v, w)) else {
            if q(v) {
                return 0;
            }
            factor *= 2;
            continue;
        };
        let w = basis.swap_remove(i);
        factor *= if q(v) && q(w) { -2 } else { 2 };
        for u in &mut basis {
            let (a, b) = (polar(*u, w), polar(*u, v));
            if a {
                *u ^= v;
            }
            if b {
                *u ^= w;
            }
        }
    }
    factor
}

impl Query {
    /// Exact signed numerator excluding the common constant phase, and
    /// number of slices. No result for an empty fibre or a failed budget.
    /// The caller can distinguish an empty fibre with Query::at.
    pub fn signed(&self, input: Bits, output: Bits) -> Option<(i64, usize)> {
        let (point, dirs) = self.fibre(input, output).ok()?;
        let h = dirs.len();
        if h > 20 || self.terms.len() > 512 || self.terms.iter().any(|&(_, a)| a & 3 != 0) {
            return None;
        }
        let f = |x| self.phase(point ^ combine(&dirs, x)) != 0;
        let mut fixed = Vec::new();
        let mut chosen = 0;
        // Substitution of an affine chart into a Boolean cubic cannot
        // raise its degree. Hit every surviving triple with a fixed bit.
        for i in 0..h {
            for j in 0..i {
                for k in 0..j {
                    let m = bit(i) | bit(j) | bit(k);
                    if m & chosen != 0 {
                        continue;
                    }
                    let mut cubic = f(0);
                    let mut t = m;
                    while t != 0 {
                        cubic ^= f(t);
                        t = (t - 1) & m;
                    }
                    if cubic {
                        if fixed.len() == 4 {
                            return None;
                        }
                        chosen |= bit(k);
                        fixed.push(bit(k));
                    }
                }
            }
        }
        let free: Vec<_> = indices((bit(h) - 1) ^ chosen).map(bit).collect();
        let count = 1usize << fixed.len();
        let mut sum = 0;
        for i in 0..count {
            let x = combine(&fixed, i as Bits);
            sum += quadratic(free.clone(), |u| f(u ^ x));
        }
        Some((sum, count))
    }
}
