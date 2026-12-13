// src/pathsum/phase_poly.rs
use rustc_hash::{FxHashMap, FxHashSet};
use std::collections::hash_map::Entry;
use std::ops::AddAssign;

use crate::rational::PhaseCoeff;

pub type Monomial = Vec<u32>;

#[derive(Clone, Debug, Default)]
pub struct PhasePolynomial {
    pub terms: FxHashMap<Monomial, PhaseCoeff>,
}

impl PhasePolynomial {
    pub fn new() -> Self {
        Self { terms: FxHashMap::default() }
    }

    pub fn add_term(&mut self, mut monomial: Monomial, coeff: PhaseCoeff) {
        if coeff.is_zero() { return; }
        monomial.sort_unstable();
        monomial.dedup();
        
        match self.terms.entry(monomial) {
            Entry::Occupied(mut entry) => {
                entry.get_mut().add_assign(coeff);
                if entry.get().is_zero() { entry.remove(); }
            }
            Entry::Vacant(entry) => { entry.insert(coeff); }
        }
    }

    pub fn extract_terms_with_var(&self, var_id: u32) -> Vec<(&Monomial, &PhaseCoeff)> {
        self.terms.iter().filter(|(m, _): &(&Vec<u32>, &PhaseCoeff)| m.contains(&var_id)).collect()
    }

    pub fn get_used_vars(&self) -> rustc_hash::FxHashSet<u32> {
        let mut used_vars = rustc_hash::FxHashSet::default();
        for mono in self.terms.keys() {
            used_vars.extend(mono.iter().copied());
        }
        used_vars
    }
    /// Substitute a Boolean polynomial without cloning source phase coefficients.
    ///
    /// Remove every affected term before reinsertion: inserting early can merge
    /// into a term that still needs to be removed, silently losing its phase.
    pub fn substitute_var_with_poly(
        &mut self,
        target_var: u32,
        sub_poly: &FxHashSet<Monomial>,
    ) {
        // HashMap cannot move out values while iterating borrowed entries.
        // Clone only the keys needed to locate them; move each PhaseCoeff out.
        let keys: Vec<Monomial> = self.terms.keys()
            .filter(|mono| mono.contains(&target_var))
            .cloned()
            .collect();
        if keys.is_empty() { return; }

        let mut extracted = Vec::with_capacity(keys.len());
        for key in keys {
            let (mut monomial, coeff) = self.terms.remove_entry(&key)
                .expect("substituted phase term must still exist");
            monomial.retain(|&x| x != target_var);
            extracted.push((monomial, coeff));
        }

        // x <- 0: terms containing x vanish; the other terms stay intact.
        if sub_poly.is_empty() { return; }

        // x <- monomial: multiplication is a set-union of Boolean variables.
        // No XOR expansion, temporary hash sets, or PhaseCoeff clones needed.
        if sub_poly.len() == 1 {
            let replacement = sub_poly.iter().next().expect("singleton polynomial");
            for (mut monomial, coeff) in extracted {
                monomial.extend_from_slice(replacement);
                self.add_term(monomial, coeff);
            }
            return;
        }

        if (extracted.len()>64 || sub_poly.len()>7) && phase_research("MUL"){
            if let Some(result)=mul_parity(&extracted,sub_poly){
                for (m,c) in result{self.add_term(m,c)}
                return
            }
        }
        // Split the Boolean and phase domains by their true cost:
        // - Clifford/symbolic-only coefficients can profit from reusing one
        //   bounded integer XOR expansion across affected source terms.
        // - An exact-radian coefficient owns a potentially large BigRational.
        //   First multiply AND/XOR over F_2 so duplicate Boolean monomials
        //   cancel BEFORE cloning/scaling any expensive source phase.
        //
        // Mixing exact radians with cheap coefficients is deliberately kept
        // in the parity-first path as a whole. The native CodSpeed Decimal5
        // and Mixed5 witnesses showed substantial regressions when eagerly
        // expanding before these Boolean cancellations.
        //
        // The legacy 12-term bound is a defensive combinatorial cap; never
        // truncate arbitrary-angle terms or change source precision.
        if should_share_xor_expansion(&extracted, sub_poly.len()) {
            let mut expansions: FxHashMap<usize, FxHashMap<Monomial, i64>> =
                FxHashMap::default();
            for (rest, phase) in extracted {
                let max_order = phase_xor_max_order(&phase);
                let expanded = expansions.entry(max_order)
                    .or_insert_with(|| expand_xor_to_arithmetic(sub_poly, max_order));
                for (part, &factor) in expanded.iter() {
                    if factor == 0 { continue; }
                    let mut monomial = rest.clone();
                    monomial.extend_from_slice(part);
                    // add_term canonicalizes the Boolean product and merges
                    // collisions, preserving the exact modulo-one phase.
                    self.add_term(monomial, phase.clone() * factor);
                }
            }
            return;
        }

        // Parity-first: materialize only the surviving Boolean monomials
        // before the arithmetic phase expansion. The single-monomial
        // product avoids allocating a one-element temporary polynomial.
        for (rest, coeff) in extracted {
            let product = boolean_monomial_xor_product(&rest, sub_poly);
            *self += (&product, coeff);
        }
    }
}

