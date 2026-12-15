//! Weighted Boolean factors across one directed cut. No floating point.
use std::collections::{BTreeMap as Map, BTreeSet as Set};
pub type Mask = u128;
pub type Poly = Set<Mask>; // xor of products. Mask 0 denotes the empty product.
pub type Token = (String, String); // (real, imaginary) from trusted precision bridge
fn decimal(x: &str) -> bool {
    let strip = |c: char| c == '+' || c == '-';
    if x.len() > 512 {
        return false;
    }
    let mut parts = x.split(['e', 'E']);
    let m = parts.next().unwrap();
    let m = m.strip_prefix(strip).unwrap_or(m);
    if let Some(e) = parts.next() {
        if !e.parse::<i32>().is_ok_and(|e| (-4096..=4096).contains(&e)) || parts.next().is_some() {
            return false;
        }
    }
    let (x, y) = m.split_once('.').unwrap_or((m, ""));
    !(x.is_empty() && y.is_empty()) && x.bytes().chain(y.bytes()).all(|c| c.is_ascii_digit())
}
pub fn sign() -> Token {
    ("-1.0".into(), "0.0".into())
}
pub fn toggle<T: Copy + Ord>(p: &mut Set<T>, m: T) {
    if !p.insert(m) {
        p.remove(&m);
    }
}
#[derive(Default, Clone, Debug)]
pub struct Spec {
    pub n: usize,
    pub hard: Vec<Poly>,          // each polynomial must vanish
    pub soft: Vec<(Poly, Token)>, // weight if predicate=1, else one
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Gate {
    And(Vec<usize>),
    Xor(usize, usize),
}
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Net {
    pub n: usize, // original IDs 1..=n, followed by topologically numbered gate outputs
    /// Wires F_j(left). Expose to VE even if an ID is an original variable.
    pub interface: Vec<usize>,
    pub gates: Vec<Gate>,
    pub forbid: Vec<usize>,
    pub weight: Vec<(usize, Token)>,
}
impl Net {
    pub fn size(&self) -> usize {
        self.n + self.gates.len()
    }
    pub fn clauses(&self) -> Vec<Vec<i32>> {
        let mut cs = vec![];
        for (j, g) in self.gates.iter().enumerate() {
            let z = (self.n + j + 1) as i32;
            match g {
                Gate::And(xs) => {
                    let mut last = vec![z];
                    for &v in xs {
                        let a = v as i32;
                        cs.push(vec![-z, a]);
                        last.push(-a);
                    }
                    cs.push(last);
                }
                Gate::Xor(a, b) => {
                    let (a, b) = (*a as i32, *b as i32);
                    cs.extend([
                        vec![a, b, -z],
                        vec![-a, -b, -z],
                        vec![a, -b, z],
                        vec![-a, b, z],
                    ]);
                }
            }
        }
        for &z in &self.forbid {
            cs.push(vec![-(z as i32)]);
        }
        cs
    }
    pub fn dimacs(&self) -> String {
        use std::fmt::Write;
        let cs = self.clauses();
        let mut out = format!("p cnf {} {}\nc t wmc\n", self.size(), cs.len());
        for (z, (re, im)) in &self.weight {
            writeln!(out, "c p weight {z} {re} {im} 0\nc p weight -{z} 1.0 0.0 0").unwrap();
        }
        for c in cs {
            for k in c {
                write!(out, "{k} ").unwrap()
            }
            out.push_str("0\n");
        }
        out
    }
}

#[derive(Default)]
struct Builder {
    net: Net,
    and: Map<Vec<usize>, usize>,
    xor: Map<(usize, usize), usize>,
    weighted: Set<usize>,
}
impl Builder {
    fn gate(&mut self, g: Gate) -> usize {
        self.net.gates.push(g);
        self.net.size()
    }
    fn and(&mut self, mut wires: Vec<usize>) -> usize {
        wires.sort_unstable();
        wires.dedup();
        if wires.len() == 1 {
            return wires[0];
        }
        if let Some(&v) = self.and.get(&wires) {
            return v;
        }
        let z = self.gate(Gate::And(wires.clone()));
        self.and.insert(wires, z);
        z
    }
    fn mono(&mut self, mut m: Mask) -> usize {
        let mut wires = vec![];
        while m != 0 {
            wires.push(m.trailing_zeros() as usize + 1);
            m &= m - 1;
        }
        self.and(wires)
    }
    fn parity(&mut self, wires: Set<usize>) -> Option<usize> {
        wires.into_iter().reduce(|a, b| {
            let k = (a.min(b), a.max(b));
            if let Some(&v) = self.xor.get(&k) {
                return v;
            }
            let z = self.gate(Gate::Xor(k.0, k.1));
            self.xor.insert(k, z);
            z
        })
    }
    fn poly(&mut self, p: &Poly) -> Option<usize> {
        let xs = p.iter().map(|&m| self.mono(m)).collect();
        self.parity(xs)
    }
    fn attach(&mut self, mut v: usize, t: Token) {
        if !self.weighted.insert(v) {
            v = self.gate(Gate::And(vec![v]));
            self.weighted.insert(v);
        }
        self.net.weight.push((v, t));
    }
}

#[derive(Debug, PartialEq, Eq, Clone, Copy, PartialOrd, Ord)]
enum Lane {
    Sign,
    Hard(usize),
    Phase(usize),
}
#[derive(Debug, Default, PartialEq, Eq, Clone)]
pub struct Stats {
    pub cut: Mask,
    pub rows: usize,
    pub columns: usize,
    pub rank: usize,
    pub nonlinear: usize,
    pub signs_in: usize,
    pub signs_out: usize,
    pub shared: usize,
}
// F_j and G_{channel,j}, stored sparsely. The interface consists of the F_j.
#[derive(Default)]
struct Plan {
    local: Vec<(Lane, Poly)>,
    right: Map<Lane, Poly>,
    forms: Vec<Poly>,
    core: Map<(Lane, usize), Poly>,
    stats: Stats,
}
pub const WIDTH: usize = 19;
impl Spec {
    fn validate(&self) -> Result<(), &'static str> {
        if self.n > 127 {
            return Err("domain cap");
        }
        if self
            .soft
            .iter()
            .any(|(_, (a, b))| !decimal(a) || !decimal(b))
        {
            return Err("invalid weight token");
        }
        let polys = self.hard.iter().chain(self.soft.iter().map(|(p, _)| p));
        let mut count = 0;
        for p in polys {
            if p.iter().any(|&m| m >> self.n != 0) {
                return Err("unknown variable");
            }
            count += p.len();
            if count > 200_000 {
                return Err("term cap");
            }
        }
        Ok(())
    }
    fn plan(&self, cut: Mask) -> Result<Plan, &'static str> {
        if cut >> self.n != 0 {
            return Err("unknown cut bit");
        }
        let mut plan = Plan::default();
        plan.stats.cut = cut;
        let mut cols = Map::<(Lane, Mask), Poly>::new();
        let minus = sign();
        let hard = self
            .hard
            .iter()
            .enumerate()
            .map(|(i, p)| (Lane::Hard(i), p));
        let soft = self.soft.iter().enumerate().map(|(i, (p, t))| {
            (
                if t == &minus {
                    Lane::Sign
                } else {
                    Lane::Phase(i)
                },
                p,
            )
        });
        for (lane, p) in hard.chain(soft) {
            let support = p.iter().fold(0, |s, &m| s | m);
            if support & cut == 0 || support & !cut == 0 {
                plan.local.push((lane, p.clone()));
                continue;
            }
            for &m in p {
                let (a, b) = (m & cut, m & !cut);
                if lane == Lane::Sign && (a == 0 || b == 0) {
                    plan.local.push((lane, Poly::from([m])));
                } else if a == 0 {
                    toggle(plan.right.entry(lane).or_default(), b);
                } else {
                    if lane == Lane::Sign {
                        plan.stats.signs_in += 1;
                    }
                    toggle(cols.entry((lane, b)).or_default(), a);
                }
            }
        }
        let mut columns: Vec<_> = cols.into_iter().filter(|(_, p)| !p.is_empty()).collect();
        columns.sort_by(|(k, p), (l, q)| p.len().cmp(&q.len()).then_with(|| k.cmp(l)));
        plan.stats.columns = columns.len();
        plan.stats.rows = columns
            .iter()
            .flat_map(|(_, p)| p)
            .collect::<Set<_>>()
            .len();
        let mut pivots = Map::<Mask, usize>::new();
        let mut work = 0usize;
        for ((lane, b), mut column) in columns {
            // The current column plus selected basis forms equals the initial column.
            while let Some(&pivot) = column.last() {
                let (index, new) = match pivots.get(&pivot) {
                    Some(&j) => (j, false),
                    None => {
                        let j = plan.forms.len();
                        if j == WIDTH {
                            return Err("interface rank cap");
                        }
                        pivots.insert(pivot, j);
                        plan.forms.push(column.clone());
                        (j, true)
                    }
                };
                toggle(plan.core.entry((lane, index)).or_default(), b);
                if new {
                    break;
                }
                work += plan.forms[index].len();
                if work > 1_000_000 {
                    return Err("elimination work cap");
                }
                for &m in &plan.forms[index] {
                    toggle(&mut column, m);
                }
            }
        }
        plan.stats.rank = plan.forms.len();
        plan.stats.nonlinear = plan
            .forms
            .iter()
            .filter(|p| p.iter().any(|m| m.count_ones() > 1))
            .count();
        plan.stats.signs_out = plan
            .core
            .keys()
            .filter(|(lane, _)| *lane == Lane::Sign)
            .count();
        let mut uses = vec![0; plan.stats.rank];
        for &(_, j) in plan.core.keys() {
            uses[j] += 1
        }
        plan.stats.shared = uses.iter().filter(|&&n| n > 1).count();
        Ok(plan)
    }
    fn finish(&self, b: &mut Builder, lane: Lane, v: usize) {
        match lane {
            Lane::Hard(_) => b.net.forbid.push(v),
            Lane::Sign => b.attach(v, sign()),
            Lane::Phase(i) => b.attach(v, self.soft[i].1.clone()),
        }
    }
    fn emit(&self, plan: Plan) -> (Net, Stats) {
        let mut b = Builder::default();
        b.net.n = self.n;
        for (lane, p) in plan.local {
            if let Some(v) = b.poly(&p) {
                self.finish(&mut b, lane, v)
            }
        }
        let iface: Vec<_> = plan.forms.iter().map(|p| b.poly(p).unwrap()).collect();
        let mut wires = Map::<Lane, Set<usize>>::new();
        for (lane, p) in plan.right {
            if let Some(v) = b.poly(&p) {
                toggle(wires.entry(lane).or_default(), v);
            }
        }
        for ((lane, j), p) in plan.core {
            if p.is_empty() {
                continue;
            }
            let v = if p.len() == 1 && p.contains(&0) {
                iface[j]
            } else {
                let y = b.poly(&p).unwrap();
                b.and(vec![iface[j], y])
            };
            // Only the exact order-two character distributes over XOR.
            if lane == Lane::Sign {
                b.attach(v, sign());
            } else {
                toggle(wires.entry(lane).or_default(), v);
            }
        }
        for (lane, xs) in wires {
            if let Some(v) = b.parity(xs) {
                self.finish(&mut b, lane, v)
            }
        }
        b.net.interface = iface;
        (b.net, plan.stats)
    }
    /// Cut zero is the direct uncompressed control.
    pub fn lower(&self, cut: Mask) -> Result<(Net, Stats), &'static str> {
        self.validate()?;
        Ok(self.emit(self.plan(cut)?))
    }
    /// Fixed balanced prefix and suffix cuts. Source structure only.
    pub fn search(&self) -> Result<(Net, Stats), &'static str> {
        self.validate()?;
        let all = (1u128 << self.n) - 1;
        let mut best = None;
        let mut work = 0usize;
        let terms = self.hard.iter().map(|p| p.len()).sum::<usize>()
            + self.soft.iter().map(|(p, _)| p.len()).sum::<usize>();
        for i in self.n.div_ceil(3)..=2 * self.n / 3 {
            for cut in [(1u128 << i) - 1, all ^ ((1u128 << i) - 1)] {
                work += terms;
                if work > 2_000_000 {
                    return Err("cut search cap");
                }
                let plan = match self.plan(cut) {
                    Err("interface rank cap") => continue,
                    other => other?,
                };
                let s = &plan.stats;
                if s.columns == 0 {
                    continue;
                }
                let score = (
                    s.rows - s.rank,
                    s.signs_in.saturating_sub(s.signs_out),
                    s.shared,
                    WIDTH - s.rank,
                );
                if best.as_ref().is_none_or(|(old, _)| score > *old) {
                    best = Some((score, plan))
                }
            }
        }
        Ok(self.emit(best.ok_or("no admissible cut")?.1))
    }
}
