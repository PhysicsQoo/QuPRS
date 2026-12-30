//! Bounded research-only exact PathSum support oracle for dyadic eighth-root phases.
//! No production routes, no reducer changes and no approximate zero classification.
use quprs::{PathSum, qasm::parse_qasm_str};
use sha2::{Sha256,Digest};
type Num=[i64;4];
// Caller must create this PathSum with reduction disabled from the start,
// as make_ps does below; is_auto_reduce() alone is NOT provenance.
fn exact_column(ps:&PathSum,input:u64)->Result<(usize,Vec<Num>), &'static str>{
    const CAP:usize=14;
    let n=ps.v.num_qubits;
    if n>8 || input >= 1u64<<n || ps.is_auto_reduce() || !ps.v.continuous_vars.is_empty() || ps.rr_approximate {return Err("unsupported source/domain");}
    let mut fresh:Vec<_>=ps.v.path_vars.iter().copied().filter(|&v|v>=n as u32).collect();
    fresh.sort_unstable();
    if fresh.len()>CAP || fresh.iter().any(|v|*v>=63) || (0..n).any(|i|!ps.v.path_vars.contains(&(i as u32))) {return Err("unsupported variables");}
    // Bind every variable, reject unsupported coefficients before any sum.
    let known=|m:&Vec<u32>|m.iter().all(|v|ps.v.path_vars.contains(v));
    let mut phase=Vec::new();
    for (m,c) in &ps.p.terms {
        if !known(m) || c.radians.is_some() || !c.symbols.is_empty() || c.constant.denom<=0 || 8%c.constant.denom!=0 {return Err("unsupported phase");}
        phase.push((m,(8/c.constant.denom)*c.constant.numer));
    }
    if ps.f.functions.len()!=n || ps.f.functions.iter().flatten().any(|m|!known(m)){return Err("unsupported output");}
    let mut col=vec![[0;4];1<<n];
    for mask in 0..1u64<<fresh.len(){
        let mut a=input;
        for (i,v) in fresh.iter().enumerate(){if (mask>>i)&1!=0 {a|=1u64<<*v;}}
        let truth=|m:&Vec<u32>|m.iter().all(|v|(a>>*v)&1!=0);
        let y=ps.f.functions.iter().enumerate().fold(0,|y,(i,p)|y|((p.iter().fold(false,|x,m|x^truth(m)) as usize)<<i));
        let e=phase.iter().filter(|(m,_)|truth(m)).fold(0i64,|e,(_,v)|(e+v).rem_euclid(8)) as usize;
        col[y][e%4]+=if e<4 {1}else{-1};
    }
    Ok((fresh.len(),col))
}
fn make_ps(qasm:&str)->PathSum{
    let (ops,n)=parse_qasm_str(qasm).expect("source translation");
    let mut ps=PathSum::new(n);ps.set_auto_reduce(false);
    for op in ops {op.apply(&mut ps,false);}
    ps
}
fn source_qasm(mask:u32,coherent:bool)->String{
    let raw=include_str!("../../../benchmarks/Feynman/qft_4.qc");
    assert_eq!(format!("{:x}", Sha256::digest(raw.as_bytes())),"2cd23f352e0513ce2588605553fc902d59ed6cf9dbc3c8788c4b2141bf2329f0");
    let mut sections:Vec<Vec<Vec<&str>>>=vec![vec![]];
    for line in raw.lines().filter(|l|!l.starts_with('.')&&*l!="BEGIN"&&*l!="END"&&!l.is_empty()){
        let t:Vec<_>=line.split_whitespace().collect();
        if t[0]=="tof"&&t.len()==4 {sections.push(vec![]);} else {sections.last_mut().unwrap().push(t);}
    }
    assert_eq!(sections.iter().map(Vec::len).collect::<Vec<_>>(),[36,79,42]);
    let mut q=String::from("OPENQASM 2.0;\ninclude \"qelib1.inc\";\nqreg q[5];\n");
    if coherent {q.push_str("h q[1];\nz q[1];\n");}
    let mut h=0;
    for t in &sections[2] {
        let i=t[1];
        match t[0] {
            "tof"=>q+=&format!("cx q[{i}],q[{}];\n",t[2]),
            "H"=>{q+=&format!("h q[{i}];\n"); if mask>>h&1!=0 {q+=&format!("z q[{i}];\n");} h+=1;},
            "T"|"T*"|"S"|"S*"=>{let g=match t[0]{"T"=>"t","T*"=>"tdg","S"=>"s",_=>"sdg"};q+=&format!("{g} q[{i}];\n");},
            _=>panic!("unbound gate")
        }
    }
    assert_eq!(h,8);
    q
}
#[test]
fn source_coherent_support_and_cost(){
    let ps=make_ps(&source_qasm(0,false));
    let (h,a)=exact_column(&ps,0).unwrap();
    let (_,b)=exact_column(&ps,2).unwrap();
    assert_eq!(h,8);
    assert_eq!(a[0],[8,0,0,0]);assert_eq!(b[0],a[0]);
    let (hc,c)=exact_column(&make_ps(&source_qasm(0,true)),0).unwrap();
    assert_eq!(hc,9);
    for (i,row) in c.iter().enumerate(){for j in 0..4{assert_eq!(row[j],a[i][j]-b[i][j]);}}
    assert_eq!(c.iter().enumerate().filter(|(_,a)|**a!=[0;4]).map(|(i,_)|i).collect::<Vec<_>>(),[2,6]);
    // New input and shared labels, actual proof of exclusion for every cheaper candidate.
    let groups=[0,1,0,2,3,4,4,5];let prices=[5,0,4,2,1,3];let mut best=None;
    for mask in 0..64u32{
        let release=groups.iter().enumerate().fold(0,|a,(i,g)|a|(((mask>>g)&1)<<i));
        let cost=(0..6).filter(|j|(mask>>j)&1!=0).map(|j|prices[j]).sum::<u32>();
        let (h,c)=exact_column(&make_ps(&source_qasm(release,false)),3).unwrap();assert_eq!(h,8);
        for (y,row) in c.iter().enumerate(){if y&17==16 && *row!=[0;4] {let v=(cost,mask,y);best=Some(best.map_or(v,|old:(u32,u32,usize)|old.min(v)));}}
    }
    assert_eq!(best,Some((6,17,16)));
}
#[test]
fn declines_non_eighth_root_and_reduced_domain(){
    let ps=make_ps("OPENQASM 2.0;\ninclude \"qelib1.inc\";\nqreg q[1];\nh q[0];\nrz(pi/7) q[0];\n");
    assert!(exact_column(&ps,0).is_err());
    let mut ps=make_ps(&source_qasm(0,false));ps.set_auto_reduce(true);
    assert!(exact_column(&ps,0).is_err());
}
