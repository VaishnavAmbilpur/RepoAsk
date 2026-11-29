# Evaluation Results

| config | recall@5 | MRR | citation validity | route acc | faithfulness | avg calls | p50/p95 latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline (0.6/0.4 + readme) | 0.9167 | 0.6958 | not run | 1.0000 | not run | not run | not run |
| ablation: 0.5/0.5 + readme | 0.9167 | 0.6750 | not run | 1.0000 | not run | not run | not run |
| ablation: 0.7/0.3 + readme | 0.9167 | 0.6958 | not run | 1.0000 | not run | not run | not run |
| ablation: 0.6/0.4 no-readme | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| + retrieval tuning (0.7/0.3, no-readme, abstain=0.50) | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| keyword router (Phase E) | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| orchestrator (Phase E) | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| load sanity (T21: 20 concurrent cached asks, local, fake LLM, not production) | - | - | - | - | - | 0 (cached) | p95=1496.1ms |

## Design decisions and what failed

- **Semantic router:** skipped — keyword intent router already achieved `1.0000` route accuracy on Tier A, so a semantic router could not improve it and was not added.

- **0.5/0.5 weights:** tried, did not help (MRR dropped from 0.6958 to 0.6750).
- **README boost on overview queries:** tried, hurt MRR (0.6958 vs 0.7479 without boost) because it pushed README chunks above implementation files. Disabled by default (`README_BOOST=0`).
- **0.7/0.3 + abstain=0.50:** kept — preserves `abstain_precision=1.0000` and lifts `abstain_recall` to `0.7500` (whereas 0.6/0.4 at 0.50 dropped `abstain_precision` to 0.6000).
- **LRU index cache:** stores pre-normalized `float32` numpy matrix + BM25 per repo (max 3 repos), eliminating per-query JSON embedding parsing.
