# Consumer-side WASM integration research

W2 official provider and descriptor phase parity passed in run 46239273621 (head 6898b833195620a082c468fa736450d127c2a872). The active gate consumes its exact bridge binaries, the official RaWMoCS v0.5.0 release and native crate, and the pinned QuPRS GPMC comparator. No repeated GNU cross-build or RaWMoCS/GPMC WASM rebuild. Stage only the versioned adapter in the pinned QuPRS core and compile actual BrowserJob native and WASM. Preserve all 24 original captures and mismatches before strict cross-target replay; no relaxation of CNF matching or inferred variable renaming. The previous descriptor harness is preserved in git history, not repeated by this gate.

W2_OFFICIAL_CIRCUIT_REPLAY_PASS requires actual circuit capture and matched verdict replay, including failure controls and RR-only UNKNOWN. Prior HH mismatch remains HOLD until evidence resolves it. W3/W4 remain separate; GPMC default unchanged, no site deployment.
