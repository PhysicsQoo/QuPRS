//! Bounded translation analysis on a native PathSum. No phase or output
//! is rewritten. A successful analysis concerns all external inputs.
use super::gf2::{bit, combine, kernel, pack, Bits};
use quprs::PathSum;
use std::collections::BTreeMap;

#[derive(Debug, PartialEq, Eq)]
pub struct Direction {
    pub shift: Bits,
    pub linear: Bits,
}

#[derive(Debug)]
pub struct Analysis {
    /// Mask bit j refers to native variable ids[j], including the inputs.
    pub ids: Vec<u32>,
    pub basis: Vec<Direction>,
    pub restrictions: usize,
    pub charged: usize,
}

struct Term {
    /// Outputs 0..n are Boolean. Channel n is the phase in eighth turns.
    channel: usize,
    mask: Bits,
    value: u8,
}

fn read(ps: &PathSum, ids: &[u32]) -> Option<Vec<Term>> {
    let n = ps.v.num_qubits;
    let mask = |m: &[u32]| {
        let mut v = 0;
        for j in m {
            v |= bit(ids.binary_search(j).ok()?);
        }
        (v.count_ones() as usize == m.len()).then_some(v)
    };
    let mut terms = vec![];
    for (channel, f) in ps.f.functions.iter().enumerate() {
        for m in f {
            terms.push(Term {
                channel,
                mask: mask(m)?,
                value: 1,
            });
        }
    }
    for (m, c) in &ps.p.terms {
        if m.is_empty() {
            continue;
        }
        let r = c.constant;
        if !c.symbols.is_empty() || c.radians.is_some() || r.denom <= 0 || 8 % r.denom != 0 {
            return None;
        }
        let value = ((r.numer.rem_euclid(8) * (8 / r.denom)) % 8) as u8;
        terms.push(Term {
            channel: n,
            mask: mask(m)?,
            value,
        });
    }
    Some(terms)
}

type Delta = BTreeMap<(usize, Bits), u8>;

/// Expand just the factors flipped by v. The accumulator is modular,
/// including signs from the product of (1-x) factors.
fn difference(terms: &[Term], n: usize, v: Bits, phase: bool, budget: &mut usize) -> Option<Delta> {
    let mut acc = Delta::new();
    for term in terms {
        *budget = budget.checked_sub(1)?;
        let i = term.channel;
        let flip = term.mask & v;
        if (i == n) != phase || flip == 0 {
            continue;
        }
        *budget = budget.checked_sub(1usize.checked_shl(flip.count_ones())?)?;
        let mut add = |m, c| {
            let a = acc.entry((i, m)).or_default();
            *a = (*a + c) & (if phase { 7 } else { 1 });
        };
        add(term.mask, 8 - term.value);
        let mut t = flip;
        loop {
            add(
                (term.mask ^ flip) | t,
                if t.count_ones() % 2 == 0 {
                    term.value
                } else {
                    8 - term.value
                },
            );
            if t == 0 {
                break;
            }
            t = (t - 1) & flip;
        }
    }
    acc.retain(|_, c| *c != 0);
    Some(acc)
}

/// Find every hidden translation preserving f whose phase difference is
/// an external function plus four times a fixed hidden linear form mod 8.
/// None means unsupported, invalid or over budget, never a rank-zero claim.
pub fn analyze(ps: &PathSum, limit: usize) -> Option<Analysis> {
    let n = ps.v.num_qubits;
    let mut ids: Vec<_> = ps.v.path_vars.iter().copied().collect();
    ids.sort_unstable();
    if ps.rr_approximate
        || ps.rr_tolerance != 0.0
        || !ps.v.continuous_vars.is_empty()
        || ids.len() > 128
        || n > ids.len()
        || ps.f.functions.len() != n
        || !(0..n).all(|i| ids[i] == i as u32)
    {
        return None;
    }
    let ext = pack((0..n).map(|_| true));
    let mut terms = read(ps, &ids)?;
    terms.retain(|t| t.mask & !ext != 0);
    let mut budget = limit;
    let mut restrictions = 0;
    let mut basis: Vec<_> = (n..ids.len()).map(bit).collect();
    for (phase, level) in [(false, 0), (true, 0), (true, 1), (true, 2)] {
        loop {
            let mut high = 0;
            let mut rows = BTreeMap::new();
            for (j, &v) in basis.iter().enumerate() {
                for ((i, m), c) in difference(&terms, n, v, phase, &mut budget)? {
                    if phase && m & !ext == 0 {
                        continue;
                    }
                    if c & ((1 << level) - 1) != 0 {
                        return None;
                    }
                    let degree = m.count_ones();
                    if (phase && level == 2 && degree == 1)
                        || c & (1 << level) == 0
                        || degree < high
                    {
                        continue;
                    }
                    // Translation leaves the highest remaining coefficient
                    // layer unchanged mod 2, so these rows act on basis bits.
                    if degree > high {
                        rows.clear();
                        high = degree;
                    }
                    *rows.entry((i, m)).or_insert(0) |= bit(j);
                }
            }
            if rows.is_empty() {
                break;
            }
            let next = kernel(basis.len(), rows.into_values());
            if next.len() >= basis.len() {
                return None;
            }
            basis = next.into_iter().map(|v| combine(&basis, v)).collect();
            restrictions += 1;
        }
    }
    let mut checked = vec![];
    for shift in basis {
        if !difference(&terms, n, shift, false, &mut budget)?.is_empty() {
            return None;
        }
        let mut linear = 0;
        for ((_, m), c) in difference(&terms, n, shift, true, &mut budget)? {
            if m & !ext == 0 {
                continue;
            }
            if c != 4 || m.count_ones() != 1 {
                return None;
            }
            linear |= m;
        }
        checked.push(Direction { shift, linear });
    }
    Some(Analysis {
        ids,
        basis: checked,
        restrictions,
        charged: limit - budget,
    })
}
