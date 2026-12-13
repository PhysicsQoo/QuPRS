// Test-binary-only allocator counters. Never use these for elapsed comparisons.
use rawmocs::{research_solve_prejoin_and_ordered,research_solve_prejoin_xor_and_ordered,research_solve_prejoin_xor_ordered,research_solve_prejoin_xor,research_solve_prejoin_structured as dense,research_solve_prejoin_symbolic as symbolic,Precision};
use std::{alloc::{GlobalAlloc,Layout,System},ffi::c_void,sync::atomic::{AtomicU64,Ordering::Relaxed}};
static R:AtomicU64=AtomicU64::new(0);
static RB:AtomicU64=AtomicU64::new(0);
struct Count;
unsafe impl GlobalAlloc for Count{
    unsafe fn alloc(&self,l:Layout)->*mut u8 {R.fetch_add(1,Relaxed);RB.fetch_add(l.size() as u64,Relaxed);System.alloc(l)}
    unsafe fn dealloc(&self,p:*mut u8,l:Layout){System.dealloc(p,l)}
    unsafe fn realloc(&self,p:*mut u8,l:Layout,n:usize)->*mut u8 {
        R.fetch_add(1,Relaxed);RB.fetch_add(n as u64,Relaxed);System.realloc(p,l,n)
    }
}
#[global_allocator]static ALLOC:Count=Count;
static G:AtomicU64=AtomicU64::new(0);
static GB:AtomicU64=AtomicU64::new(0);
type A=unsafe extern "C" fn(usize)->*mut c_void;
type Re=unsafe extern "C" fn(*mut c_void,usize,usize)->*mut c_void;
type F=unsafe extern "C" fn(*mut c_void,usize);
extern "C"{
 fn __gmp_get_memory_functions(a:*mut Option<A>,r:*mut Option<Re>,f:*mut Option<F>);
 fn __gmp_set_memory_functions(a:Option<A>,r:Option<Re>,f:Option<F>);
}
static mut ORIGINAL_A:Option<A>=None;
static mut ORIGINAL_R:Option<Re>=None;
unsafe extern "C" fn alloc(n:usize)->*mut c_void{
    G.fetch_add(1,Relaxed);GB.fetch_add(n as u64,Relaxed);ORIGINAL_A.unwrap()(n)
}
unsafe extern "C" fn realloc(p:*mut c_void,old:usize,n:usize)->*mut c_void{
    G.fetch_add(1,Relaxed);GB.fetch_add(n as u64,Relaxed);ORIGINAL_R.unwrap()(p,old,n)
}
fn snap()->[u64;4]{[R.load(Relaxed),RB.load(Relaxed),G.load(Relaxed),GB.load(Relaxed)]}

fn main(){
    // Set callbacks once, single-threaded, before this program creates GMP objects.
    unsafe{
        let (mut a,mut r,mut f)=(None,None,None);
        __gmp_get_memory_functions(&mut a,&mut r,&mut f);
        ORIGINAL_A=a; ORIGINAL_R=r;
        __gmp_set_memory_functions(Some(alloc),Some(realloc),f);
    }
    let args:Vec<_>=std::env::args().collect();
    let raw=std::fs::read_to_string(&args[1]).unwrap();
    let mut ls=raw.lines().filter(|l|!l.is_empty());
    let n=ls.next().unwrap().split_whitespace().nth(2).unwrap().parse().unwrap();
    assert_eq!(ls.next(),Some("c t wmc"));
    let (mut cs,mut rows)=(Vec::new(),Vec::new());
    for l in ls {
        let t:Vec<_>=l.split_whitespace().collect();
        if t[0]=="c"{rows.push((t[3].parse().unwrap(),t[4],t[5]));}
        else{cs.push(t[..t.len()-1].iter().map(|x|x.parse().unwrap()).collect());}
    }
    let p=Precision::from_digits(args[2].parse().unwrap()).unwrap();
    let before=snap();
    let r=match args[3].as_str(){
        "direct"=>dense(n,cs,rows,p,6000,None),
        "ordered"=>research_solve_prejoin_xor_ordered(n,cs,rows,p,6000,None),
        "and"=>research_solve_prejoin_and_ordered(n,cs,rows,p,6000,None),
        "both"=>research_solve_prejoin_xor_and_ordered(n,cs,rows,p,6000,None),
        "xor"=>research_solve_prejoin_xor(n,cs,rows,p,6000,None),
        "symbolic"=>symbolic(n,cs,rows,p,6000,None),
        _=>panic!("direct or symbolic"),
    }.unwrap();
    let after=snap();
    println!("ALLOC {:?} symbolic={:?} binary={:?} plan={:?} sat={} re={} im={}",
        std::array::from_fn::<_,4,_>(|i|after[i]-before[i]),r.diagnostics.research_symbolic_skip,
        r.diagnostics.binary,r.diagnostics.prejoin,r.sat,r.real,r.imag);
}
