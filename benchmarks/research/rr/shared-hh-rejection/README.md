# Shared negative HH evidence (QuPRS research-only)

Apply the patch at the QuPRS root to the research branch following
`328156d0c1899914f8225daf5009dd8f1831b2fe`.
Enable `QUPRS_RESEARCH_HH_SHARED_REJECTION=1` with the existing
`research-factored-e2e` feature. The program's default is unchanged.

Any incident coefficient that fails the existing pure half-phase matcher
makes that variable ineligible for HH. The candidate shares those negative
certificates in one pass over the unchanged phase map rather than scanning
it once for every candidate. Surviving candidates still use the original
full extraction, coefficient/approximation guard, target choice, tie-break
and substitution. Factorized WMC and solver settings are independent.

Run the existing focused reduction tests with the flag on, and compare
residual, weighted CNF, complex WMC and verdict on fixed paired inputs.
Report any rule or solver timing separately. Never infer solver speed from
a reduction-only change.
