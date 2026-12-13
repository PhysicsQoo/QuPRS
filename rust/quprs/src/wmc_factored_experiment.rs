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
    let z = if ops.len()==1 && ops[0]>0 && !w.weights.contains_key(&ops[0])
                && std::env::var_os("DIRECT_UNARY").is_some() {
        ops[0]
    } else { and(w, ops) };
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

fn parse_research_pair_cap(value: Option<&std::ffi::OsStr>) -> Result<Option<usize>> {
    let Some(value) = value else { return Ok(None) };
    let cap = value.to_str().and_then(|s| s.parse::<usize>().ok())
        .filter(|k| (2..=8).contains(k));
    cap.map(Some).ok_or_else(|| anyhow::anyhow!("invalid research PAIR_CAP: expected 2..=8"))
}

#[cfg(test)]
mod research_pair_cap_validation {
    use super::parse_research_pair_cap;
    use std::ffi::OsStr;

    #[test]
    fn parsed_mode_cannot_discard_weights() {
        assert_eq!(parse_research_pair_cap(None).unwrap(), None);
        for n in 2..=8 {
            assert_eq!(parse_research_pair_cap(Some(OsStr::new(&n.to_string()))).unwrap(), Some(n));
        }
        for bad in ["bogus", "1", "9", "", "-1", "18446744073709551616"] {
            assert!(parse_research_pair_cap(Some(OsStr::new(bad))).is_err());
        }
    }
}

