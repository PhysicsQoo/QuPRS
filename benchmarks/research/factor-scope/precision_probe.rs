use rawmocs::{solve_text,Precision,SolveOptions,SolverMode};
fn main(){
    let mut args=std::env::args().skip(1);
    let mode=SolverMode::from_name(&args.next().expect("mode")).expect("known mode");
    let path=args.next().expect("file");
    let precision=Precision::from_digits(args.next().expect("digits").parse().expect("integer")).expect("supported digits");
    let text=std::fs::read_to_string(path).expect("UTF-8 input");
    match solve_text(&text,SolveOptions{mode,precision,timeout_ms:Some(6000),large_general:false}){
        Ok(x)=>println!("route={:?} digits={} bits={} sat={} real={} imag={}",x.route,precision.digits(),precision.bits(),x.sat,x.real,x.imag),
        Err(e)=>{eprintln!("kind={:?} {}",e.kind,e);std::process::exit(e.kind.exit_code());}
    }
}
