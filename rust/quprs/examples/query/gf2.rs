//! Small affine systems over GF(2). Bit i is column i.
pub type Bits = u128;

pub fn bit(i: usize) -> Bits {
    1 << i
}

pub fn dot(x: Bits, y: Bits) -> bool {
    (x & y).count_ones() % 2 != 0
}

pub fn indices(mut x: Bits) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if x == 0 {
            return None;
        }
        let i = x.trailing_zeros() as usize;
        x &= x - 1;
        Some(i)
    })
}

pub fn combine(rows: &[Bits], choices: Bits) -> Bits {
    indices(choices).fold(0, |v, i| v ^ rows[i])
}

pub fn pack(bits: impl Iterator<Item = bool>) -> Bits {
    bits.enumerate().fold(0, |v, (i, b)| v | ((b as Bits) << i))
}

/// Return a point and a basis for all translations of the solution set.
/// Every row must fit in the supplied width. Inconsistent systems have no point.
pub fn solve(n: usize, rows: impl IntoIterator<Item = (Bits, bool)>) -> Option<(Bits, Vec<Bits>)> {
    assert!(n <= Bits::BITS as usize);
    let mut pivots = vec![(0, false); n];
    for (mut row, mut rhs) in rows {
        while row != 0 {
            let i = row.trailing_zeros() as usize;
            if pivots[i].0 == 0 {
                pivots[i] = (row, rhs);
                break;
            }
            let (p, b) = pivots[i];
            row ^= p;
            rhs ^= b;
        }
        if row == 0 && rhs {
            return None;
        }
    }
    let extend = |mut x: Bits, homogeneous: bool| {
        for (i, &(p, rhs)) in pivots.iter().enumerate().rev() {
            if p != 0 && (dot(p, x) ^ (rhs && !homogeneous)) {
                x |= bit(i);
            }
        }
        x
    };
    let free = (0..n).filter(|&i| pivots[i].0 == 0);
    Some((
        extend(0, false),
        free.map(|i| extend(bit(i), true)).collect(),
    ))
}

pub fn kernel(n: usize, rows: impl IntoIterator<Item = Bits>) -> Vec<Bits> {
    solve(n, rows.into_iter().map(|x| (x, false))).unwrap().1
}