impl WmcManager {
    pub(crate) fn try_factored(&mut self, ps: &PathSum) -> Result<bool> {
        #[cfg(feature = "browser-transport")]
        if crate::browser_transport::active() {
            return Ok(false);
        }
        let spectrum_mode=std::env::var("SPECTRUM").ok();
        // Use the same validated value for eligibility and deferred weight emission.
        let cap = parse_research_pair_cap(std::env::var_os("PAIR_CAP").as_deref())?;
        let sample=std::env::var_os("SAMPLE").is_some()
            && std::env::var_os("PARITY_FAST").is_some()
            && cap.is_some() && ps.v.path_vars.len()<=120;
        if sample {eprintln!("SAMPLE vars={} terms={}",ps.v.path_vars.len(),ps.p.terms.len());}
        if self.precise_weights.is_none()
            || !ps.v.continuous_vars.is_empty()
            || (spectrum_mode.is_none() && !(512..=10_000).contains(&ps.p.terms.len()) && !(sample && ps.p.terms.len()>10_000))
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
        if std::env::var_os("SHEAR").is_some(){return shear(self,ps,&domain)}
        if let Some(mode)=spectrum_mode {
            let poly=spectrum(ps,&domain).or_else(||{
                if std::env::var_os("LOCAL").is_some(){local_rows(ps,&domain)}else{None}
            });
            if let Some(poly)=poly {
                emit_parity(self,ps,&domain,poly,mode=="cost")?;
                return Ok(true);
            }
            return Ok(false);
        }
        let fast=std::env::var_os("PARITY_FAST").is_some()
            && domain.len()<=120 && cap.is_some();
        let (plan,unused) = if fast { (Vec::new(),Default::default()) } else {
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
        (plan,unused)
        };
        let bits = self.precise_weight_bits;
        let w = self;
        for v in domain {
            w.get_dimacs_var(v);
        }
        let mut cache = BTreeMap::new();
        let mut terms=Vec::new();
        if fast {
            use rustc_hash::FxHashMap;
            let mut classes:FxHashMap<&PhaseCoeff,usize>=Default::default();
            let mut coeffs=Vec::new();
            let mut poly:FxHashMap<u128,usize>=Default::default();
            for (m,c) in &ps.p.terms {
                let id=*classes.entry(c).or_insert_with(|| {coeffs.push(c);coeffs.len()-1});
                let mask=m.iter().fold(0u128,|s,v|s|(1u128<<(w.var_map[v]-1)));
                ensure!(poly.insert(mask,id).is_none());
            }
            let mut same:FxHashMap<(usize,usize),bool>=Default::default();
            let mut probes=0usize;
            let mut rounds=0;
            let mut children=[(0u32,0usize);128];
            for _ in 0..64 {
                if w.next_var_id>128 {break;}
                let mut hits:FxHashMap<(u32,u32),usize>=Default::default();
                let mut sample_rows=poly.iter().collect::<Vec<_>>();
                if sample && sample_rows.len()>1024 {
                    // Deterministic subset by independent permutation of bit patterns.
                    sample_rows.select_nth_unstable_by_key(1024,|&(&m,_)|
                        (m.wrapping_mul(0x9e3779b97f4a7c15d1b54a32d192ed03u128).rotate_left(31),m));
                    sample_rows.truncate(1024);
                }
                for (&m,&c) in sample_rows {
                    let mut mask=m;
                    let mut n=0;
                    while mask!=0 {
                        let x=mask.trailing_zeros(); mask&=mask-1;
                        if let Some(&v)=poly.get(&(m^(1u128<<x))) {
                            children[n]=(x,v);n+=1;
                        }
                    }
                    for (i,&(x,a)) in children[..n].iter().enumerate() {
                        for &(y,b) in &children[i+1..n] {
                            probes+=1;
                            if a==b && *same.entry((c,a)).or_insert_with(||scaled_eq(coeffs[c],coeffs[a],-2)) {
                                *hits.entry((x,y)).or_default()+=1;
                            }
                        }
                    }
                }
                let Some(((x,y),count))=hits.into_iter().min_by_key(|(p,n)|(usize::MAX-*n,*p)) else {break};
                if count<2 || probes>2_000_000 {break;}
                let z=xor(w,x as i32+1,y as i32+1,&mut cache);
                let (u,v,t)=(1u128<<x,1u128<<y,1u128<<(z-1));
                let rows:Vec<_>=poly.iter().filter_map(|(&m,&c)| {
                    if m&u==0 || m&v==0 {return None;}
                    let a=*poly.get(&(m^u))?;
                    (Some(&a)==poly.get(&(m^v)) && *same.entry((c,a)).or_insert_with(||scaled_eq(coeffs[c],coeffs[a],-2))).then_some((m,a))
                }).collect();
                ensure!(rows.len()>=count);
                for (m,a) in rows {
                    poly.remove(&m);poly.remove(&(m^u));poly.remove(&(m^v));
                    ensure!(poly.insert((m^u^v)|t,a).is_none());
                }
                rounds+=1;
            }
            eprintln!("MASK rounds={rounds} terms={} classes={} probes={probes}",poly.len(),classes.len());
            for (mut m,c) in poly {
                let mut a=Vec::new();
                while m!=0 {a.push(m.trailing_zeros() as i32+1);m&=m-1;}
                terms.push((a,coeffs[c].clone()));
            }
            terms.sort_by(|a,b|a.0.cmp(&b.0));
        } else if std::env::var_os("PARITY").is_some() && cap.is_some() {
            let mut poly:rustc_hash::FxHashMap<Vec<i32>,&PhaseCoeff>=ps.p.terms.iter()
                .map(|(m,c)|(m.iter().map(|v|w.var_map[v]).collect(),c)).collect();
            let mut probes=0usize;
            let mut rounds=0;
            for _ in 0..64 {
                let mut hits:rustc_hash::FxHashMap<(i32,i32),Vec<Vec<i32>>>=Default::default();
                for (m,&c) in &poly {
                    if m.len()<2 {continue;}
                    let mut children=Vec::new();
                    for i in 0..m.len() {
                        let mut a=m.clone();a.remove(i);
                        if let Some(&ca)=poly.get(&a) {
                            children.push((m[i],ca));
                        }
                    }
                    for (i,&(x,a)) in children.iter().enumerate() {
                        let mut valid=None;
                        for &(y,b) in &children[i+1..] {
                            probes+=1;
                            if a==b && *valid.get_or_insert_with(||scaled_eq(c,a,-2)) {
                                hits.entry((x,y)).or_default().push(m.clone());
                            }
                        }
                    }
                }
                let Some(((x,y),mut rows))=hits.into_iter().min_by_key(|(pair,v)|(usize::MAX-v.len(),*pair)) else {break};
                if rows.len()<2 || probes>2_000_000 {break;}
                let z=xor(w,x,y,&mut cache);
                rows.sort_unstable();
                for m in rows {
                    let mut a=m.clone(); a.retain(|&v|v!=x);
                    let mut b=m.clone(); b.retain(|&v|v!=y);
                    let c=poly.remove(&a).unwrap();
                    ensure!(poly.remove(&b)==Some(c) && poly.remove(&m).is_some());
                    a.retain(|&v|v!=y);a.push(z);
                    ensure!(poly.insert(a,c).is_none());
                }
                rounds+=1;
            }
            eprintln!("PARITY rounds={rounds} terms={} probes={probes}",poly.len());
            terms=poly.into_iter().map(|(m,c)|(m,c.clone())).collect();
            terms.sort_by(|a,b|a.0.cmp(&b.0));
        } else {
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
            if cap.is_some() { terms.push((ops,c)); }
            else { weighted(w, &ops, &c, bits)?; }
        }
        for m in unused {
            let ops: Vec<_> = m.iter().map(|v| w.var_map[v]).collect();
            if cap.is_some() { terms.push((ops,ps.p.terms[&m].clone())); }
            else { weighted(w, &ops, &ps.p.terms[&m], bits)?; }
        }
        }
        if let Some(k)=cap {
            for (a,_) in &mut terms { a.sort_unstable(); }
            let mut rounds=0;
            while terms.iter().any(|(a,_)|a.len()>k) && rounds<64 {
                let mut pairs=rustc_hash::FxHashMap::default();
                for (a,_) in &terms {
                    if a.len()<=k { continue; }
                    for (i,&x) in a.iter().enumerate() {
                        for &y in &a[i+1..] {
                            *pairs.entry((x,y)).or_insert(0usize)+=1;
                        }
                    }
                }
                let (&(x,y),_)=pairs.iter().min_by_key(|&(p,n)|(usize::MAX-*n,*p)).unwrap();
                let z=and(w,&[x,y]);
                for (a,_) in &mut terms {
                    if a.contains(&x) && a.contains(&y) {
                        a.retain(|&u|u!=x && u!=y);
                        a.push(z);
                    }
                }
                rounds+=1;
            }
            eprintln!("PAIR k={k} helpers={rounds} max={}",terms.iter().map(|t|t.0.len()).max().unwrap_or(0));
            for (a,c) in terms { weighted(w,&a,&c,bits)?; }
        }
        w.encode_trace_constraints(ps);
        Ok(true)
    }
}

