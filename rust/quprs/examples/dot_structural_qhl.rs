// Opt-in research example: exact zero/nonzero output-support query under independent gate deletions.
use num_rational::BigRational as Q;
use num_traits::Zero;
use quprs::{PathSum,ir::QuantumOp,qasm::parse_qasm_str};
use std::collections::BTreeMap;
type Z8=[i64;4];
fn q(n:i64,d:i64)->Q{Q::new(n.into(),d.into())}
fn add(a:&mut Z8,b:Z8) {for i in 0..4{a[i]+=b[i];}}
fn mul(a:Z8,b:Z8)->Z8{
    let mut c=[0;4];
    for i in 0..4{for j in 0..4{let k=i+j; c[k%4]+=if k<4{a[i]*b[j]}else{-a[i]*b[j]};}}c
}
fn conj(a:Z8)->Z8{[a[0],-a[3],-a[2],-a[1]]}
fn norm2(a:Z8)->Option<i64>{
    let [r,b,i,d]=a;
    if r*(b-d)+i*(b+d)!=0{return None}
    Some(r*r+b*b+i*i+d*d)
}
fn mask(m:&[u32])->Option<u64>{m.iter().try_fold(0u64,|a,&v|Some(a|1u64.checked_shl(v)?))}
fn phase(c:&quprs::PhaseCoeff)->Option<i64>{
    let d=c.constant.denom;
    if c.radians.is_some()||!c.symbols.is_empty()||d<=0||8%d!=0{return None}
    Some(c.constant.numer.checked_mul(8/d)?.rem_euclid(8))
}
// Contract: authenticated, unreduced circuit-generated PathSum only, no
// parameter/radian phases, contiguous path IDs, fixed computational input,
// bounded h and full output support. Other callers must return UNKNOWN.
fn column(ps:&PathSum, input:u64, budget:&mut Budget)->Option<(usize,BTreeMap<u64,Z8>)>{
    let n=ps.v.num_qubits;
    let h=(ps.v.next_id as usize).checked_sub(n)?;
    if n>20||h>14||n+h>63||input>=(1u64<<n)||ps.rr_approximate||
      !ps.v.continuous_vars.is_empty()||ps.f.functions.len()!=n||
      ps.v.path_vars.len()!=n+h||(0..ps.v.next_id).any(|i|!ps.v.path_vars.contains(&i)){return None}
    budget.charge(h)?;
    let f=ps.f.functions.iter().map(|p|p.iter().map(|m|mask(m)).collect::<Option<Vec<_>>>()).collect::<Option<Vec<_>>>()?;
    let p=ps.p.terms.iter().map(|(m,c)|Some((mask(m)?,phase(c)?))).collect::<Option<Vec<_>>>()?;
    if f.iter().flatten().any(|&m|m>> (n+h)!=0)||p.iter().any(|&(m,_)|m>>(n+h)!=0){return None}
    let mut out=BTreeMap::new();
    for x in 0..1u64<<h{
        let z=input|(x<<n);
        let y=f.iter().enumerate().fold(0,|y,(j,v)|y|(((v.iter().filter(|&&m|m&z==m).count()%2) as u64)<<j));
        let k=p.iter().filter(|&&(m,_)|m&z==m).map(|&(_,c)|c).sum::<i64>().rem_euclid(8) as usize;
        let mut v=[0;4];v[k%4]=if k<4{1}else{-1};
        add(out.entry(y).or_insert([0;4]),v);
    }
    out.retain(|_,v|v!=&[0;4]);
    // Rational norm scope only, exact normalization.
    let norm=out.values().try_fold(0i64,|s,&v|s.checked_add(norm2(v)?))?;
    if norm!=1i64<<h{return None}
    Some((h,out))
}
fn build(g:&[QuantumOp],n:usize)->Option<PathSum>{
    // Bound source lowering as well as later column extraction. H creates one path bit.
    if g.iter().filter(|op|matches!(op,QuantumOp::H(_))).count()>14{return None}
    let mut p=PathSum::new(n);p.set_auto_reduce(false);
    for op in g{
        op.apply(&mut p,false);
        if p.f.functions.iter().any(|f|f.iter().count()>256)||p.p.terms.len()>4096{return None}
    }
    Some(p)
}
fn push_row(echelon:&mut Vec<(usize,Vec<Q>)>,x:&[i64])->bool{
    let mut y=x.iter().map(|&v|q(v,1)).collect::<Vec<_>>();
    for (pivot,row) in echelon.iter(){let a=y[*pivot].clone();if a.is_zero(){continue}
        for j in *pivot..y.len(){if !row[j].is_zero(){y[j]-=a.clone()*row[j].clone();}}
    }
    if let Some(p)=y.iter().position(|v|!v.is_zero()){
        let z=y[p].clone();for j in p..y.len(){y[j]/=z.clone()}
        echelon.push((p,y));true
    }else{false}
}
const MODULUS:i64=65537;
fn mod_pow(mut a:i64,mut n:i64)->i64{
    let mut z=1;while n>0{if n&1!=0{z=z*a%MODULUS}a=a*a%MODULUS;n>>=1;}z
}
fn push_mod(rows:&mut Vec<(usize,Vec<i64>)>,x:&[i64])->bool{
    // 16^4=-1 mod 65537, so evaluation is a ring homomorphism.
    let mut y=x.chunks_exact(4).map(|a|a.iter().zip([1,16,256,4096]).map(|(&u,v)|u.rem_euclid(MODULUS)*v).sum::<i64>()%MODULUS).collect::<Vec<_>>();
    for (p,row) in rows.iter(){let a=y[*p];if a==0{continue}for j in *p..y.len(){y[j]=(y[j]-a*row[j]).rem_euclid(MODULUS)}}
    if let Some(p)=y.iter().position(|&u|u!=0){let inv=mod_pow(y[p],MODULUS-2);for j in p..y.len(){y[j]=y[j]*inv%MODULUS}rows.push((p,y));true}else{false}
}
fn push_closed(rows:&mut Vec<(usize,Vec<Q>)>,x:&[i64])->bool{
    if !push_row(rows,x){return false}
    let mut rotated=x.to_vec();for _ in 1..4{for a in rotated.chunks_exact_mut(4){let v=[-a[3],a[0],a[1],a[2]];a.copy_from_slice(&v);}assert!(push_row(rows,&rotated));}true
}
fn basis(v:Vec<Vec<i64>>)->Vec<Vec<i64>>{
    // Modular rank increase proves exact K independence only while rank
    // equals the number of accepted original vectors. Dependence is never
    // a modular certificate. A rank drop switches the stage to exact-only.
    let mut b:Vec<Vec<i64>>=Vec::new();let mut screen=Some(Vec::new());let mut exact=Vec::new();let mut loaded=0;
    for x in v{
        if screen.as_mut().is_some_and(|r|push_mod(r,&x)){b.push(x);continue}
        while loaded<b.len(){assert!(push_closed(&mut exact,&b[loaded]));loaded+=1;}
        if push_closed(&mut exact,&x){b.push(x);loaded+=1;screen=None;}
    }b
}
#[cfg(test)]
mod modular_screen_controls{
    use super::*;
    #[test]
    fn rank_drop_must_disable_modular_acceptance(){
        let a=vec![1,0,0,0,0,0,0,0];let b=vec![1,0,0,0,MODULUS,0,0,0];let c=vec![0,0,0,0,1,0,0,0];
        let mut r=Vec::new();assert!(push_mod(&mut r,&a));assert!(!push_mod(&mut r,&b));assert!(push_mod(&mut r,&c));
        // b is independent over K; c is dependent on a,b even though it
        // looks independent of the deficient modular span. Keep a,b only.
        assert_eq!(basis(vec![a.clone(),b.clone(),c]),vec![a,b]);
    }
    #[test]
    fn cyclotomic_rotation_is_exactly_dependent(){
        let a=vec![1,0,0,0,2,0,0,0];let ax=vec![0,1,0,0,0,2,0,0];let b=vec![0,0,0,0,1,0,0,0];
        assert_eq!(basis(vec![a.clone(),ax,b.clone()]),vec![a,b]);
    }
}
type Key=(u64,u32,usize);
fn one_hot(p:&PathSum,x:usize,budget:&mut Budget)->Option<usize>{
    let (h,c)=column(p,x as u64,budget)?;if h%2!=0||c.len()!=1{return None}
    let (&y,&v)=c.iter().next()?;if v!=[1i64<<(h/2),0,0,0]{return None}Some(y as usize)
}
fn sparse_stages(ops:&[QuantumOp],n:usize,labels:&[usize])->Option<Vec<(PathSum,PathSum)>>{
    if n>5||labels.is_empty()||labels.len()>12||labels.windows(2).any(|w|w[0]>=w[1])||labels.last()? >= &ops.len(){return None}
    let mut stages=Vec::new();let mut start=0;
    for (i,&j) in labels.iter().enumerate(){
        let end=if i+1==labels.len(){ops.len()}else{j+1};
        let a=build(&ops[start..end],n)?;let b=ops[start..end].iter().enumerate().filter(|(q,_)|start+q!=j).map(|(_,g)|g.clone()).collect::<Vec<_>>();
        stages.push((a,build(&b,n)?));start=end;
    }Some(stages)
}
fn min_onehot(stages:&[(PathSum,PathSum)],prices:&[u64],initial:usize,fail:impl Fn(usize)->bool,budget:&mut Budget)->Option<(Option<Key>,usize,usize,usize)>{
    if stages.len()!=prices.len()||stages.len()>12{return None}
    let mut b=BTreeMap::from([(initial,(0u64,0u32,0usize))]);let mut visited=0;let mut peak=1;
    for (i,(a,alt)) in stages.iter().enumerate(){
        let mut next=BTreeMap::<usize,Key>::new();
        for (&x,&key) in &b{for (del,p) in [(false,a),(true,alt)]{
            let y=one_hot(p,x,budget)?;visited+=1;
            let cand=if del{(key.0.checked_add(prices[i])?,key.1+1,key.2|(1<<i))}else{key};
            next.entry(y).and_modify(|k|*k=(*k).min(cand)).or_insert(cand);
        }}peak=peak.max(b.len()+next.len());b=next;
    }
    let found=b.iter().filter(|&(x,_)|fail(*x)).map(|(_,v)|*v).min();
    Some((found,visited,peak,b.len()))
}
fn column_ring(ps:&PathSum, input:u64,budget:&mut Budget)->Option<(usize,BTreeMap<u64,Z8>)>{
    let n=ps.v.num_qubits;
    let h=(ps.v.next_id as usize).checked_sub(n)?;
    if n>20||h>14||n+h>63||input>=(1u64<<n)||ps.rr_approximate||
      !ps.v.continuous_vars.is_empty()||ps.f.functions.len()!=n||
      ps.v.path_vars.len()!=n+h||(0..ps.v.next_id).any(|i|!ps.v.path_vars.contains(&i)){return None}
    budget.charge(h)?;
    let f=ps.f.functions.iter().map(|p|p.iter().map(|m|mask(m)).collect::<Option<Vec<_>>>()).collect::<Option<Vec<_>>>()?;
    let p=ps.p.terms.iter().map(|(m,c)|Some((mask(m)?,phase(c)?))).collect::<Option<Vec<_>>>()?;
    if f.iter().flatten().any(|&m|m>> (n+h)!=0)||p.iter().any(|&(m,_)|m>>(n+h)!=0){return None}
    let mut out=BTreeMap::new();
    for x in 0..1u64<<h{
        let z=input|(x<<n);
        let y=f.iter().enumerate().fold(0,|y,(j,v)|y|(((v.iter().filter(|&&m|m&z==m).count()%2) as u64)<<j));
        let k=p.iter().filter(|&&(m,_)|m&z==m).map(|&(_,c)|c).sum::<i64>().rem_euclid(8) as usize;
        let mut v=[0;4];v[k%4]=if k<4{1}else{-1};
        add(out.entry(y).or_insert([0;4]),v);
    }
    out.retain(|_,v|v!=&[0;4]);
    // Sum exact cyclotomic norm, not each output norm separately.
    let mut norm=[0;4];for &v in out.values(){add(&mut norm,mul(conj(v),v));}
    if norm!=[1i64<<h,0,0,0]{return None}
    Some((h,out))
}

