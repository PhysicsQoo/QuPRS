//! Opt-in Factored encoder only, derived from the frozen DAG research router.
use super::*;
use crate::rational::PhaseCoeff;
use anyhow::ensure;
use num_bigint::BigInt;
use std::collections::BTreeMap;
fn fresh(w: &mut WmcManager) -> i32 {
    let z = w.next_var_id;
    w.next_var_id += 1;
    z
}
fn and(w: &mut WmcManager, ops: &[i32]) -> i32 {
    let z = fresh(w);
    for &x in ops {
        w.clauses.push(vec![-z, x]);
    }
    let mut last = vec![z];
    last.extend(ops.iter().map(|x| -*x));
    w.clauses.push(last);
    z
}
fn xor(w: &mut WmcManager, a: i32, b: i32, cache: &mut BTreeMap<(i32, i32), i32>) -> i32 {
    let (a, b) = (a.min(b), a.max(b));
    if let Some(&z) = cache.get(&(a, b)) {
        return z;
    }
    let z = fresh(w);
    w.clauses.extend([
        vec![-a, -b, -z],
        vec![a, b, -z],
        vec![a, -b, z],
        vec![-a, b, z],
    ]);
    cache.insert((a, b), z);
    z
}
fn weighted(w: &mut WmcManager, ops: &[i32], c: &PhaseCoeff, bits: usize) -> Result<()> {
    let z = and(w, ops);
    let weight = crate::precise_weight::from_phase(c, bits)?;
    w.precise_weights
        .as_mut()
        .expect("research precise mode")
        .insert(z, weight);
    w.weights.insert(z, Complex::new(1.0, 0.0));
    Ok(())
}
#[derive(Debug)]
enum Block {
    Complement(Monomial, u32),
    Xor(Monomial, u32, u32),
}

// Compare exact modulo-turn arithmetic WITHOUT the legacy Rational operators,
// which may approximate a large intermediate denominator. The i128 products
// fit because normalized source components have positive i64 denominators.
fn scaled_eq(target: &PhaseCoeff, source: &PhaseCoeff, k: i64) -> bool {
    let d = source.constant.denom as i128;
    let n = (source.constant.numer as i128 * k as i128).rem_euclid(d);
    if n * target.constant.denom as i128 != target.constant.numer as i128 * d {
        return false;
    }
    match (&target.radians, &source.radians) {
        (None, None) => true,
        (Some(a), Some(b)) => a == &(b * BigRational::from_integer(BigInt::from(k))),
        (None, Some(b)) => b.is_zero() || k == 0,
        (Some(a), None) => a.is_zero(),
    }
}
fn factor_plan(
    ps: &PathSum,
    cap: usize,
) -> Result<(
    Vec<(Block, PhaseCoeff)>,
    std::collections::BTreeSet<Monomial>,
    usize,
)> {
    let p = &ps.p.terms;
    let mut order: Vec<_> = p.keys().collect();
    order.sort_unstable_by(|a, b| b.len().cmp(&a.len()).then_with(|| a.cmp(b)));
    let mut unused: std::collections::BTreeSet<Monomial> = p.keys().cloned().collect();
    let mut plan = Vec::new();
    let mut probes = 0usize;
    for u in order {
        if u.is_empty() || !unused.contains(u) {
            continue;
        }
        let children: Vec<Monomial> = (0..u.len())
            .map(|i| {
                u.iter()
                    .enumerate()
                    .filter_map(|(j, v)| (i != j).then_some(*v))
                    .collect()
            })
            .collect();
        let mut found = false;
        for (i, a) in children.iter().enumerate() {
            probes += 1;
            ensure!(probes <= cap, "factor probe cap");
            if unused.contains(a) && scaled_eq(&p[u], &p[a], -1) {
                plan.push((Block::Complement(a.clone(), u[i]), p[a].clone()));
                unused.remove(u);
                unused.remove(a);
                found = true;
                break;
            }
        }
        if found || u.len() < 2 {
            continue;
        }
        'pairs: for (i, a) in children.iter().enumerate() {
            for (j, b) in children.iter().enumerate().skip(i + 1) {
                probes += 1;
                ensure!(probes <= cap, "factor probe cap");
                if unused.contains(a)
                    && unused.contains(b)
                    && p[a] == p[b]
                    && scaled_eq(&p[u], &p[a], -2)
                {
                    let common = u
                        .iter()
                        .enumerate()
                        .filter_map(|(k, v)| (k != i && k != j).then_some(*v))
                        .collect();
                    plan.push((Block::Xor(common, u[j], u[i]), p[a].clone()));
                    unused.remove(u);
                    unused.remove(a);
                    unused.remove(b);
                    break 'pairs;
                }
            }
        }
    }
    Ok((plan, unused, probes))
}

