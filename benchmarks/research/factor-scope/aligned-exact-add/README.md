# Aligned rational sum-out (research only)

Apply `aligned-exact-add.patch` with `git apply --unidiff-zero` to the RaWMoCS research overlay reconstructed through QuPRS commit `1866906`. With a fixed weighted CNF and Prejoin route, compare `RAWMOCS_RESEARCH_ALIGN_EXACT_ADD` unset, `equal` and `nested`. The flag controls only exact local branch sum-out; MPFR steps, factor order, input and final caps remain unchanged. Frontier bit-cap handling retains its reference kernel.

For canonical fractions a/d and b/D, equal denominators use integer addition followed by canonicalization. For D=k*d with k>0, the sum numerator is k*a+b, which is coprime to k because b is coprime to D. Thus gcd(k*a+b,D)=gcd(k*a+b,d). The candidate constructs only this proven canonical pair; non-divisibility uses the original exact operation. Structural absence is unchanged and is not a numerical zero.

Targeted tests: `cargo test --release --lib factor_prejoin`. The existing QuPRS E2E harness should retain equal baseline/experimental residual, weighted-CNF, plan/order witnesses and full signed complex counts; check its grouped JSONL with `python3 verify-aligned.py FILE`.
