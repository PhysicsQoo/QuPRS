//! Terminal support queries for an exact native PathSum. All external bits
//! are fixed before inspecting translations. No inferred direction is reused
//! on a different input or output.
use super::gf2::{bit, dot, kernel, pack, solve, Bits};
use quprs::PathSum;

pub fn combine(rows: &[Bits], mut choices: Bits) -> Bits {
    let mut x = 0;
    while choices != 0 {
        x ^= rows[choices.trailing_zeros() as usize];
        choices &= choices - 1;
    }
    x
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Support {
    Unreachable,
    Cancelled,
    Nonzero { order: usize },
    Unknown,
}

pub struct Query {
    n: usize,
    width: usize,
    outputs: Vec<(Bits, bool)>,
    terms: Vec<(Bits, i32)>,
}

impl Query {
    /// Compact the native variable IDs. Inputs stay external even when the
    /// native reducer has left holes in the numbering of internal variables.
    pub fn new(ps: &PathSum) -> Option<Self> {
        let n = ps.v.num_qubits;
        if ps.rr_approximate
            || ps.rr_tolerance != 0.0
            || !ps.v.continuous_vars.is_empty()
            || n > 64
            || ps.v.path_vars.len() > 128
            || ps.f.functions.len() != n
        {
            return None;
        }
        let mut ids: Vec<_> = ps.v.path_vars.iter().copied().collect();
        ids.sort_unstable();
        if !(0..n).all(|i| ids.get(i) == Some(&(i as u32))) {
            return None;
        }
        let column = |v: &u32| ids.binary_search(v).ok().map(bit);
        let mut outputs = Vec::with_capacity(n);
        for f in &ps.f.functions {
            let (mut row, mut constant) = (0, false);
            for term in f {
                match term.as_slice() {
                    [] => constant ^= true,
                    [v] => row ^= column(v)?,
                    _ => return None,
                }
            }
            outputs.push((row, constant));
        }
        let mut terms = Vec::new();
        for (mono, c) in &ps.p.terms {
            if mono.is_empty() {
                continue; // A common phase cannot change support.
            }
            let r = c.constant;
            if !c.symbols.is_empty()
                || c.radians.is_some()
                || r.denom <= 0
                || 8 % r.denom != 0
                || mono.len() > 3
            {
                return None;
            }
            // Native coefficients are in turns. Reject illegal higher-degree
            // terms before using any low-order finite differences.
            let a = (r.numer.rem_euclid(8) * (8 / r.denom) % 8) as i32;
            let mut mask = 0;
            for v in mono {
                mask |= column(v)?;
            }
            if mask.count_ones() as usize != mono.len() || a % (1 << (mono.len() - 1)) != 0 {
                return None;
            }
            terms.push((mask, a));
        }
        Some(Self {
            n,
            width: ids.len(),
            outputs,
            terms,
        })
    }

    /// All reachable complete outputs have the same fibre dimension.
    /// Reserve a conservative phase-work budget for the whole mask.
    pub fn fits(&self, count: Bits) -> bool {
        let rows = (0..self.n)
            .map(bit)
            .chain(self.outputs.iter().map(|&(x, _)| x));
        let h = kernel(self.width, rows).len() as Bits;
        let evaluations = 1 + 6 * h * h + 9 * h * h * (h + 1) / 2 + h;
        count * evaluations * (self.terms.len() as Bits + 1) <= 1 << 26
    }

    pub fn at(&self, input: Bits, output: Bits) -> Support {
        if (input | output) >= bit(self.n) {
            return Support::Unknown;
        }
        let inputs = (0..self.n).map(|i| (bit(i), input & bit(i) != 0));
        let targets = self
            .outputs
            .iter()
            .enumerate()
            .map(|(i, &(row, c))| (row, c ^ (output & bit(i) != 0)));
        let Some((point, dirs)) = solve(self.width, inputs.chain(targets)) else {
            return Support::Unreachable;
        };
        let h = dirs.len();
        if h == 0 {
            return Support::Nonzero { order: 0 };
        }
        if h > 40 {
            return Support::Unknown;
        }
        let phase = |x: Bits| {
            self.terms
                .iter()
                .filter(|(m, _)| x & m == *m)
                .fold(0, |p, (_, a)| (p + a) & 7)
        };
        let offset = phase(point);
        let f = |x: Bits| (phase(point ^ combine(&dirs, x)) - offset) & 7;
        check(h, f)
    }
}

fn check(h: usize, f: impl Fn(Bits) -> i32) -> Support {
    let polar = |x, y| (f(x ^ y) - f(x) - f(y)) & 7;
    let m: Vec<_> = (0..h)
        .map(|i| pack((0..h).map(|j| polar(bit(i), bit(j)) & 2 != 0)))
        .collect();

    // Third differences are trilinear mod 8 under the checked divisibility
    // promise. Include repeated indices to enforce the linear coefficients.
    let mut constraints = Vec::new();
    for i in 0..h {
        for j in i..h {
            let (x, y) = (bit(i), bit(j));
            let row = pack((0..h).map(|k| {
                let z = bit(k);
                (polar(x ^ y, z) - polar(x, z) - polar(y, z)) & 4 != 0
            }));
            if row != 0 {
                constraints.push(row);
            }
        }
    }
    let b = kernel(h, constraints);
    let l: Vec<_> = b
        .iter()
        .map(|&v| pack((0..h).map(|i| polar(v, bit(i)) & 4 != 0)))
        .collect();
    let g = kernel(
        b.len(),
        (0..h).map(|i| pack(l.iter().map(|&v| v & bit(i) != 0))),
    );
    for v in g {
        match f(combine(&b, v)) {
            0 => (),
            4 => return Support::Cancelled,
            _ => return Support::Unknown,
        }
    }
    let radical = kernel(
        b.len(),
        l.iter().map(|&v| pack(b.iter().map(|&w| dot(v, w)))),
    );
    let w = kernel(h, radical.iter().map(|&r| combine(&l, r)));
    // B is in the radical of M restricted to W. Test equality by
    // nullity, without choosing representatives of the quotient.
    let gram = w.iter().map(|&v| {
        let mv = combine(&m, v);
        pack(w.iter().map(|&u| dot(mv, u)))
    });
    if kernel(w.len(), gram).len() != b.len() {
        return Support::Unknown;
    }
    // (1-zeta_8)-adic order of the unnormalised residual numerator.
    Support::Nonzero {
        order: 2 * (b.len() + radical.len()) + w.len() - b.len(),
    }
}