// Experimental parity basis for the exact rational-radian part of the residual.
fn spectrum(ps:&PathSum, domain:&[u32])->Option<Vec<(Vec<i32>,BigRational)>> {
    use num_integer::Integer;
    use rustc_hash::FxHashMap;
    if domain.len()>120 || ps.p.terms.len()>200_000 {return None;}
    let mut rows=Vec::new();
    let mut den=1i128;
    let mut intercept=None;
    let mut active=0u128;
    for (m,c) in &ps.p.terms {
        let Some(a)=&c.radians else {continue;};
        if m.is_empty() {intercept=Some(a.clone());continue;}
        let d=a.denom().to_i128()?.checked_mul(1i128<<m.len())?;
        den=(den/den.gcd(&d)).checked_mul(d)?;
        let mut s=0u128;
        for v in m { s|=1u128<<domain.binary_search(v).ok()?; }
        active|=s;
        rows.push((s,a.numer().to_i128()?,d));
    }
    if rows.is_empty(){return None;}
    let mut map:FxHashMap<u128,i128>=Default::default();
    for (s,n,d) in rows {map.insert(s,n.checked_mul(den/d)?);}
    let mut buf=Vec::new();
    while active!=0 {
        let bit=active&active.wrapping_neg();
        active^=bit;
        buf.clear();
        buf.extend(map.keys().filter(|s|**s&bit!=0).copied());
        for &s in &buf {
            let y=map.get_mut(&s)?;
            let old=*y;
            *y=old.checked_neg()?;
            let k=s^bit;
            let val=map.entry(k).or_insert(0);
            *val=val.checked_add(old)?;
            if *val==0 {map.remove(&k);}
            if map.len()>400_000 {return None;}
        }
    }
    map.remove(&0);
    if map.len()>ps.p.terms.len() || map.len()>4096 {return None;}
    let mut poly=Vec::new();
    if let Some(a)=intercept {poly.push((Vec::new(),a));}
    for (mut m,c) in map {
        let mut vars=Vec::new();
        while m!=0 {vars.push(m.trailing_zeros() as i32+1);m&=m-1;}
        poly.push((vars,BigRational::new(BigInt::from(c)*(-2),BigInt::from(den))));
    }
    poly.sort_by(|a,b|a.0.cmp(&b.0));
    Some(poly)
}