// The shared path must be cheap for *every* affected term. Otherwise a
// single exact-radian coefficient can force a full expensive expansion
// before Boolean XOR cancellations, as established by native CodSpeed.
#[inline]
fn should_share_xor_expansion(
    extracted: &[(Monomial, PhaseCoeff)],
    xor_terms: usize,
) -> bool {
    extracted.len() > 1
        && xor_terms <= 12
        && extracted.iter().all(|(_, phase)| phase.radians.is_none())
}

// Preserve F_2 parity before invoking any exact-radian phase arithmetic.
// Multiplication by one monomial distributes over XOR. If two products
// coincide by Boolean idempotence, they cancel, not add.
fn boolean_monomial_xor_product(
    rest: &Monomial,
    xor_terms: &FxHashSet<Monomial>,
) -> FxHashSet<Monomial> {
    let mut product = FxHashSet::default();
    for part in xor_terms {
        let combined = crate::pathsum::mul_monomials(rest, part);
        if !product.remove(&combined) {
            product.insert(combined);
        }
    }
    product
}

impl AddAssign<PhaseCoeff> for PhasePolynomial {
    fn add_assign(&mut self, rhs: PhaseCoeff) {
        if !rhs.is_zero() {
            self.add_term(vec![], rhs);
        }
    }
}

// This is also used by the shared XOR expansion above.  Keep the
// truncation rule identical to the original PhasePolynomial AddAssign path.
#[inline]
fn phase_xor_max_order(phase: &PhaseCoeff) -> usize {
    if !phase.symbols.is_empty() || phase.radians.is_some() {
        usize::MAX
    } else {
        let denom_u64 = phase.constant.denom as u64;
        if denom_u64.is_power_of_two() {
            denom_u64.trailing_zeros() as usize
        } else {
            usize::MAX
        }
    }
}

impl AddAssign<(&FxHashSet<Monomial>, PhaseCoeff)> for PhasePolynomial {
    fn add_assign(&mut self, (poly, phase): (&FxHashSet<Monomial>, PhaseCoeff)) {
        if poly.is_empty() || phase.is_zero() { return; }

        if poly.len()>7 && phase_research("LIFT"){
            if let Some(result)=mul_parity(&[(vec![],phase.clone())],poly){
                for (m,c) in result{self.add_term(m,c)}
                return
            }
        }
        let max_order = phase_xor_max_order(&phase);
        let arith_poly = expand_xor_to_arithmetic(poly, max_order);

        for (term, coeff) in arith_poly {
            let final_coeff = phase.clone() * coeff;
            self.add_term(term, final_coeff); 
        }
    }
}

