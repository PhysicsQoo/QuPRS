//! Usage: cargo run -p quprs --example structural_support -- file.qasm input mask value
//! Integers are unsigned decimal, with wire zero in the least significant bit.
//! Check that no complete output matches (output & mask) == value.
#[path = "../query/gf2.rs"]
mod gf2;
#[path = "../query/support.rs"]
mod support;

use anyhow::{ensure, Result};
use gf2::{bit, combine, indices, Bits};
use quprs::{qasm::parse_file, PathSum};
use support::{Query, Support};

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure!(args.len() == 5, "expected file.qasm input mask value");
    let (ops, n) = parse_file(args[1].as_ref()).map_err(anyhow::Error::msg)?;
    let input: Bits = args[2].parse()?;
    let mask: Bits = args[3].parse()?;
    let value: Bits = args[4].parse()?;
    ensure!(
        n <= 64 && (input | mask) < bit(n) && value & !mask == 0,
        "invalid bit pattern"
    );
    let mut ps = PathSum::new(n);
    ps.set_auto_reduce(true);
    for op in ops {
        op.apply(&mut ps, false);
    }
    ps.full_reduce();
    let free: Vec<_> = indices((bit(n) - 1) ^ mask).map(bit).collect();
    let Some(query) = Query::new(&ps).filter(|_| free.len() <= 16) else {
        println!("UNKNOWN");
        return Ok(());
    };
    let mut verdict = "PROVED";
    for i in 0..bit(free.len()) {
        let output = value | combine(&free, i);
        match query.at(input, output) {
            Support::Nonzero { order } => {
                println!("REFUTED output={output} numerator_order={order}");
                return Ok(());
            }
            Support::Unreachable | Support::Cancelled => (),
            Support::Unknown => verdict = "UNKNOWN",
        }
    }
    println!("{verdict}");
    Ok(())
}