fn emit_parity(w:&mut WmcManager,ps:&PathSum,domain:&[u32],mut rows:Vec<(Vec<i32>,BigRational)>,cost:bool)->Result<()> {
    let bits=w.precise_weight_bits;
    for &v in domain {w.get_dimacs_var(v);}
    let mut cache=BTreeMap::new();
    let mut reused=0;
    let spectrum_size=rows.len();
    let graph=std::env::var_os("NEIGHBORS").is_some();
    let mut edges=std::collections::BTreeSet::new();
    if graph {
        for (m,c) in &ps.p.terms {
            if m.len()==2 && c.constant==crate::rational::Rational::HALF {
                edges.insert((w.var_map[&m[0]],w.var_map[&m[1]]));
            }
        }
    }
    if let Ok(how)=std::env::var("CARD"){encode_card(w,&mut rows,&mut cache,&how)?}
    let initial_edges=edges.len();
    let pair=|u:i32,v:i32| (u.min(v),u.max(v));
    if cost {
        // Prefer pairs that replace the most gates. On ties, retire operands
        // with the fewest unshared parity incidences, then use variable ID.
        for _ in 0..64 {
            let mut hits=BTreeMap::<(i32,i32),usize>::new();
            let mut fan=vec![0usize;w.next_var_id as usize];
            for (a,_) in &rows {
                for (i,&x) in a.iter().enumerate() {
                    fan[x as usize]+=1;
                    for &y in &a[i+1..] { *hits.entry((x,y)).or_default()+=1; }
                }
            }
            let mut adj=vec![std::collections::BTreeSet::new();w.next_var_id as usize];
            for &(x,y) in &edges {adj[x as usize].insert(y);adj[y as usize].insert(x);}
            let best=hits.into_iter().map(|((x,y),n)|{
                let common=adj[x as usize].intersection(&adj[y as usize]).count();
                let ext=fan[x as usize]+fan[y as usize]-2*n;
                ((usize::MAX-(4*(n-1)+3*common),ext,x,y),n,common)
            }).min();
            let Some(((_,_,x,y),n,common))=best else {break};
            if n<2 && common==0 {break;}
            let z=xor(w,x,y,&mut cache);
            for &u in adj[x as usize].intersection(&adj[y as usize]) {
                ensure!(edges.remove(&pair(x,u)) && edges.remove(&pair(y,u)));
                if !edges.insert(pair(u,z)) {edges.remove(&pair(u,z));}
            }
            for (a,_) in &mut rows {
                if a.contains(&x)&&a.contains(&y) {
                    a.retain(|v|*v!=x&&*v!=y);a.push(z);
                }
            }
            reused+=n-1;
        }
    }
    for (a,r) in rows {
        let c=PhaseCoeff{radians:Some(r),..PhaseCoeff::ZERO};
        if let Some(z)=a.into_iter().reduce(|x,y|xor(w,x,y,&mut cache)) {
            if cost && !w.weights.contains_key(&z) {
                let weight=crate::precise_weight::from_phase(&c,bits)?;
                w.precise_weights.as_mut().unwrap().insert(z,weight);
                w.weights.insert(z,Complex::new(1.0,0.0));
            } else {weighted(w,&[z],&c,bits)?;}
        } else {weighted(w,&[],&c,bits)?;}
    }
    if graph {
        eprintln!("EDGES {} -> {}",initial_edges,edges.len());
        for &(x,y) in &edges { weighted(w,&[x,y],&PhaseCoeff::HALF,bits)?; }
    }
    let mut constants:Vec<_>=ps.p.terms.iter().filter(|(m,c)|c.constant.numer!=0 &&
        !(graph && m.len()==2 && c.constant==crate::rational::Rational::HALF)).collect();
    constants.sort_by_key(|(m,_)|*m);
    for (m,c) in constants {
        let ops:Vec<_>=m.iter().map(|v|w.var_map[v]).collect();
        weighted(w,&ops,&PhaseCoeff::new_constant(c.constant),bits)?;
    }
    w.encode_trace_constraints(ps);
    eprintln!("SPECTRUM cost={cost} support={spectrum_size} xor={} reuse={reused} terms={} clauses={} weights={}",cache.len(),ps.p.terms.len(),w.clauses.len(),w.weights.len());
    Ok(())
}

