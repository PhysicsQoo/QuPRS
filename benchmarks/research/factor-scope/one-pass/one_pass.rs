use rawmocs::{research_solve_prejoin_once, solve_text, Precision, SolveOptions, SolverMode};
use std::time::{Duration, Instant};

fn main() {
    let start=Instant::now();
    let mut a=std::env::args().skip(1);
    let lane=a.next().expect("legacy or once");
    let file=a.next().expect("CNF");
    let digits=a.next().map_or(30, |n|n.parse().expect("precision"));
    assert!(a.next().is_none());
    let raw=std::fs::read_to_string(file).expect("read input");
    let precision=Precision::from_digits(digits).expect("supported precision");
    let deadline=start+Duration::from_secs(6);
    let remaining=deadline.saturating_duration_since(Instant::now()).as_millis() as u64;
    let res=match lane.as_str(){
        "legacy"=>solve_text(&raw,SolveOptions{mode:SolverMode::Prejoin,precision,timeout_ms:Some(remaining),large_general:false}),
        "once"=>research_solve_prejoin_once(&raw,precision,remaining,None),
        _=>panic!("invalid lane"),
    };
    if Instant::now()>=deadline {
        eprintln!("outer deadline"); std::process::exit(124);
    }
    match res{
        Ok(r)=>println!("sat={} re={} im={} elapsed_ns={}",r.sat,r.real,r.imag,start.elapsed().as_nanos()),
        Err(e)=>{eprintln!("{}",e);std::process::exit(e.kind.exit_code());}
    }
}