// Each exact circuit stage is represented by a common nonzero scalar times
// its integer cyclotomic column map. Only zero/nonzero queries are admitted.
// Cumulative h bound controls i64 integer magnitude. Cyclotomic field-span dominance retains cheaper original witnesses.
fn apply_ring(p:&PathSum,v:&[i64],visits:&mut usize,budget:&mut Budget)->Option<Vec<i64>>{
    let n=p.v.num_qubits;let d=1usize<<n;if n>5||v.len()!=4*d{return None}
    let mut out=vec![[0;4];d];
    for (x,a) in v.chunks_exact(4).enumerate(){let a:Z8=a.try_into().ok()?;if a==[0;4]{continue}
        let (_,cols)=column_ring(p,x as u64,budget)?;*visits+=1;
        for (y,b) in cols{add(&mut out[y as usize],mul(a,b));}
    }Some(out.into_iter().flatten().collect())
}
fn min_ring(stages:&[(PathSum,PathSum)],prices:&[u64],initial:usize,query:impl Fn(usize)->bool,budget:&mut Budget)->Option<(Option<Key>,usize,usize,usize,usize)>{
    if stages.is_empty()||stages.len()!=prices.len()||stages.len()>12{return None}
    let n=stages[0].0.v.num_qubits;if n>5||initial>=1usize<<n{return None}
    let total_h=stages.iter().try_fold(0usize,|sum,(a,b)|{
        if a.v.num_qubits!=n||b.v.num_qubits!=n{return None}
        Some(sum.checked_add(((a.v.next_id as usize).checked_sub(n)?).max((b.v.next_id as usize).checked_sub(n)?))?)
    })?;if total_h>24{return None}
    let mut v=vec![0i64;4*(1usize<<n)];v[4*initial]=1;
    let mut live=vec![(v,(0u64,0u32,0usize))];let mut visits=0;let mut peak=1;let mut peak_support=1;let mut expanded=0;
    for (i,(a,b)) in stages.iter().enumerate(){
        let mut candidate=BTreeMap::<Vec<i64>,Key>::new();
        for (v,key) in &live{for (del,p) in [(false,a),(true,b)]{
            let w=apply_ring(p,v,&mut visits,budget)?;expanded+=1;peak_support=peak_support.max(w.chunks_exact(4).filter(|a|a.iter().any(|&x|x!=0)).count());
            let nxt=if del{(key.0.checked_add(prices[i])?,key.1+1,key.2|(1<<i))}else{*key};
            candidate.entry(w).and_modify(|k|*k=(*k).min(nxt)).or_insert(nxt);
        }}
        let mut ordered=candidate.iter().map(|(v,k)|(*k,v.clone())).collect::<Vec<_>>();ordered.sort();
        let retained=basis(ordered.into_iter().map(|(_,v)|v).collect());peak=peak.max(live.len()+retained.len());
        live=retained.into_iter().map(|v|{let k=candidate[&v];(v,k)}).collect();
    }
    let min=live.iter().filter(|(v,_)|v.chunks_exact(4).enumerate().any(|(y,a)|query(y)&&a.iter().any(|&x|x!=0))).map(|(_,k)|*k).min();
    Some((min,visits,peak,peak_support,expanded))
}

