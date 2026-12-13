use rawmocs::{solve_text,Precision,SolveOptions,SolverMode};
fn main(){
 let mut argv=std::env::args().skip(1);
 let mode=SolverMode::from_name(&argv.next().expect("mode")).expect("known explicit mode");
 let path=argv.next().expect("file");
 let text=std::fs::read_to_string(path).expect("UTF-8 input");
 let out=solve_text(&text,SolveOptions{mode,precision:Precision::Digits30,timeout_ms:Some(6000),large_general:false});
 match out {
  Ok(x)=>println!("route={:?} precision={:?} sat={} real={} imag={}",x.route,x.precision,x.sat,x.real,x.imag),
  Err(e)=>{eprintln!("kind={:?} {}",e.kind,e);std::process::exit(e.kind.exit_code());}
 }
}
