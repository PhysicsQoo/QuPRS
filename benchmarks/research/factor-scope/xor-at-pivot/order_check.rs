use rawmocs::{research_solve_prejoin_xor_ordered,research_solve_prejoin_xor,research_solve_prejoin_symbolic,research_solve_prejoin_once, research_solve_prejoin_structured, Precision, SolveReport};
use std::{fmt::Write,time::{Instant,Duration}};

type Rows<'a> = Vec<(i32,&'a str,&'a str)>;
fn decode(raw:&str)->(usize,Rows<'_>,Vec<Vec<i32>>) {
    let mut lines=raw.lines().filter(|l|!l.trim().is_empty()).map(|l|l.split_whitespace().collect::<Vec<_>>());
    let head=lines.next().unwrap();
    assert!(head.len()==4 && head[..2]==["p","cnf"]);
    let n=head[2].parse().unwrap();
    let declared:usize=head[3].parse().unwrap();
    assert_eq!(lines.next().unwrap(),["c","t","wmc"]);
    let (mut rows,mut clauses)=(Vec::new(),Vec::new());
    for t in lines {
        assert_eq!(t.last().unwrap(),&"0");
        if t[0]=="c"{
            assert!(clauses.is_empty() && t.len()==7 && t[1..3]==["p","weight"]);
            rows.push((t[3].parse().unwrap(),t[4],t[5]));
        }else{
            clauses.push(t[..t.len()-1].iter().map(|x|x.parse().unwrap()).collect());
        }
    }
    assert_eq!(clauses.len(),declared);
    (n,rows,clauses)
}
fn encode(n:usize,rows:&Rows<'_>,cs:&[Vec<i32>])->String{
    let mut s=format!("p cnf {n} {}\nc t wmc\n",cs.len());
    for (l,re,im) in rows{writeln!(s,"c p weight {l} {re} {im} 0").unwrap();}
    for c in cs{
        for l in c{write!(s,"{l} ").unwrap();}
        s.push_str("0\n");
    }
    s
}
fn same(a:&SolveReport,b:&SolveReport)->bool{
    (a.sat,&a.real,&a.imag)==(b.sat,&b.real,&b.imag) &&
    a.real_mpfr().binary()==b.real_mpfr().binary() &&
    a.imag_mpfr().binary()==b.imag_mpfr().binary()
}
fn main() {
    let args:Vec<_>=std::env::args().skip(1).collect();
    assert!(args.len()==4, "FILE DIGITS ROUNDS paired|text|direct");
    let fixture=std::fs::read_to_string(&args[0]).unwrap();
    let precision=Precision::from_digits(args[1].parse().unwrap()).unwrap();
    let rounds=args[2].parse().unwrap();
    let mode=&args[3];
    assert!(["paired","symbolic","xor","ordered"].contains(&mode.as_str()));
    // Replay uses one frozen output of the RR/encoder, decoded once outside
    // both measurements. Re-encode and prove equality of the original
    // records, including order, literal signs, and exact decimal lexemes.
    let (n,rows,cs)=decode(&fixture);
    let canonical=encode(n,&rows,&cs);
    assert!(fixture.split_whitespace().eq(canonical.split_whitespace()));
    assert_eq!(decode(&canonical),(n,rows.clone(),cs.clone()));
    let literal_count:usize=cs.iter().map(Vec::len).sum();
    println!("FIXTURE n={n} clauses={} rows={} literals={literal_count} original_bytes={} canonical_bytes={}",cs.len(),rows.len(),fixture.len(),canonical.len());
    let mut ref_report:Option<SolveReport>=None;
    for i in 0usize..rounds {
      let seq:Vec<_>=match mode.as_str(){
        "paired" if i%2==0=>vec!["symbolic","ordered","xor"],
        "paired"=>vec!["xor","ordered","symbolic"],
        m=>vec![m],
      };
      for lane in seq {
        let t=Instant::now();
        let budget=| | (t+Duration::from_secs(6)).saturating_duration_since(Instant::now()).as_millis() as u64;
        let cs=cs.clone();
        let copy=t.elapsed().as_nanos();
        let start=Instant::now();
        let (serialize,res)=if lane=="text" {
            let raw=encode(n,&rows,&cs);
            (start.elapsed().as_nanos(),research_solve_prejoin_once(&raw,precision,budget(),None))
        } else if lane=="ordered" {
            (0,research_solve_prejoin_xor_ordered(n,cs,rows.iter().copied(),precision,budget(),None))
        } else if lane=="xor" {
            (0,research_solve_prejoin_xor(n,cs,rows.iter().copied(),precision,budget(),None))
        } else if lane=="symbolic" {
            (0,research_solve_prejoin_symbolic(n,cs,rows.iter().copied(),precision,budget(),None))
        } else {
            (0,research_solve_prejoin_structured(n,cs,rows.iter().copied(),precision,budget(),None))
        };
        let elapsed=t.elapsed().as_nanos();
        let r=match res {
            Ok(r) if elapsed<=6_000_000_000=>r,
            Ok(_)=>{println!("RESULT round={i} lane={lane} status=timeout");continue;},
            Err(e)=>{println!("RESULT round={i} lane={lane} status=failed {:?}",e);continue;},
        };
        if let Some(prior)=&ref_report {assert_eq!(prior.sat,r.sat);}
        let (ingress,weights)=r.diagnostics.research_ingress_ns.unwrap();
        let factor=r.diagnostics.research_factor_init_ns.unwrap();
        let stats=r.diagnostics.prejoin.as_ref().unwrap();
        println!("RESULT round={i} lane={lane} status=ok fixture_copy_ns={copy} serialize_ns={serialize} ingress_ns={ingress} decimal_ns={weights} allocation_ns={factor} local_ns={} choose_ns={} restrict_ns={} execute_ns={} solve_total_ns={} elapsed_ns={elapsed} sat={} re={} im={} work={} peak={}",stats.local_ns,stats.choose_ns,stats.restrict_ns,stats.execute_ns,r.solve_ns,r.sat,r.real,r.imag,stats.work,stats.peak);
        if let Some((a,b,c))=r.diagnostics.research_symbolic_skip {println!("SKIP round={i} clauses={a} weights={b} cells={c} xor={:?} fallback={:?} binary={:?}",r.diagnostics.research_xor_sites,r.diagnostics.research_xor_fallback_tables,r.diagnostics.binary);}
        if lane!="xor" {if let Some(prior)=&ref_report{assert!(same(prior,&r));}else{ref_report=Some(r);}}
      }
    }
}