impl AddAssign<(Monomial, PhaseCoeff)> for PhasePolynomial {
    fn add_assign(&mut self, (mono, coeff): (Monomial, PhaseCoeff)) {
        self.add_term(mono, coeff); 
    }
}
fn generate_combinations_dfs(
    repl: &[&Monomial],
    k: usize,
    start_idx: usize,
    current_mono: &Monomial,
    coeff: i64,
    arith_r: &mut FxHashMap<Monomial, i64>,
) {
    if k == 0 {
        *arith_r.entry(current_mono.clone()).or_insert(0) += coeff;
        return;
    }
    for i in start_idx..=(repl.len() - k) {
        let next_mono = crate::pathsum::mul_monomials(current_mono, repl[i]);
        generate_combinations_dfs(repl, k - 1, i + 1, &next_mono, coeff, arith_r);
    }
}

pub fn expand_xor_to_arithmetic(
    xor_terms: &FxHashSet<Monomial>,
    max_order: usize,
) -> FxHashMap<Monomial, i64> {
    let mut arith_poly = FxHashMap::default();
    if xor_terms.is_empty() {
        return arith_poly;
    }

    let repl_vec: Vec<&Monomial> = xor_terms.iter().collect();
    let n = repl_vec.len();
    
    let max_k = std::cmp::min(max_order, n);

    let mut current_coeff = 1_i64;
    for k in 1..=max_k {
        generate_combinations_dfs(&repl_vec, k, 0, &vec![], current_coeff, &mut arith_poly);
        current_coeff *= -2; 
    }

    arith_poly
}
#[cfg(test)]
mod substitution_tests {
    use super::*;
    use crate::rational::{Angle, FreeRational, Rational};

    // Unoptimized algorithm preserved as a test-only semantic oracle.
    fn legacy_substitute(
        poly: &mut PhasePolynomial,
        target: u32,
        substitution: &FxHashSet<Monomial>,
    ) {
        let mut removals = Vec::new();
        let mut additions: Vec<(FxHashSet<Monomial>, PhaseCoeff)> = Vec::new();
        for (monomial, coeff) in &poly.terms {
            if monomial.contains(&target) {
                removals.push(monomial.clone());
                let mut rest = monomial.clone();
                rest.retain(|&id| id != target);
                let mut rest_poly = FxHashSet::default();
                rest_poly.insert(rest);
                additions.push((
                    crate::pathsum::mul_boolean_polys(&rest_poly, substitution),
                    coeff.clone(),
                ));
            }
        }
        for monomial in removals {
            poly.terms.remove(&monomial);
        }
        for (product, coeff) in additions {
            *poly += (&product, coeff);
        }
    }

    fn source_polynomial() -> PhasePolynomial {
        let mut poly = PhasePolynomial::new();
        poly.add_term(vec![0], PhaseCoeff::HALF);
        poly.add_term(
            vec![0, 1],
            Angle::from_qasm_str("0.12345678901234567890123456789")
                .expect("exact decimal").to_phase_coeff(),
        );
        poly.add_term(
            vec![0, 2],
            PhaseCoeff::new_symbolic(17, FreeRational::new(2, 3)),
        );
        poly.add_term(vec![0, 1, 2], PhaseCoeff::QUARTER);
        poly.add_term(vec![1], PhaseCoeff::THREE_QUARTERS);
        poly.add_term(vec![2], PhaseCoeff::new_constant(Rational::new(1, 8)));
        poly
    }

    #[test]
    fn substituted_polynomials_match_original_for_zero_singleton_and_xor() {
        let substitutions: Vec<Vec<Monomial>> = vec![
            vec![],                      // x <- 0
            vec![vec![]],                 // x <- 1
            vec![vec![2]],                // x <- z (collisions)
            vec![vec![1, 2]],             // x <- yz (overlap)
            vec![vec![], vec![1]],        // x <- 1 XOR y
            vec![vec![1], vec![2]],       // x <- y XOR z
            vec![vec![1], vec![1, 2]],    // x <- y XOR yz
            vec![vec![], vec![1], vec![2]],
        ];
        for target in [0, 1, 2, 3] {
            for terms in &substitutions {
                let substitution: FxHashSet<Monomial> =
                    terms.iter().cloned().collect();
                let mut expected = source_polynomial();
                let mut candidate = expected.clone();
                legacy_substitute(&mut expected, target, &substitution);
                candidate.substitute_var_with_poly(target, &substitution);
                assert_eq!(
                    candidate.terms, expected.terms,
                    "target={target}, substitution={terms:?}",
                );
            }
        }
    }