// Unimodular Boolean basis changes on a fixed turn grid. Only for the research probe.
fn shear(w:&mut WmcManager,ps:&PathSum,domain:&[u32])->Result<bool> {
    use rustc_hash::FxHashMap;
    use crate::rational::Rational;
    let n=domain.len();
    if n>63 || ps.p.terms.len()>30000 {return Ok(false)}
    let mut p=FxHashMap::<u64,i64>::default();
    let den=ps.p.terms.values().map(|c|c.constant.denom).max().unwrap_or(1);
    if den>65536 {return Ok(false)}
    for (m,c) in &ps.p.terms {
        if c.radians.is_some() || den%c.constant.denom!=0 {return Ok(false)}
        let k=m.iter().fold(0u64,|a,x|a|1<<domain.binary_search(x).unwrap());
        p.insert(k,c.constant.numer*(den/c.constant.denom));
    }
    let mut steps=Vec::new();
    let mut probes=0;
    let mut subset=Vec::new();
    let mut log=vec![p.len()];
    'round: for _ in 0..32 {
        let mut best=(0i64,0usize,0usize);
        // For each outside monomial M, Bx+Cy+Dxy -> Bx+(B+C+D)y+(-2B-D)xy.
        for x in 0..n {
            let u=1u64<<x;
            subset.clear();subset.extend(p.iter().filter(|(m,_)|**m&u!=0).map(|(&m,&a)|(m,a)));
            for y in 0..n {
                if x==y {continue}
                let v=1u64<<y;
                let mut saved=0;
                probes+=subset.len();
                if probes>60_000_000 {break 'round}
                for &(m,a) in &subset {
                    let (b,d)=if m&v==0 {(a,p.get(&(m|v)).copied().unwrap_or(0))}else{
                        if p.contains_key(&(m^v)){continue}
                        (0,a)
                    };
                    let c=p.get(&((m^u)|v)).copied().unwrap_or(0);
                    saved+=i64::from(c!=0)+i64::from(d!=0)-i64::from((b+c+d)%den!=0)-i64::from((2*b+d)%den!=0);
                }
                if saved>best.0 {best=(saved,x,y)}
            }
        }
        let (saved,x,y)=best;
        if saved==0 {break}
        let (u,v)=(1u64<<x,1u64<<y);
        let mut q=p.clone();
        for (&m,&a) in &p {
            if m&u==0 {continue}
            let z=(m^u)|v;
            for (k,b) in [(z,a),(z|u,-2*a)] {
                let c=(q.get(&k).copied().unwrap_or(0)+b).rem_euclid(den);
                if c==0 {q.remove(&k);}else{q.insert(k,c);}
            }
        }
        ensure!(q.len()+saved as usize==p.len());
        steps.push((x,y));p=q;log.push(p.len());
    }
    if steps.is_empty(){return Ok(false)}
    let mut wire:Vec<i32>=domain.iter().map(|&v|w.get_dimacs_var(v)).collect();
    let bits=w.precise_weight_bits;
    let mut terms:Vec<_>=p.into_iter().collect();terms.sort_unstable();
    for (mut m,a) in terms{
        let mut row=Vec::new();
        while m!=0{row.push(wire[m.trailing_zeros() as usize]);m&=m-1;}
        weighted(w,&row,&PhaseCoeff::new_constant(Rational::new(a,den)),bits)?;
    }
    // Restore trace coordinates only. The summation domain has already been reindexed.
    let mut cache=BTreeMap::new();
    for &(x,y) in steps.iter().rev(){wire[x]=xor(w,wire[x],wire[y],&mut cache);}
    for (&v,t) in domain.iter().zip(wire){w.var_map.insert(v,t);}
    w.encode_trace_constraints(ps);
    eprintln!("SHEAR den={den} n={n} counts={log:?} steps={steps:?} probes={probes} clauses={}",w.clauses.len());
    Ok(true)
}

