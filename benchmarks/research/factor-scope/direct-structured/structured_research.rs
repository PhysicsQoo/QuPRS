use super::*;

fn signed_len(x: i32) -> usize {
    x.unsigned_abs().checked_ilog10().map_or(1, |v| v as usize + 1)
        + usize::from(x<0)
}
fn check_bytes(n: &mut usize, next: usize) -> Result<(), String> {
    *n=n.checked_add(next).ok_or("source bytes cap")?;
    if *n > MAX_SOURCE_BYTES as usize { Err("source bytes cap".into()) } else { Ok(()) }
}

// Validate the canonical generated WMC form without allocating a text copy.
// It uses one separator per field and one final newline per record.
fn prepare<'a>(
    n: usize, clauses: Vec<Clause>, rows: impl IntoIterator<Item=(i32,&'a str,&'a str)>,
    control: Control<'_>,
) -> Result<(Problem, Vec<[factor_prejoin::R;2]>, u128),String>{
    control.check("solver deadline")?;
    if n>4096 || clauses.len()>50_000 { return Err("oversize CNF".into()); }
    let mut bytes="p cnf  \nc t wmc\n".len()+signed_len(n as i32)+signed_len(clauses.len() as i32);
    let mut exact=vec![[factor_prejoin::one(), factor_prejoin::one()];n];
    let mut assigned=vec![[false;2];n];
    let mut conversion_ns=0;
    for (lit,re,im) in rows {
        control.check("solver deadline")?;
        let v=lit.unsigned_abs() as usize;
        if v==0 || v>n {return Err("INPUT: weight variable out of range".into());}
        let j=usize::from(lit>0);
        if std::mem::replace(&mut assigned[v-1][j],true) {return Err("INPUT: duplicated weight".into());}
        check_bytes(&mut bytes,"c p weight    0\n".len()+signed_len(lit))?;
        check_bytes(&mut bytes,re.len())?;
        check_bytes(&mut bytes,im.len())?;
        let t=Instant::now();
        let eval=|s|factor_prejoin::decimal(s).map_err(|e|format!("INPUT: {e}"));
        exact[v-1][j]=(eval(re)?,eval(im)?);
        conversion_ns+=t.elapsed().as_nanos();
    }
    for c in &clauses {
        control.check("solver deadline")?;
        check_bytes(&mut bytes,2)?;
        for (i,&lit) in c.iter().enumerate() {
            if i & 1023 == 0 { control.check("solver deadline")?; }
            let v=lit.unsigned_abs() as usize;
            if v==0 || v>n {return Err("INPUT: invalid clause literal".into());}
            check_bytes(&mut bytes,signed_len(lit)+1)?;
        }
    }
    Ok((Problem{n,clauses,weights:Vec::new()},exact,conversion_ns))
}

/// Private research in-process handoff; only explicit Prejoin. No fallback.
/// Integer clauses retain order/duplicates; decimal tokens are not rounded
/// through binary64 and implicit weights are one for both literal polarities.
#[doc(hidden)]
pub fn research_solve_prejoin_structured<'a>(
    n: usize, clauses: Vec<Vec<i32>>, rows: impl IntoIterator<Item=(i32,&'a str,&'a str)>,
    precision: Precision, timeout_ms: u64, token: Option<&CancellationToken>,
) -> Result<SolveReport,SolveFailure>{
    let mut diagnostics=SolveDiagnostics::default();
    let start=Instant::now();
    let result=(||{
        check_cancel(token)?;
        if timeout_ms>86_400_000 {return Err("INPUT: invalid timeout-ms (expected 0..86400000)".into());}
        let deadline=Control{deadline:start+Duration::from_millis(timeout_ms),token};
        let (p,exact,conversion_ns)=prepare(n,clauses,rows,deadline)?;
        diagnostics.research_ingress_ns=Some((start.elapsed().as_nanos(),conversion_ns));
        let solve_start=Instant::now();
        let count=factor_prejoin::solve_weight_input(&p,factor_prejoin::WeightInput::Exact(exact),
            precision.bits(),deadline,false,&mut diagnostics)?;
        deadline.check("solver deadline")?;
        finish_report(count,"prejoin",precision,solve_start,token)
    })();
    match result {
        Ok(mut r)=>{r.diagnostics=diagnostics;Ok(r)}
        Err(reason)=>{
            let mut failure=SolveFailure::from_reason(reason);
            failure.diagnostics=Box::new(diagnostics);
            Err(failure)
        }
    }
}