// Budget is shared across both exact routes; refused work is not free.
struct Budget { columns: usize, assignments: usize, max_assignments: usize }
impl Budget {
    fn charge(&mut self,h:usize)->Option<()> {
        let next=self.assignments.checked_add(1usize.checked_shl(h as u32)?)?;
        if self.columns>=4096 || next>self.max_assignments {return None}
        self.columns+=1;self.assignments=next;Some(())
    }
}
#[derive(Debug,PartialEq,Eq)]
enum Verdict { Refuted(Key), Proved, Unknown(&'static str) }
#[derive(Debug)]
struct ResultRow { verdict:Verdict, columns:usize, assignments:usize, route:&'static str }
fn primitive(op:&QuantumOp,n:usize)->bool {
    use QuantumOp::*;
    match op {
        H(q)|X(q)|Y(q)|Z(q)|S(q)|SDG(q)|T(q)|TDG(q)=>*q<n,
        CX(a,b)|CZ(a,b)|SWAP(a,b)=>*a<n&&*b<n&&a!=b,
        CCX(a,b,c)=>*a<n&&*b<n&&*c<n&&a!=b&&a!=c&&b!=c,
        _=>false,
    }
}
// Caller supplies the exact source digest, unique zero-based IR deletion labels,
// nonnegative integral costs and an explicit set of bad computational outputs.
// PROVED applies only to this fixed input/query/deletion family; UNKNOWN is not SAFE.
fn minimum_failure(source:&str,expected_sha:&str,labels:&[usize],prices:&[u64],initial:usize,bad:u32,max_assignments:usize)->ResultRow {
    use sha2::{Digest,Sha256};
    let mut b=Budget {columns:0,assignments:0,max_assignments};
    let unknown=|why|ResultRow{verdict:Verdict::Unknown(why),columns:0,assignments:0,route:"none"};
    if source.len()>65536 || format!("{:x}",Sha256::digest(source.as_bytes()))!=expected_sha {return unknown("source digest/size")}
    let Ok((ops,n))=parse_qasm_str(source) else {return unknown("source parser")};
    if n==0||n>5||ops.len()>256||ops.iter().filter(|op|matches!(op,QuantumOp::H(_))).count()>24||initial>=1usize<<n||bad==0||((bad as u64)>>(1usize<<n))!=0||max_assignments==0||max_assignments>1_000_000||!ops.iter().all(|op|primitive(op,n)) {return unknown("query/gate/budget domain")}
    if prices.len()!=labels.len()||prices.iter().try_fold(0u64,|s,&v|s.checked_add(v)).is_none() {return unknown("label costs")}
    let Some(stages)=sparse_stages(&ops,n,labels) else {return unknown("invalid labels or stage cap")};
    let query=|x:usize|bad&(1u32<<x)!=0;
    let (answer,route)=match min_onehot(&stages,prices,initial,query,&mut b){
        Some(r)=>(Some(r.0),"one-hot"),
        None=>(min_ring(&stages,prices,initial,query,&mut b).map(|r|r.0),"coherent"),
    };
    let verdict=match answer {Some(Some(k))=>Verdict::Refuted(k),Some(None)=>Verdict::Proved,None=>Verdict::Unknown("unsupported exact stage or work budget")};
    ResultRow{verdict,columns:b.columns,assignments:b.assignments,route}
}
fn main(){
    let args=std::env::args().skip(1).collect::<Vec<_>>();
    if args.len()!=6 {eprintln!("Usage: dot_structural_qhl SOURCE SHA256 INITIAL BAD_OUTPUTS_CSV INDEX:COST_CSV MAX_ASSIGNMENTS");std::process::exit(2)}
    use std::io::Read;
    let read=std::fs::File::open(&args[0]).and_then(|f|{let mut text=String::new();f.take(65537).read_to_string(&mut text)?;Ok(text)});
    let initial=args[2].parse::<usize>();
    let bad=args[3].split(',').try_fold(0u32,|b,x|Some(b|1u32.checked_shl(x.parse::<u32>().ok()?)?));
    let labels=args[4].split(',').map(|x|{let (i,c)=x.split_once(':')?;Some((i.parse::<usize>().ok()?,c.parse::<u64>().ok()?))}).collect::<Option<Vec<_>>>();
    let cap=args[5].parse::<usize>();
    if let (Ok(source),Ok(initial),Some(bad),Some(labels),Ok(cap))=(read,initial,bad,labels,cap){
        let (ids,prices):(Vec<_>,Vec<_>)=labels.into_iter().unzip();
        let row=minimum_failure(&source,&args[1],&ids,&prices,initial,bad,cap);
        println!("{:?} columns={} path_assignments={} route={}",row.verdict,row.columns,row.assignments,row.route);
    }else{println!("Unknown(\"invalid input\")");std::process::exit(2)}
}