// Balanced binary sum of Boolean variables, little endian.
fn binary_sum(w:&mut WmcManager,xs:&[i32],cache:&mut BTreeMap<(i32,i32),i32>)->Vec<i32>{
    if xs.len()==1{return xs.to_vec()}
    let half=xs.len()/2;
    let a=binary_sum(w,&xs[..half],cache);
    let b=binary_sum(w,&xs[half..],cache);
    let mut carry=None;
    let mut out=vec![];
    for i in 0..a.len().max(b.len()){
        let mut args=vec![];
        if i<a.len(){args.push(a[i])}
        if i<b.len(){args.push(b[i])}
        if let Some(z)=carry.take(){args.push(z)}
        match args.as_slice(){
            [x]=>out.push(*x),
            &[x,y]=>{out.push(xor(w,x,y,cache));carry=Some(and(w,&[x,y]));},
            &[x,y,z]=>{
                let t=xor(w,x,y,cache);
                out.push(xor(w,t,z,cache));
                let c=fresh(w);
                for (i,j) in [(x,y),(x,z),(y,z)] {
                    w.clauses.extend([vec![i,j,-c],vec![-i,-j,c]]);
                }
                carry=Some(c);
            },
            _=>unreachable!()
        }
    }
    if let Some(c)=carry{out.push(c)}
    // Discard an overflow coordinate only if the input bound proves it false.
    out.truncate(xs.len().ilog2() as usize+1);
    out
}
// Necessary local saving before weighting. Count every half-adder as one
// XOR and one AND, full-adder as two XORs and a majority. The last carry
// coordinate might be unused but the current compiler still defines it.
fn counter_definition_cost(n:usize)->usize {
    if n<2{return 0}
    let (a,b)=(n/2,n-n/2);
    let width=|i:usize|i.ilog2() as usize+1;
    let paired=width(a);
    let extra=width(b)-paired;
    counter_definition_cost(a)+counter_definition_cost(b)
        +7*(1+extra)+14*(paired-1)
}
fn encode_card(w:&mut WmcManager,rows:&mut Vec<(Vec<i32>,BigRational)>,cache:&mut BTreeMap<(i32,i32),i32>,how:&str)->Result<()>{
    use num_traits::Signed;
    let mut components=BTreeMap::<BigRational,BTreeMap<i32,std::collections::BTreeSet<i32>>>::new();
    for (row,r) in rows.iter(){
        if let &[a,b]=row.as_slice(){
            let g=components.entry(r.abs()).or_default();
            g.entry(a).or_default().insert(b);g.entry(b).or_default().insert(a);
        }
    }
    let bits=w.precise_weight_bits;
    for (r,mut g) in components {
        while let Some((&v,_))=g.first_key_value(){
            let mut group=std::collections::BTreeSet::new();let mut pending=vec![v];let mut degree=0;
            while let Some(x)=pending.pop(){
                if let Some(nb)=g.remove(&x){
                    group.insert(x);degree+=nb.len();pending.extend(nb);
                }
            }
            let core=std::env::var_os("CORE").is_some();
            if core && group.len()>=6 && degree!=group.len()*(group.len()-1) {
                // Peel to a complete induced core. Leave every incident exterior row untouched.
                let mut adj=BTreeMap::<i32,Vec<i32>>::new();
                for (a,c) in rows.iter(){
                    if a.len()==2 && group.contains(&a[0]) && group.contains(&a[1]) && c.abs()==r{
                        adj.entry(a[0]).or_default().push(a[1]);adj.entry(a[1]).or_default().push(a[0]);
                    }
                }
                while group.len()>=6 && degree!=group.len()*(group.len()-1){
                    let x=*group.iter().min_by_key(|u|adj[*u].len()).unwrap();
                    group.remove(&x);
                    for y in adj.remove(&x).unwrap(){adj.get_mut(&y).unwrap().retain(|z|*z!=x);degree-=2;}
                }
                if group.len()<6 {continue}
            }
            let n=group.len();
            if n<4 || degree!=n*(n-1){continue}
            let member=|row:&Vec<i32>,c:&BigRational| row.len()==2 && group.contains(&row[0]) && group.contains(&row[1]) && c.abs()==r;
            let pos=rows.iter().filter(|(row,c)|member(row,c)&&c.is_positive()).count();
            let neg=degree/2-pos;
            let residual=pos.min(neg);
            if (how=="pure" && residual>0) || (how=="mixed" && residual==0){continue}
            if std::env::var_os("ADMIT").is_some() {
                let saved=4*(degree/2-residual);
                let definitions=counter_definition_cost(n);
                if definitions>=saved{
                    eprintln!("KEEP n={n} definitions={definitions} replacing={saved}");
                    continue
                }
            }
            let base=if pos>neg {r.clone()}else{-r.clone()};
            let mut flip=std::collections::BTreeSet::new();
            if std::env::var_os("GAUGE").is_some() && residual>0{
                let first=*group.first().unwrap();
                for (a,c) in rows.iter(){
                    if member(a,c) && a[0]==first && *c!=base {flip.insert(a[1]);}
                }
                if !rows.iter().all(|(a,c)|!member(a,c) ||
                    (flip.contains(&a[0]) ^ flip.contains(&a[1]))==(*c!=base)){
                    flip.clear();
                }
            }
            for (row,c) in rows.iter_mut(){
                if member(row,c){
                    if flip.contains(&row[0])^flip.contains(&row[1]){*c+=&base;}else{*c-=&base;}
                }
            }
            rows.retain(|(_,c)|!c.is_zero());
            let wires=binary_sum(w,&group.iter().map(|x|if flip.contains(x){-*x}else{*x}).collect::<Vec<_>>(),cache);
            let mut term=|ops:&[i32],scale:i64|->Result<()>{
                if scale!=0{weighted(w,ops,&PhaseCoeff{radians:Some(&base*BigInt::from(scale)),..PhaseCoeff::ZERO},bits)?}
                Ok(())
            };
            if !flip.is_empty(){
                term(&[],-((flip.len()*(n-flip.len())) as i64))?;
                eprintln!("GAUGE flipped={} removed={residual}",flip.len());
            }
            for (i,&x) in wires.iter().enumerate(){
                term(&[x],(n as i64-(1<<i))<<i)?;
                for (j,&y) in wires[..i].iter().enumerate(){term(&[x,y],-(2i64<<(i+j)))?}
            }
            eprintln!("CARD n={n} rows={} residual={residual} outputs={}",degree/2,wires.len());
        }
    }
    Ok(())
}

