// Research-only fixed-column witness; no solver, RR or public API changes.
use num_bigint::BigInt;
use num_rational::BigRational as Q;
use num_traits::{One, Zero};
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
fn column(ps:&PathSum, input:u64)->Option<(usize,BTreeMap<u64,Z8>)>{
    let n=ps.v.num_qubits;
    let h=(ps.v.next_id as usize).checked_sub(n)?;
    if n>20||h>14||n+h>63||input>=(1u64<<n)||ps.rr_approximate||
      !ps.v.continuous_vars.is_empty()||ps.f.functions.len()!=n||
      ps.v.path_vars.len()!=n+h||(0..ps.v.next_id).any(|i|!ps.v.path_vars.contains(&i)){return None}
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
fn build(g:&[QuantumOp],n:usize)->PathSum{
    let mut p=PathSum::new(n);p.set_auto_reduce(false);
    for op in g{op.apply(&mut p,false);}
    p
}
fn overlap_sq(a:&(usize,BTreeMap<u64,Z8>),b:&(usize,BTreeMap<u64,Z8>))->Option<Q>{
    let mut z=[0;4];for (&i,&v) in &a.1{if let Some(&w)=b.1.get(&i){add(&mut z,mul(conj(v),w));}}
    Some(q(norm2(z)?,1i64<<(a.0+b.0)))
}
// Unitarity is an external premise: source-authenticated U,V, same dimension,
// fixed basis column; p=1-|<Ux,Vx>|². With r=sqrt(1-p), |tr(U†V)|≤N−2+2r.
// For p=1 use sharp 2/N; otherwise sqrt concavity gives safe p/N.
// No EQ result, no claim if p=0, malformed or not strictly above eps².
fn lower_d2(p:&Q,n:usize)->Option<Q>{
    if n==0||n>20||p<=&Q::zero()||p>&Q::one(){return None}
    let dimension=Q::from_integer(BigInt::from(1u64<<n));
    let delta=if p==&Q::one(){q(2,1)/dimension}else{p/dimension};
    Some(q(2,1)*&delta-&delta*&delta)
}
#[test]
#[ignore = "opt-in bounded research witness; inputs supplied by Q71_SOURCE_DIR"]
fn authentic_mod5_source_bound_and_negative(){
    let dir=std::path::PathBuf::from(std::env::var("Q71_SOURCE_DIR").unwrap());
    let orig=std::fs::read_to_string(dir.join("mod5_4.qasm")).unwrap();
    let other=std::fs::read_to_string(dir.join("mod5_4_decomposed.qasm")).unwrap();
    let (ops,n)=parse_qasm_str(&orig).unwrap();let (decomp,m)=parse_qasm_str(&other).unwrap();
    assert_eq!((n,m),(5,5));
    let mut altered=ops.clone();
    let j=altered.iter().position(|g| matches!(g,QuantumOp::CX(3,4))).unwrap();
    altered.remove(j);
    let p=[build(&ops,n),build(&decomp,n),build(&altered,n)];
    let begin=std::time::Instant::now();
    for input in [0u64,8]{
       let a=column(&p[0],input).unwrap();let b=column(&p[1],input).unwrap();let c=column(&p[2],input).unwrap();
       let s=overlap_sq(&a,&b).unwrap();assert_eq!(s,Q::one());
       let s=overlap_sq(&a,&c).unwrap();let leak=Q::one()-s;
       let bound=lower_d2(&leak,n);
       println!("MOD5 input={input} h={}/{}/{} support={}/{}/{} leakage={leak} D2={bound:?}",a.0,b.0,c.0,a.1.len(),b.1.len(),c.1.len());
       if input==0{assert!(bound.is_none())}else{assert_eq!(leak,Q::one());assert_eq!(bound,Some(q(31,256)));assert!(bound.unwrap()>q(1,10000));}
    }
    println!("elapsed_us={}",begin.elapsed().as_micros());
    // Phase-only I versus Z on |0> cannot establish EQ.
    let i=column(&build(&[],1),0).unwrap();let z=column(&build(&[QuantumOp::Z(0)],1),0).unwrap();
    assert!(lower_d2(&(Q::one()-overlap_sq(&i,&z).unwrap()),1).is_none());
    let mut invalid=build(&ops,n);invalid.rr_approximate=true;assert!(column(&invalid,8).is_none());
    assert!(lower_d2(&q(2,1),5).is_none());
}

// Research-only bilateral coefficient flattenings. Bounded complete
// enumeration first establishes the rank premise, not a speedup claim.
fn rank_rational(m:&[Vec<i64>])->usize{
    let mut a=m.iter().map(|row|row.iter().map(|&v|q(v,1)).collect::<Vec<_>>()).collect::<Vec<_>>();
    let mut k=0;
    for j in 0..a[0].len(){
        let Some(p)=(k..a.len()).find(|&r|!a[r][j].is_zero()) else {continue};
        a.swap(k,p);
        let v=a[k][j].clone();
        for x in &mut a[k]{*x/=v.clone();}
        let row=a[k].clone();
        for r in 0..a.len(){if r!=k{
            let v=a[r][j].clone();
            for (x,y) in a[r].iter_mut().zip(&row){*x-=v.clone()*y;}
        }}
        k+=1;if k==a.len(){break}
    }k
}
fn coefficients(f:&[Vec<i64>],k:usize)->Vec<Vec<i64>>{
    let mut c=f.to_vec();
    for i in 0..k{for m in 0..1usize<<k{if m&(1<<i)!=0{
        let a=c[m^(1<<i)].clone();for (x,y) in c[m].iter_mut().zip(a){*x-=y;}
    }}}c
}
fn bilateral_ranks(c:&[Vec<i64>],k:usize)->Vec<usize>{
    (0..k).map(|i|{
        let m=(0..1usize<<i).map(|a|
            (0..1usize<<(k-i-1)).flat_map(|b|c[a|(1<<i)|(b<<(i+1))].iter().copied()).collect::<Vec<_>>()
        ).collect::<Vec<_>>();
        rank_rational(&m)
    }).collect()
}
fn dag_min(c:&[Vec<i64>],prices:&[u64])->Option<(u64,u32,usize)>{
    let k=prices.len();
    if k==0||k>12||c.len()!=1usize<<k||c.iter().any(|v|v.len()!=c[0].len())||
      bilateral_ranks(c,k).iter().any(|&r|r>1){return None}
    // A coefficient path is supported iff all fragments can be spliced
    // across their shared rank-one bilateral label.
    let mut edge=vec![vec![false;k+2];k+2]; // source=0, label i=i+1, terminal=k+1
    for (m,v) in c.iter().enumerate(){if v.iter().any(|&x|x!=0){
        let mut last=0;
        for i in 0..k{if m&(1<<i)!=0{edge[last][i+1]=true;last=i+1;}}
        edge[last][k+1]=true;
    }}
    let mut dp=vec![None;k+2];dp[0]=Some((0u64,0u32,0usize));
    for i in 0..k+1{let Some((cost,card,mask))=dp[i] else{continue};
        for j in i+1..k+2{if edge[i][j]{
            let cand=if j==k+1{(cost,card,mask)}else{(cost.checked_add(prices[j-1])?,card+1,mask|(1<<(j-1)))};
            if dp[j].is_none_or(|prev|cand<prev){dp[j]=Some(cand);}
        }}
    }dp[k+1]
}
fn spec_valid(ops:&[QuantumOp],labels:&[usize],prices:&[u64])->bool{
    labels==[2,7,12] && prices.len()==labels.len() &&
    matches!(ops.get(2),Some(QuantumOp::CCX(0,1,4))) &&
    matches!(ops.get(7),Some(QuantumOp::CCX(2,4,3))) &&
    matches!(ops.get(12),Some(QuantumOp::CCX(0,1,4)))
}
#[test]
#[ignore = "opt-in external label/source/cost bounded research witness; Q72_SOURCE_DIR"]
fn authentic_tof3_bilateral_effective_rank_and_weighted_witness(){
    use sha2::{Digest,Sha256};
    let dir=std::path::PathBuf::from(std::env::var("Q72_SOURCE_DIR").unwrap());
    let text=std::fs::read_to_string(dir.join("tof_3.qasm")).unwrap();
    assert_eq!(format!("{:x}",Sha256::digest(text.as_bytes())),"68903280e338ac920da6177eef589267c416e23c63babd33442724e3dc2b21f1");
    let (ops,n)=parse_qasm_str(&text).unwrap();assert_eq!(n,5);let labels=[2,7,12];let prices=[2,10,3];
    assert!(spec_valid(&ops,&labels,&prices));
    assert!(!spec_valid(&ops,&[2,7],&prices));assert!(!spec_valid(&ops,&labels,&[2,3]));
    assert!(!spec_valid(&ops,&[2,7,7],&prices));
    let begin=std::time::Instant::now();
    let mut f=vec![vec![0i64;32];8];
    for m in 0..8{
        let g=ops.iter().enumerate().filter(|(j,_)|!labels.iter().enumerate().any(|(i,v)|j==v && m&(1<<i)!=0)).map(|(_,g)|g.clone()).collect::<Vec<_>>();
        let p=build(&g,n);
        let (h,col)=column(&p,7).unwrap();
        assert_eq!(h,12);assert_eq!(col.len(),1);
        for (y,v) in col{assert_eq!(&v[1..],&[0,0,0]);assert_eq!(v[0],1i64<<(h/2));f[m][y as usize]=1;println!("R72 mask={m} output={y} h={h}")}
    }
    // Exact bad projector onto |7>; external prices fixed before selection.
    let positive=f.iter().map(|v|vec![v[7]]).collect::<Vec<_>>();
    let pos=coefficients(&positive,3);
    assert_eq!(bilateral_ranks(&pos,3),vec![1,1,1]);
    let brute=(0..8).filter(|&m|positive[m][0]!=0).map(|m|(prices.iter().enumerate().filter(|(i,_)|m&(1<<i)!=0).map(|(_,p)|p).sum::<u64>(),m.count_ones(),m)).min();
    let min=dag_min(&pos,&prices);assert_eq!(min,brute);assert_eq!(min,Some((5,2,5)));
    println!("R72 positive coefficients={pos:?} ranks={:?} min={min:?}",bilateral_ranks(&pos,3));
    let all_bad=f.iter().map(|v|{let mut x=v.clone();x[15]=0;x}).collect::<Vec<_>>();
    let neg=coefficients(&all_bad,3);let ranks=bilateral_ranks(&neg,3);
    assert_eq!(ranks,vec![1,1,2]);assert!(dag_min(&neg,&prices).is_none());
    println!("R72 all-bad ranks={ranks:?} refusal true elapsed_us={}",begin.elapsed().as_micros());
}

// Bounded source-only stage proof. Every map is extracted from actual
// borrowed unreduced PathSum columns, and must be a +1 permutation.
fn permutation(p:&PathSum,n:usize)->Option<Vec<usize>>{
    if n>5{return None}
    let mut out=Vec::new();
    for x in 0..1u64<<n{
        let (h,c)=column(p,x)?;if h%2!=0||c.len()!=1{return None}
        let (&y,&v)=c.iter().next()?;
        if v!=[1i64<<(h/2),0,0,0]{return None}out.push(y as usize);
    }
    let mut check=out.clone();check.sort_unstable();if check!=(0..1usize<<n).collect::<Vec<_>>(){return None}Some(out)
}
#[derive(Clone)]
struct Stage { a:Vec<usize>, b:Vec<usize> }
fn push_vec(s:&Stage,v:&[i64],diff:bool)->Vec<i64>{
    let mut x=vec![0;v.len()];for i in 0..v.len(){
        if diff{x[s.b[i]]+=v[i];x[s.a[i]]-=v[i]}else{x[s.a[i]]+=v[i]}
    }x
}
fn pull_vec(s:&Stage,v:&[i64],diff:bool)->Vec<i64>{
    (0..v.len()).map(|i|if diff{v[s.b[i]]-v[s.a[i]]}else{v[s.a[i]]}).collect()
}
fn dot(a:&[i64],b:&[i64])->i64{a.iter().zip(b).map(|(x,y)|x*y).sum()}
fn basis(v:Vec<Vec<i64>>)->Vec<Vec<i64>>{
    // Incremental exact echelon test, retain the original integer generators.
    let mut b=Vec::new();let mut echelon:Vec<(usize,Vec<Q>)>=Vec::new();
    for x in v{
        let mut y=x.iter().map(|&v|q(v,1)).collect::<Vec<_>>();
        for (pivot,row) in &echelon{let a=y[*pivot].clone();if a.is_zero(){continue}
            for j in *pivot..y.len(){if !row[j].is_zero(){y[j]-=a.clone()*row[j].clone();}}
        }
        if let Some(p)=y.iter().position(|v|!v.is_zero()){
            let z=y[p].clone();for j in p..y.len(){y[j]/=z.clone()}
            // Pivot order is insertion order: each later row was reduced by all earlier ones.
            echelon.push((p,y));b.push(x);
        }
    }b
}
fn span_step(s:&Stage,b:&[Vec<i64>],pull:bool)->Vec<Vec<i64>>{
    basis(b.iter().flat_map(|v|[false,true].map(|d|if pull{pull_vec(s,v,d)}else{push_vec(s,v,d)})).collect())
}
fn some_pair(l:&[Vec<i64>],r:&[Vec<i64>])->bool{l.iter().any(|a|r.iter().any(|b|dot(a,b)!=0))}
fn shortest_edges(edge:&[Vec<bool>],prices:&[u64])->Option<(u64,u32,usize)>{
    let k=prices.len();let mut dp=vec![None;k+2];dp[0]=Some((0u64,0u32,0usize));
    for i in 0..=k{let Some((cost,card,mask))=dp[i] else{continue};for j in i+1..=k+1{if edge[i][j]{
        let cand=if j==k+1{(cost,card,mask)}else{(cost.checked_add(prices[j-1])?,card+1,mask|(1<<(j-1)))};
        if dp[j].is_none_or(|p|cand<p){dp[j]=Some(cand)}
    }}}dp[k+1]
}
// R_i = span of prefix coefficient vectors and L_i = span of suffix
// coefficient rows. Their generators are propagated A and D=B-A, not masks.
// Rank and edges computed by nonzero pairings; exact only for this bounded
// permutation experiment. k<=12, n<=5, safe i64 magnitude <=2^k per entry.
fn compressed_dag(st:&[Stage],initial:Vec<i64>,projector:Vec<Vec<i64>>,prices:&[u64])->Option<(Vec<usize>,Vec<usize>,Vec<usize>,Option<(u64,u32,usize)>)>{
    let k=st.len();if k==0||k>12||prices.len()!=k||initial.len()>32||initial.iter().any(|&x|x!=0&&x!=1)||projector.is_empty()||projector.iter().any(|r|r.len()!=initial.len()||r.iter().any(|&x|x!=0&&x!=1)){return None}
    let mut r=vec![basis(vec![initial.clone()])];for s in st{r.push(span_step(s,r.last()?,false));}
    let mut l=vec![Vec::new();k+1];l[k]=basis(projector);
    for i in (0..k).rev(){l[i]=span_step(&st[i],&l[i+1],true)}
    let ranks=(0..k).map(|i|{
        let m=r[i].iter().map(|v|l[i+1].iter().map(|w|dot(w,&push_vec(&st[i],v,true))).collect::<Vec<_>>()).collect::<Vec<_>>();
        if m.is_empty()||m[0].is_empty(){0}else{rank_rational(&m)}
    }).collect::<Vec<_>>();
    let rd=r.iter().map(Vec::len).collect::<Vec<_>>();let ld=l.iter().map(Vec::len).collect::<Vec<_>>();
    if ranks.iter().any(|&x|x>1){return Some((ranks,rd,ld,None))}
    let mut edge=vec![vec![false;k+2];k+2];let mut nom=initial;
    for j in 0..k{edge[0][j+1]=some_pair(&l[j+1],&[push_vec(&st[j],&nom,true)]);nom=push_vec(&st[j],&nom,false)}
    edge[0][k+1]=some_pair(&l[k],&[nom]);
    for i in 0..k{
        let mut v=r[i].iter().map(|x|push_vec(&st[i],x,true)).collect::<Vec<_>>();
        for j in i+1..k{let delta=v.iter().map(|x|push_vec(&st[j],x,true)).collect::<Vec<_>>();
            edge[i+1][j+1]=some_pair(&l[j+1],&delta);
            v=v.iter().map(|x|push_vec(&st[j],x,false)).collect();}
        edge[i+1][k+1]=some_pair(&l[k],&v);
    }
    println!("R73 edge list {:?}",edge.iter().enumerate().flat_map(|(i,row)|row.iter().enumerate().filter(|(_,v)|**v).map(move |(j,_)|(i,j))).collect::<Vec<_>>());
    let min=shortest_edges(&edge,prices);Some((ranks,rd,ld,min))
}
#[test]
#[ignore = "opt-in stage-wise exact rank and DAG construction; Q73_SOURCE_DIR"]
fn authentic_tof3_rank_dag_without_mask_enumeration(){
    use sha2::{Digest,Sha256};let dir=std::path::PathBuf::from(std::env::var("Q73_SOURCE_DIR").unwrap());
    let text=std::fs::read_to_string(dir.join("tof_3.qasm")).unwrap();
    assert_eq!(format!("{:x}",Sha256::digest(text.as_bytes())),"68903280e338ac920da6177eef589267c416e23c63babd33442724e3dc2b21f1");
    let (ops,n)=parse_qasm_str(&text).unwrap();assert_eq!((n,ops.len()),(5,15));let prices=[2,10,3];assert!(spec_valid(&ops,&[2,7,12],&prices));
    let begin=std::time::Instant::now();let mut st=Vec::new();
    for seg in ops.chunks_exact(5){let a=permutation(&build(seg,n),n).unwrap();let b=permutation(&build(&[seg[0].clone(),seg[1].clone(),seg[3].clone(),seg[4].clone()],n),n).unwrap();
        assert_eq!(b,(0..32).collect::<Vec<_>>());st.push(Stage{a,b});}
    let extraction_us=begin.elapsed().as_micros();let e=|i|{let mut v=vec![0;32];v[i]=1;v};
    let time=std::time::Instant::now();let pos=compressed_dag(&st,e(7),vec![e(7)],&prices).unwrap();
    assert_eq!(pos.0,vec![1,1,1]);assert_eq!(pos.3,Some((5,2,5)));
    let neg=compressed_dag(&st,e(7),(0..32).filter(|&i|i!=15).map(e).collect(),&prices).unwrap();assert_eq!(neg.0,vec![1,1,2]);assert!(neg.3.is_none());
    println!("R73 + {pos:?} negative {neg:?} stage_columns={} extraction_us={extraction_us} basis_dag_us={} masks_evaluated=0",6*32,time.elapsed().as_micros());
    // Verify only the returned physical witness and no-failure nominal, not all masks.
    let returned=pos.3.unwrap().2;let mut x=7;for (i,s) in st.iter().enumerate(){x=if returned&(1<<i)!=0{s.b[x]}else{s.a[x]}}assert_eq!(x,7);
    // A non-permutation phase gate is explicitly refused by the extractor.
    assert!(permutation(&build(&[QuantumOp::Z(0)],1),1).is_none());
}

// Exact min-cost dominance for source-validated one-hot reachable columns.
// No need to construct all 2^n columns or test bilateral rank. Off-scope
// superposition or phase is refused; this is not a general production route.
type Key=(u64,u32,usize);
fn one_hot(p:&PathSum,x:usize)->Option<usize>{
    let (h,c)=column(p,x as u64)?;if h%2!=0||c.len()!=1{return None}
    let (&y,&v)=c.iter().next()?;if v!=[1i64<<(h/2),0,0,0]{return None}Some(y as usize)
}
fn sparse_stages(ops:&[QuantumOp],n:usize,labels:&[usize])->Option<Vec<(PathSum,PathSum)>>{
    if n>5||labels.is_empty()||labels.len()>12||labels.windows(2).any(|w|w[0]>=w[1])||labels.last()? >= &ops.len(){return None}
    let mut stages=Vec::new();let mut start=0;
    for (i,&j) in labels.iter().enumerate(){
        let end=if i+1==labels.len(){ops.len()}else{j+1};
        let a=build(&ops[start..end],n);let b=ops[start..end].iter().enumerate().filter(|(q,_)|start+q!=j).map(|(_,g)|g.clone()).collect::<Vec<_>>();
        stages.push((a,build(&b,n)));start=end;
    }Some(stages)
}
fn min_onehot(stages:&[(PathSum,PathSum)],prices:&[u64],initial:usize,fail:impl Fn(usize)->bool)->Option<(Option<Key>,usize,usize,usize)>{
    if stages.len()!=prices.len()||stages.len()>12{return None}
    let mut b=BTreeMap::from([(initial,(0u64,0u32,0usize))]);let mut visited=0;let mut peak=1;
    for (i,(a,alt)) in stages.iter().enumerate(){
        let mut next=BTreeMap::<usize,Key>::new();
        for (&x,&key) in &b{for (del,p) in [(false,a),(true,alt)]{
            let y=one_hot(p,x)?;visited+=1;
            let cand=if del{(key.0.checked_add(prices[i])?,key.1+1,key.2|(1<<i))}else{key};
            next.entry(y).and_modify(|k|*k=(*k).min(cand)).or_insert(cand);
        }}peak=peak.max(b.len()+next.len());b=next;
    }
    let found=b.iter().filter(|&(x,_)|fail(*x)).map(|(_,v)|*v).min();
    Some((found,visited,peak,b.len()))
}
#[test]
#[ignore = "opt-in exact cost dominance on two source-authenticated families; Q74_SOURCE_DIR"]
fn source_weighted_reachable_dominance(){
    use sha2::{Digest,Sha256};let dir=std::path::PathBuf::from(std::env::var("Q74_SOURCE_DIR").unwrap());
    let read=|file:&str,digest:&str|{let t=std::fs::read_to_string(dir.join(file)).unwrap();assert_eq!(format!("{:x}",Sha256::digest(t.as_bytes())),digest);parse_qasm_str(&t).unwrap()};
    let (ops,n)=read("tof_3.qasm","68903280e338ac920da6177eef589267c416e23c63babd33442724e3dc2b21f1");let prices=[2,10,3];assert!(spec_valid(&ops,&[2,7,12],&prices));let st=sparse_stages(&ops,n,&[2,7,12]).unwrap();
    let t=std::time::Instant::now();let pos=min_onehot(&st,&prices,7,|x|x==7).unwrap();assert_eq!(pos.0,Some((5,2,5)));
    let neg=min_onehot(&st,&prices,7,|x|x!=15).unwrap();assert_eq!(neg.0,Some((2,1,1))); // broader query solved independently; R73 rank-one refusal remains.
    println!("R74 tof_3 pos={pos:?} broad={neg:?} elapsed_us={}",t.elapsed().as_micros());
    let (ops,n)=read("mod5_4.qasm","c277690c4715fc8241062a142b30770c3b50a197d3f1ee8722881c1f6510656e");let labels=[3,6,9,12,15,18,21,22];let prices=[2,7,5,3,8,4,1,6];assert!(labels.iter().all(|&j|matches!(ops[j],QuantumOp::CX(..)|QuantumOp::CCX(..))));
    let st=sparse_stages(&ops,n,&labels).unwrap();let t=std::time::Instant::now();let c=min_onehot(&st,&prices,8,|x|x==24).unwrap();assert_eq!(c.0,Some((5,1,4)));
    let z=min_onehot(&st,&prices,0,|x|x!=16).unwrap();assert!(z.0.is_none());
    println!("R74 mod5_4 pos={c:?} no_witness={z:?} elapsed_us={}",t.elapsed().as_micros());
    assert!(sparse_stages(&ops,n,&[3,3]).is_none());assert!(min_onehot(&st,&[1],8,|_|true).is_none());
    let st=sparse_stages(&[QuantumOp::Z(0)],1,&[0]).unwrap();assert!(min_onehot(&st,&[1],1,|_|true).is_none());
}

// Scoped superposition extraction with exact total cyclotomic normalization.
fn column_ring(ps:&PathSum, input:u64)->Option<(usize,BTreeMap<u64,Z8>)>{
    let n=ps.v.num_qubits;
    let h=(ps.v.next_id as usize).checked_sub(n)?;
    if n>20||h>14||n+h>63||input>=(1u64<<n)||ps.rr_approximate||
      !ps.v.continuous_vars.is_empty()||ps.f.functions.len()!=n||
      ps.v.path_vars.len()!=n+h||(0..ps.v.next_id).any(|i|!ps.v.path_vars.contains(&i)){return None}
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
// Cumulative h bound controls i64 integer magnitude. Rational-vector basis
// over four coordinates per complex amplitude is sound (not always minimal).
fn apply_ring(p:&PathSum,v:&[i64],visits:&mut usize)->Option<Vec<i64>>{
    let n=p.v.num_qubits;let d=1usize<<n;if n>5||v.len()!=4*d{return None}
    let mut out=vec![[0;4];d];
    for (x,a) in v.chunks_exact(4).enumerate(){let a:Z8=a.try_into().ok()?;if a==[0;4]{continue}
        let (_,cols)=column_ring(p,x as u64)?;*visits+=1;
        for (y,b) in cols{add(&mut out[y as usize],mul(a,b));}
    }Some(out.into_iter().flatten().collect())
}
fn min_ring(stages:&[(PathSum,PathSum)],prices:&[u64],initial:usize,query:impl Fn(usize)->bool)->Option<(Option<Key>,usize,usize,usize,usize)>{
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
            let w=apply_ring(p,v,&mut visits)?;expanded+=1;peak_support=peak_support.max(w.chunks_exact(4).filter(|a|a.iter().any(|&x|x!=0)).count());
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
#[test]
#[ignore = "opt-in exact cost-filtered cyclotomic superposition witness; Q75_SOURCE_DIR"]
fn source_cyclotomic_dominance_without_mask_enumeration(){
    use sha2::{Digest,Sha256};let dir=std::path::PathBuf::from(std::env::var("Q75_SOURCE_DIR").unwrap());
    let t=std::fs::read_to_string(dir.join("mod5_4_decomposed.qasm")).unwrap();assert_eq!(format!("{:x}",Sha256::digest(t.as_bytes())),"e8bc957ff8fda7ca2d8434b99f1355bc8e3f64602830b0aac2710ec49bbe9d16");
    let (ops,n)=parse_qasm_str(&t).unwrap();assert_eq!((n,ops.len()),(5,64));let labels=[2,31,47];let prices=[2,10,3];assert!(labels.iter().all(|&i|matches!(ops[i],QuantumOp::H(4))));
    let stages=sparse_stages(&ops,n,&labels).unwrap();assert!(min_onehot(&stages,&prices,8,|x|x==24).is_none());
    let time=std::time::Instant::now();let p=min_ring(&stages,&prices,8,|x|x==24).unwrap();assert_eq!(p.0,Some((2,1,1)));assert!(p.3>1);
    let no=min_ring(&stages,&prices,8,|x|x&1!=0).unwrap();assert!(no.0.is_none());
    println!("R75 real decomposed mod5_4 target24={p:?} protected q0={no:?} elapsed_us={} (min,columns,peak_basis,peak_support,expanded)",time.elapsed().as_micros());
}
