//! Check whether no complete output matches (output & mask) == value.
#[path = "../query/gf2.rs"]
mod gf2;
#[path = "../query/support.rs"]
mod support;

use anyhow::{ensure, Result};
use gf2::{bit, Bits};
use quprs::{PathSum, QuantumCircuit};
use support::{combine, Query, Support};

#[derive(Debug, PartialEq, Eq)]
enum Verdict {
    Proved,
    Refuted(Bits, usize),
    Unknown,
}

fn probe(c: &QuantumCircuit, input: Bits, value: Bits, free: &[Bits], reduce: bool) -> Verdict {
    let n = c.num_qubits();
    let mut ps = PathSum::new(n);
    ps.set_auto_reduce(reduce);
    ps.rr_tolerance = 0.0;
    ps.set_initial_state(&(0..n).map(|i| ((input >> i) & 1) as u8).collect::<Vec<_>>());
    for op in c.operations() {
        op.apply(&mut ps, false);
        if !reduce && ps.v.path_vars.len() > 128 {
            return Verdict::Unknown;
        }
    }
    if reduce {
        ps.full_reduce();
    }
    let count = bit(free.len());
    let Some(q) = Query::new(&ps).filter(|q| q.fits(count)) else {
        return Verdict::Unknown;
    };
    let mut verdict = Verdict::Proved;
    for i in 0..count {
        let output = value | combine(free, i);
        match q.at(input, output) {
            Support::Nonzero { order } => return Verdict::Refuted(output, order),
            Support::Unreachable | Support::Cancelled => (),
            Support::Unknown => verdict = Verdict::Unknown,
        }
    }
    verdict
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(args.len() == 5, "expected file.qasm input mask value");
    let c = QuantumCircuit::from_qasm_file(&args[1])?;
    let input: Bits = args[2].parse()?;
    let mask: Bits = args[3].parse()?;
    let value: Bits = args[4].parse()?;
    let n = c.num_qubits();
    ensure!(
        n <= 64 && (input | mask) < bit(n) && value & !mask == 0,
        "invalid bit pattern or unsupported width"
    );
    let free: Vec<_> = (0..n).map(bit).filter(|&b| mask & b == 0).collect();
    if free.len() <= 16 {
        for (reduce, route) in [(true, "rr"), (false, "raw")] {
            match probe(&c, input, value, &free, reduce) {
                Verdict::Proved => println!("PROVED route={route}"),
                Verdict::Refuted(y, k) => {
                    println!("REFUTED output={y} numerator_order={k} route={route}")
                }
                Verdict::Unknown => continue,
            }
            return Ok(());
        }
    }
    println!("UNKNOWN");
    Ok(())
}
