# CPR P1: Raw / Extracted × solver, macOS arm64 (2026-12-04)

Result: **GPMC qualified all four cells; RaWMoCS Auto was censored in all four cells. No RaWMoCS extraction preference can be inferred.** This is a sealed-CNF CLI screen, not a production in-process, native end-to-end or CodSpeed result.

| Fixed input | GPMC Raw | GPMC Extracted | RaWMoCS Raw | RaWMoCS Extracted |
| --- | --- | --- | --- | --- |
| QWalk5 EQ | 5.933 s; 231.7 MiB | 3.769 s; 230.6 MiB | 12 s watchdog, no count | 12 s watchdog, no count |
| Grover6 EQ | 3.725 s; 128.3 MiB | 4.871 s; 171.1 MiB | 12 s watchdog, no count | 12 s watchdog, no count |

Each number is one usable observation, not a median. GPMC matched the independently source-checked C2 normalized reference, max observed complex discrepancy 7.435e-90 (including print precision; not an arithmetic error bound). No valid RaWMoCS count to admit or compare. No timed repeats after censoring, no deadline increase. Earlier eight attempted invocations are not pooled: sandboxed Darwin time wrapper returned sysctl errors, following a previous preexec failure with zero solver invocations. Total solver invocations: 16, under 24. The usable eight used the same 12-second external watchdog, same host and unmodified CNF bytes. macOS refused RLIMIT_AS; completed process RSS was observed, not capped or certified, and missing RSS for killed rows is not zero.

- C1 archive 15181038538 (8f0e61a1f5210a2ab6e6ca9940145a482932a2ec282dacfed38fedfe11c4f35b), and C2 archive 15181731098 (5ad4ac8663a4e06da9b9cd23d580e57955cfe168503fe987805f7979cb35d9e6); case hashes match the C2 independent source-verdict receipts. Compare Raw at saved twice exponent; Extracted at twice minus 2 times extracted count; use existing 1e-50 observational tolerance.
- GPMC 1.0.2 published macOS ARM64 binary c3ac1847822cd5fddbe7d7073dfc5b36f8ad4d945d445dc960317469919c970c, mode 1 / precision 90.
- RaWMoCS CLI 0.5.1 from 793886f3408ad3c8f02655011a9778913a65060c, cargo release --locked; binary f7f6eb8fbeef5e566f1ef0ad39fb052d4fa0b9313f7828c9a979be99e503dfbd, Auto/130 digits (working precision, not a certified accuracy guarantee).
- Usable trials JSONL SHA256 21719739568cba67157d998621508d909e338bc0492fa65070baf0bae08caa2f; identity SHA256 a8b5e363fc6b6e54cf9b7d83e4620cbff98e310bf8ab21a40ccd155833ff39fb.

Decision: keep historical case-specific GPMC routing; no change to default or CPR paper claim. Do not expand cohorts or rerun the same watchdog cells. If following up, first isolate Auto planning/Prejoin, General search and arithmetic on one fixed case, before larger evaluation. No production changes, Ganak or new CI.