    #[test]
    fn shared_xor_expansion_matches_legacy_for_exact_and_symbolic_phases() {
        // Multiple source terms force the shared-expansion path.  The
        // substitutions include collisions under AND, an empty monomial,
        // and three-plus XOR terms.  Coefficients cover all truncation
        // orders, exact decimal radians, and free phase symbols.
        let substitutions: Vec<Vec<Monomial>> = vec![
            vec![vec![], vec![1], vec![2]],
            vec![vec![1], vec![2], vec![3]],
            vec![vec![1], vec![1, 2], vec![2, 3], vec![3]],
            vec![vec![], vec![1], vec![2], vec![3], vec![1, 3]],
            vec![vec![1], vec![1, 2], vec![2, 3], vec![1, 3], vec![3]],
        ];
        for target in [0, 1, 2, 3] {
            for terms in &substitutions {
                let replacement: FxHashSet<Monomial> =
                    terms.iter().cloned().collect();
                let mut expected = source_polynomial();
                // Vary the number of affected terms and force term merges
                // across both the original and replacement variables.
                expected.add_term(vec![target, 4],
                    PhaseCoeff::new_constant(Rational::new(1, 16)));
                expected.add_term(vec![target, 5],
                    PhaseCoeff::new_constant(Rational::new(1, 3)));
                expected.add_term(vec![target, 1, 6],
                    Angle::from_qasm_str("0.00000000000000000000000012345")
                        .expect("exact decimal").to_phase_coeff());
                expected.add_term(vec![target, 2, 7],
                    PhaseCoeff::new_symbolic(19, FreeRational::new(5, 7)));
                let mut candidate = expected.clone();
                legacy_substitute(&mut expected, target, &replacement);
                candidate.substitute_var_with_poly(target, &replacement);
                assert_eq!(candidate.terms, expected.terms,
                    "target={target}, replacement={terms:?}");
            }
        }
    }

    #[test]
    fn parity_first_gate_avoids_expensive_exact_radians() {
        let exact = Angle::from_qasm_str("0.12345678901234567890123456789")
            .expect("exact QASM decimal").to_phase_coeff();
        let symbolic = PhaseCoeff::new_symbolic(17, FreeRational::HALF);
        let clifford = PhaseCoeff::HALF;

        let cheap = vec![(vec![1], clifford.clone()), (vec![2], symbolic.clone())];
        assert!(should_share_xor_expansion(&cheap, 5));
        assert!(!should_share_xor_expansion(&cheap, 13));
        assert!(!should_share_xor_expansion(&cheap[..1], 5));

        let exact_only = vec![(vec![1], exact.clone()), (vec![2], exact.clone())];
        let mixed = vec![(vec![1], clifford), (vec![2], exact), (vec![3], symbolic)];
        assert!(!should_share_xor_expansion(&exact_only, 5));
        assert!(!should_share_xor_expansion(&mixed, 5));
    }

    #[test]
    fn parity_first_monomial_product_matches_boolean_ring_with_collisions() {
        let substitutions: Vec<Vec<Monomial>> = vec![
            vec![vec![1], vec![2], vec![1, 2]],
            vec![vec![], vec![1], vec![2], vec![1, 2]],
            vec![vec![1], vec![1, 3], vec![2, 3], vec![3], vec![1, 2, 3]],
        ];
        for terms in substitutions {
            let sub_poly: FxHashSet<Monomial> = terms.into_iter().collect();
            for rest in [vec![], vec![1], vec![1, 3], vec![2, 3], vec![1, 2, 3]] {
                let direct = boolean_monomial_xor_product(&rest, &sub_poly);
                let singleton: FxHashSet<Monomial> = [rest.clone()].into_iter().collect();
                let reference = crate::pathsum::mul_boolean_polys(&singleton, &sub_poly);
                assert_eq!(direct, reference, "rest={rest:?}");
            }
        }
    }