impl WmcManager {
    pub(crate) fn try_factored(&mut self, ps: &PathSum) -> Result<bool> {
        #[cfg(feature = "browser-transport")]
        if crate::browser_transport::active() {
            return Ok(false);
        }
        if self.precise_weights.is_none()
            || !ps.v.continuous_vars.is_empty()
            || !(512..=10_000).contains(&ps.p.terms.len())
            || ps.f.functions.len() != ps.v.num_qubits
            || ps.v.path_vars.len() > 1_000_000
            || ps.p.terms.keys().any(|m| m.len() > 128)
        {
            return Ok(false);
        }
        let mut domain: Vec<_> = ps.v.path_vars.iter().copied().collect();
        domain.sort_unstable();
        if !(0..ps.v.num_qubits).all(|i| ps.v.path_vars.contains(&(i as u32))) {
            return Ok(false);
        }
        let valid = |m: &Monomial| {
            m.windows(2).all(|p| p[0] < p[1]) && m.iter().all(|v| ps.v.path_vars.contains(v))
        };
        if ps.p.terms.iter().any(|(m, c)| {
            !valid(m)
                || !c.symbols.is_empty()
                || c.constant.denom <= 0
                || c.constant.numer < 0
                || c.constant.numer >= c.constant.denom
        }) || ps.f.functions.iter().any(|f| !f.iter().all(valid))
        {
            return Ok(false);
        }
        let outputs = ps.f.functions.iter().fold(0usize, |a, f| {
            a.saturating_add(f.len().saturating_mul(2).saturating_add(1))
        });
        if domain
            .len()
            .saturating_add(ps.p.terms.len().saturating_mul(2))
            .saturating_add(outputs)
            >= i32::MAX as usize
        {
            return Ok(false);
        }
        let Ok((plan, unused, _probes)) = factor_plan(ps, 50_000) else {
            return Ok(false);
        };
        {
            // Exact structural accounting, before allocating any candidate
            // CNF or computing MPFR weights. Weighted aliases plus unique
            // neutral XOR pairs; same trace cost on both arms (shared emitter).
            let factors = plan.len() + unused.len();
            let mut shared = std::collections::BTreeSet::new();
            let mut phase_c = unused.iter().map(|m| m.len() + 1).sum::<usize>();
            for (block, _) in &plan {
                match block {
                    Block::Complement(m, _) => phase_c += m.len() + 2,
                    Block::Xor(m, x, y) => {
                        phase_c += m.len() + 2;
                        shared.insert(((*x).min(*y), (*x).max(*y)));
                    }
                }
            }
            phase_c += 4 * shared.len();
            let mut tv = 0usize;
            let mut tc = 0usize;
            for f in &ps.f.functions {
                if f.is_empty() {
                    tv += 1;
                    tc += 1;
                } else {
                    tv += f.iter().filter(|m| m.len() != 1).count() + f.len() - 1;
                    tc += f
                        .iter()
                        .filter(|m| m.len() != 1)
                        .map(|m| m.len() + 1)
                        .sum::<usize>()
                        + 4 * (f.len() - 1);
                }
                tc += 2;
            }
            let fv = domain.len() + tv + ps.p.terms.len();
            let fc = tc + ps.p.terms.keys().map(|m| m.len() + 1).sum::<usize>();
            let cv = domain.len() + tv + factors + shared.len();
            let cc = tc + phase_c;
            // Cohort-derived exploratory gate: >=25% savings in factors,
            // variables AND clauses. Not a solver-time guarantee.
            if (factors as u128) * 4 > (ps.p.terms.len() as u128) * 3
                || (cv as u128) * 4 > (fv as u128) * 3
                || (cc as u128) * 4 > (fc as u128) * 3
            {
                return Ok(false);
            }
        }
        let bits = self.precise_weight_bits;
        let w = self;
        for v in domain {
            w.get_dimacs_var(v);
        }
        let mut cache = BTreeMap::new();
        for (block, c) in plan {
            let ops = match block {
                Block::Complement(a, b) => {
                    let mut ops: Vec<_> = a.iter().map(|v| w.var_map[v]).collect();
                    ops.push(-w.var_map[&b]);
                    ops
                }
                Block::Xor(common, x, y) => {
                    let a = w.var_map[&x];
                    let b = w.var_map[&y];
                    let z = xor(w, a, b, &mut cache);
                    let mut ops: Vec<_> = common.iter().map(|v| w.var_map[v]).collect();
                    ops.push(z);
                    ops
                }
            };
            weighted(w, &ops, &c, bits)?;
        }
        for m in unused {
            let ops: Vec<_> = m.iter().map(|v| w.var_map[v]).collect();
            weighted(w, &ops, &ps.p.terms[&m], bits)?;
        }
        w.encode_trace_constraints(ps);
        Ok(true)
    }
}
