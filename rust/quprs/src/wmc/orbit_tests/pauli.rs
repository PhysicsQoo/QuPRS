use super::{
    gf2::{bit, pack, Bits},
    Forms,
};
use std::collections::VecDeque;

#[derive(Debug, Clone, Copy, Default, Eq, PartialEq)]
pub struct Plan {
    /// Pivot wires set to zero at the trace boundary.
    pub pins: Bits,
    /// Apply H on these wires at both ends of the miter.
    pub hadamards: Bits,
}

#[derive(Default)]
struct Span(Vec<(Bits, Bits)>);

impl Span {
    fn reduce(&self, mut v: Bits) -> (Bits, Bits) {
        let mut labels = 0;
        for &(p, mask) in &self.0 {
            if v & bit(p.trailing_zeros() as usize) != 0 {
                v ^= p;
                labels ^= mask;
            }
        }
        (v, labels)
    }
    fn insert(&mut self, value: Bits, wire: usize) -> bool {
        let (v, labels) = self.reduce(value);
        if v == 0 {
            return false;
        }
        self.0.push((v, labels ^ bit(wire)));
        true
    }
}

/// Maximum independent set with at most one form per wire. An independent
/// choice using x+z can always replace it by x or z outside the span of
/// all other choices. These two options suffice and use at most one H.
pub fn select(forms: &Forms, local: bool) -> Plan {
    let n = forms.x.len();
    let columns: Vec<_> = forms
        .x
        .iter()
        .copied()
        .chain(forms.z.iter().copied())
        .collect();
    let mut span = Span::default();
    let mut chosen = vec![None; n];
    for j in 0..n {
        if span.insert(columns[j], j) {
            chosen[j] = Some(j);
        }
    }
    while local && span.0.len() < n {
        // Sources can be inserted in the linear matroid. A selected wire
        // must first release its column, enabling every dependent alternative
        // whose unique expansion uses the released column.
        let mut queue = VecDeque::new();
        let mut prev = vec![None; 2 * n];
        let mut dep = vec![0; 2 * n];
        for (i, &col) in columns.iter().enumerate() {
            if chosen[i % n] == Some(i) {
                continue;
            }
            let (rest, labels) = span.reduce(col);
            if rest != 0 {
                prev[i] = Some(i);
                queue.push_back(i);
            } else {
                dep[i] = labels;
            }
        }
        let mut end = None;
        while let Some(i) = queue.pop_front() {
            if chosen[i % n].is_none() {
                end = Some(i);
                break;
            }
            for j in 0..2 * n {
                if prev[j].is_none() && dep[j] & bit(i % n) != 0 {
                    prev[j] = Some(i);
                    queue.push_back(j);
                }
            }
        }
        let Some(mut i) = end else { break };
        loop {
            chosen[i % n] = Some(i);
            let p = prev[i].unwrap();
            if i == p {
                break;
            }
            i = p;
        }
        span.0.clear();
        for &c in chosen.iter().flatten() {
            assert!(span.insert(columns[c], c % n));
        }
    }
    Plan {
        pins: pack(chosen.iter().map(Option::is_some)),
        hadamards: pack(chosen.iter().map(|c| c.is_some_and(|i| i >= n))),
    }
}