    #[test]
    fn singleton_substitution_merges_only_after_all_sources_are_removed() {
        let mut poly = PhasePolynomial::new();
        poly.add_term(vec![0], PhaseCoeff::HALF);
        poly.add_term(vec![0, 2], PhaseCoeff::HALF);
        poly.add_term(vec![2], PhaseCoeff::QUARTER);
        let substitution: FxHashSet<Monomial> = [vec![2]].into_iter().collect();
        poly.substitute_var_with_poly(0, &substitution);
        assert_eq!(poly.terms.len(), 1);
        assert_eq!(poly.terms.get(&vec![2]), Some(&PhaseCoeff::QUARTER));
    }

    #[test]
    fn xor_product_cancels_duplicate_boolean_monomials() {
        let mut poly = PhasePolynomial::new();
        poly.add_term(vec![0, 2], PhaseCoeff::HALF);
        let substitution: FxHashSet<Monomial> =
            [vec![1], vec![1, 2]].into_iter().collect();
        // (z AND y) XOR (z AND y AND z) = 0 in Boolean algebra.
        poly.substitute_var_with_poly(0, &substitution);
        assert!(poly.terms.is_empty());
    }
}

// Keep the standalone PhasePolynomial API/layout unchanged. The research method
// must be requested explicitly.
#[inline]
fn phase_research(arm: &str) -> bool {
    cfg!(all(feature = "research-factored-e2e", not(target_arch = "wasm32")))
        && std::env::var_os(arm).is_some()
        && phase_mode_enabled(std::env::var_os("QUPRS_RESEARCH_PHASE_MODE").as_deref(), || {
            std::env::var("QUPRS_RESEARCH_PHASE_MUL").as_deref() == Ok("1")
                && std::env::var("QUPRS_RESEARCH_ENCODER").as_deref() == Ok("factored")
        })
}

#[inline]
fn phase_mode_enabled(mode: Option<&std::ffi::OsStr>, legacy: impl FnOnce() -> bool) -> bool {
    match mode {
        // Explicit selection never reads the encoder setting.
        Some(mode) => mode == "on",
        None => legacy(),
    }
}

#[cfg(test)]
#[test]
fn explicit_phase_mode_bypasses_legacy_encoder_gate() {
    use std::ffi::OsStr;
    for (mode, expected) in [("on", true), ("off", false), ("typo", false)] {
        assert_eq!(
            phase_mode_enabled(Some(OsStr::new(mode)), || panic!("legacy read")),
            expected
        );
    }
    assert!(phase_mode_enabled(None, || true));
    assert!(!phase_mode_enabled(None, || false));
}