// Sparse transform for a large domain with short local supports. A term r*M_A
// contributes (-1)^|S| r / 2^|A| to each nonempty Fourier coefficient S subset A.
fn local_rows(ps:&PathSum,domain:&[u32])->Option<Vec<(Vec<i32>,BigRational)>>{
    use num_integer::Integer;
    let mut den=1i128;
    let mut cost=0usize;
    let mut origin=None;
    let mut terms=vec![];
    for (m,c) in &ps.p.terms{
        let Some(q)=&c.radians else {continue};
        if m.is_empty(){origin=Some(q.clone());continue}
        if m.len()>19{return None}
        cost+=1usize<<m.len();
        if cost>1_000_000{return None}
        let k=q.denom().to_i128()?.checked_mul(1i128<<m.len())?;
        den=(den/den.gcd(&k)).checked_mul(k)?;
        let mut ids=vec![];
        for i in m {ids.push(domain.binary_search(i).ok()? as i32+1)}
        terms.push((ids,q.numer().to_i128()?,k));
    }
    if terms.is_empty(){return None}
    let mut map=rustc_hash::FxHashMap::<Vec<i32>,i128>::default();
    for (a,n,d) in terms {
        let v=n.checked_mul(den/d)?;
        for mut s in 1..(1usize<<a.len()){
            let mut key=Vec::with_capacity(s.count_ones() as usize);
            while s!=0 {key.push(a[s.trailing_zeros() as usize]);s&=s-1;}
            let c=map.entry(key).or_default();
            *c=c.checked_add(v)?;
        }
        if map.len()>400000{return None}
    }
    let mut rows=vec![];
    if let Some(c)=origin{rows.push((vec![],c))}
    for (m,c) in map{
        if c==0{continue}
        let sign=if m.len()%2==1{2}else{-2};
        rows.push((m,BigRational::new(BigInt::from(c)*sign,BigInt::from(den))));
    }
    if rows.len()>4096 || rows.len()>ps.p.terms.len(){return None}
    rows.sort_by(|a,b|a.0.cmp(&b.0));
    eprintln!("LOCAL domain={} subsets={cost} rows={}",domain.len(),rows.len());
    Some(rows)
}
