//! Inspect hidden translations on a native PathSum. No support decision.
#[path = "../query/directions.rs"]
mod directions;
#[path = "../query/gf2.rs"]
mod gf2;
use anyhow::{ensure, Result};
use quprs::{PathSum, QuantumCircuit};

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    ensure!(
        args.len() == 2 && (args[1] == "raw" || args[1] == "rr"),
        "expected source.qasm raw|rr"
    );
    let q = QuantumCircuit::from_qasm_file(&args[0])?;
    let mut ps = PathSum::new(q.num_qubits());
    let reduce = args[1] == "rr";
    ps.set_auto_reduce(reduce);
    for op in q.operations() {
        op.apply(&mut ps, false);
    }
    if reduce {
        ps.full_reduce();
    }
    let Some(a) = directions::analyze(&ps, 1 << 22) else {
        println!("UNKNOWN");
        return Ok(());
    };
    println!(
        "rank={} restrictions={} charged={} ids={:?}",
        a.basis.len(),
        a.restrictions,
        a.charged,
        a.ids
    );
    for d in a.basis {
        println!("shift={} linear={}", d.shift, d.linear);
    }
    Ok(())
}