// Multiply an entire phase by a Boolean parity without expanding each
// product independently. Work in the idempotent monomial ring.
type Grid = (i64,i128);
fn mul_parity(src:&[(Monomial,PhaseCoeff)],g:&FxHashSet<Monomial>)->Option<Vec<(Monomial,PhaseCoeff)>>{
    use num_integer::Integer;
    use num_traits::ToPrimitive;
    use crate::rational::Rational;
    if src.is_empty() || g.is_empty(){return Some(vec![])}
    let mut vars=FxHashSet::default();
    let mut d=1i128;let mut turn=1i64;
    for (m,c) in src{
        if !c.symbols.is_empty() || c.constant.denom<=0{return None}
        turn=turn.checked_div(turn.gcd(&c.constant.denom))?.checked_mul(c.constant.denom)?;
        if turn>1<<30{return None}
        if let Some(q)=&c.radians{
            let k=q.denom().to_i128()?;
            d=(d/d.gcd(&k)).checked_mul(k)?;
        }
        vars.extend(m.iter().copied());
    }
    for m in g{vars.extend(m.iter().copied())}
    if vars.len()>128{return None}
    let mut ids=vars.into_iter().collect::<Vec<_>>();ids.sort_unstable();
    let ix:FxHashMap<_,_>=ids.iter().enumerate().map(|(i,&x)|(x,1u128<<i)).collect();
    let mask=|m:&Monomial|m.iter().fold(0u128,|a,x|a|ix[x]);
    let mut base=Vec::with_capacity(src.len());
    for (m,c) in src{
        let a=c.constant.numer.checked_mul(turn/c.constant.denom)?;
        let b=if let Some(q)=&c.radians{
            q.numer().to_i128()?.checked_mul(d/q.denom().to_i128()?)?
        }else{0};
        base.push((mask(m),(a,b)));
    }
    let mut parity=g.iter().map(mask).collect::<Vec<_>>();parity.sort_unstable();
    let mut q=FxHashMap::<u128,Grid>::default();
    let mut buf=Vec::new();let mut work=0usize;
    for z in parity{
        work+=base.len()+q.len();if work>8_000_000{return None}
        buf.clear();buf.extend(q.iter().map(|(&m,&c)|(m,c)));
        for (rows,k) in [(&base,1i64),(&buf,-2)]{
            for &(m,(a,b)) in rows {
                let key=m|z;
                let entry=q.entry(key).or_default();
                entry.0=(entry.0+k*a).rem_euclid(turn);
                entry.1=entry.1.checked_add(b.checked_mul(k as i128)?)?;
                if *entry==(0,0){q.remove(&key);}
            }
        }
        if q.len()>500_000{return None}
    }
    let mut cache=FxHashMap::default();
    let mut out=Vec::with_capacity(q.len());
    for (mut m,(a,b)) in q{
        let mut row=Vec::with_capacity(m.count_ones() as usize);
        while m!=0{row.push(ids[m.trailing_zeros() as usize]);m&=m-1;}
        let c=cache.entry((a,b)).or_insert_with(||{
            let mut c=PhaseCoeff::new_constant(Rational::new(a,turn));
            if b!=0 {c.radians=Some(num_rational::BigRational::new(b.into(),d.into()));}
            c
        });
        out.push((row,c.clone()));
    }
    if phase_research("FUSE_PROFILE"){
        eprintln!("MUL input={} g={} output={} classes={} work={}",src.len(),g.len(),out.len(),cache.len(),work);
    }
    Some(out)
}

#[cfg(test)]
mod parity_validation {
    use super::*;
    use crate::rational::Rational;
    use num_rational::BigRational;

    fn mono(m:u32)->Monomial{(0..6).filter(|i| m>>i&1!=0).collect()}
    fn sat(m:&Monomial,x:u32)->bool{m.iter().all(|i|x>>i&1==1)}
    fn eval(p:&[(Monomial,PhaseCoeff)],x:u32)->(Rational,BigRational){
        let mut turn=Rational::ZERO;
        let mut rad=BigRational::from_integer(0.into());
        for (m,c) in p{
            if sat(m,x){
                turn+=c.constant;
                if let Some(r)=&c.radians{rad+=r;}
            }
        }
        (turn,rad)
    }
    #[test]
    fn exhaustive_mixed() {
        let mut seed=277u32;
        let mut rand=||{seed=seed.wrapping_mul(1664525).wrapping_add(1013904223);seed>>12};
        for h in 0..64{
            let g=(0..h%17).map(|_| mono(rand()%64)).collect::<FxHashSet<_>>();
            let src=(0..21).map(|_| {
                let mut c=PhaseCoeff::new_constant(Rational::new(rand() as i64,1<<(rand()%7)));
                c.radians=Some(BigRational::new(((rand()%99) as i64-49).into(),(1+rand()%11).into()));
                (mono(rand()%64),c)
            }).collect::<Vec<_>>();
            let got=mul_parity(&src,&g).unwrap();
            for x in 0..64{
                let on=g.iter().filter(|m|sat(m,x)).count()%2==1;
                assert_eq!(eval(&got,x),eval(if on{&src}else{&[]},x));
            }
        }
    }
    #[test]
    fn safe_declines() {
        let mut c=PhaseCoeff::new_constant(Rational::HALF);
        let g=[vec![0],vec![1]].into_iter().collect();
        assert!(mul_parity(&[((0..129).collect(),c.clone())],&g).is_none());
        c.radians=Some(BigRational::from_integer(i128::MAX.into()));
        assert!(mul_parity(&[(vec![],c)],&g).is_none());
        let c=PhaseCoeff::new_constant(Rational::new(1,(1<<30)+1));
        assert!(mul_parity(&[(vec![],c)],&g).is_none());
    }
}
