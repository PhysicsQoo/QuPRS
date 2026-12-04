# CPR C4 — Independent factored control (2026-12-04)

Scope: mathematical experiment on the selected disjoint Boolean monomial witness, not a native timing or new release gate. Frozen branch runtime basis: `7b9339f1d13f4943571517ec30b3a58e2bc32ee8`. No production source, defaults, thresholds or CI changes.

## Reused native evidence

- [C1](https://github.com/PhysicsQoo/QuPRS/actions/runs/45961711761) produced paired Raw/Extracted CNFs from the same residual on four coordinates and did not call a solver. The original artifact 15181038538 was downloaded and its ZIP digest `8f0e61a1f5210a2ab6e6ca9940145a482932a2ec282dacfed38fedfe11c4f35b` and 20 member receipt hashes checked.
- [Earlier 52-arm study](https://github.com/PhysicsQoo/QuPRS/actions/runs/45957266020): already observed QWalk5 EQ/NEQ Raw→Full medians 8.965→6.407 s and 10.380→7.648 s; Grover6 EQ was the opposite (5.567→6.838 s). These are whole measured arms, not a universal rule or a way to attribute all later completion gains.
- [C2](https://github.com/PhysicsQoo/QuPRS/actions/runs/45962280960) already tested Raw, All, and Router across five coordinates, 45 completed arms with independently checked source parity; [I2a](https://github.com/PhysicsQoo/QuPRS/actions/runs/46011786054) checked six native Raw/Extracted verdict pairs. [I3b](https://github.com/PhysicsQoo/QuPRS/actions/runs/46015941510) shows the full policy's completion gain, not isolated lifting or scheduling. Do not repeat these cohorts.
- [Vilmart HHgen/Rem](https://lmcs.episciences.org/13200/pdf) and [Amy–Lunderville contraction](https://arxiv.org/pdf/2410.23493) already use half-phase cancellations to expose constraints. [TACAS](https://arxiv.org/abs/2604.24504) already does RR followed by WMC on the residual. The CPR identity and pipeline order are not novelty claims.

## New exact control: compare to a factored parity representation

Let M_i = x_(2i) AND x_(2i+1) and p = XOR_i M_i, with dyadic phase angle theta = 1/2^s in turns. Compare:
1. Raw expanded phase polynomial for parity, with nonempty subset coefficients (-2)^(degree-1) and 2^s−1 terms.
2. CPR lift: introduce u,z with theta*u plus half-phase z*(u XOR p)/2 and scale 1/2. Formal root coefficients after summing z are 2 at u=p and 0 otherwise, before the scale.
3. Direct factored parity: evaluate a chain of s−1 binary XORs, with a phase weight on the output. It denotes the same phase exactly and is already linear in representation size for this family. The M_i definitions are common to both structured versions.

Brute-force integer check over every input assignment for s=1..6: **5460 assignments, 0 mismatch**. No floating-point amplitudes, solver runs or timings. For s=13 the structural counts are 8191 expanded phase monomials, 15 lifted phase terms, versus 12 XOR relations plus one weighted output in the direct factored representation (different units, not a runtime comparison).

**Consequence:** the existing witness cannot prove an exponential representation advantage over a factored baseline. The candidate contribution is when lifting changes the reachability or cost of the subsequent original RR and downstream WMC. The next distinct native comparison should freeze the same frontend and solver, insert a factored/no-lift baseline, and first compare one QWalk beneficiary with the Grover control. Report construction, RR, encoding and solving separately. No held-out-family, new correctness certification or publication claim here.

## Reproduce the integer check (JavaScript)

```js
function check() {
  let rows=[];
  for(let s=1;s<=6;s++){
    const period=2**s; let checks=0;
    for(let x=0;x<2**(2*s);x++){
      let m=Array.from({length:s},(_,i)=>((x>>(2*i))&1)&((x>>(2*i+1))&1));
      let p=m.reduce((a,b)=>a^b,0), e=0;
      for(let mask=1;mask<2**s;mask++){
        let deg=0, term=1;
        for(let i=0;i<s;i++) if(mask&(1<<i)){deg++;term*=m[i]}
        e+=(-2)**(deg-1)*term;
      }
      let coefficients=new Array(period).fill(0);
      for(let u=0;u<=1;u++)for(let z=0;z<=1;z++)
        coefficients[u]+=((z*(u+m.reduce((a,b)=>a+b,0)))%2===0?1:-1);
      let factored=m.slice(1).reduce((prev,v)=>(prev+v)%2,m[0]);
      if(e!==p||factored!==p||coefficients.some((v,i)=>v!==(i===p?2:0)))throw Error('mismatch');
      checks++;
    }
    rows.push({s,checks,expanded:2**s-1,lifted:s+2,factored_xors:s-1});
  }
  return rows;
}
console.log(check());
```
