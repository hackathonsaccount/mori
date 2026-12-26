# MORI benchmark report

Generated: 2026-12-26T13:06:21+00:00 · MORI 3.0.0 · Python 3.12.16 · macOS-27.0-arm64-arm-64bit · 6 CPUs

Note: MORI 3.0 regression rerun of the MORI 2.0 benchmark protocol (2026-12-26)

All numbers below come from a real execution of every method on the same 500 test cases (48 goals × visible / development / public / holdout / heldout / adversarial suites). Unavailable methods are reported as unavailable, never replaced with estimates.

## Headline

| Method | Goals verified | Certified latent / composed | Tests passed | Proposals → bound plans | Visible-only successes | Avg. search / generation | Total wall time |
|---|---:|---:|---:|---:|---:|---:|---:|
| MORI | 48/48 | 4 / 14 | 500/500 (100.0%) | 57 → 57 | 0 | 3.1 ms | 34.62 s |
| Manual composition | 48/48 | — | 500/500 (100.0%) | 48 → 48 | 0 | 0.0 ms | 13.23 s |
| Surface graph search | 42/48 | — | 438/500 (87.6%) | 51 → 49 | 0 | 2.9 ms | 9.30 s |
| LLM tool selection | unavailable | — | — | — | — | — | — |
| Workflow orchestration | 34/48 | — | 354/500 (70.8%) | 48 → 40 | 0 | 3.5 ms | 6.72 s |
| Coding agent | unavailable | — | — | — | — | — | — |

## Per-goal results

| Goal | Method | Verified | Tests passed | Visible | Development | Public | Holdout | Held-out | Adversarial | Classification | Search / generation | Total |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| Battery peak-shaving | MORI | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | latent | 39.8 ms | 3.97 s |
| Battery peak-shaving | Manual composition | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 0.0 ms | 1.93 s |
| Battery peak-shaving | Surface graph search | no | 0/11 | 0/3 | — | — | 0/4 | — | 0/4 | rejected | 10.7 ms | 139.0 ms |
| Battery peak-shaving | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Battery peak-shaving | Workflow orchestration | no | 0/11 | 0/3 | — | — | 0/4 | — | 0/4 | rejected | 13.1 ms | 13.1 ms |
| Battery peak-shaving | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel under budget | MORI | yes | 10/10 | 3/3 | — | — | 4/4 | — | 3/3 | latent | 6.5 ms | 528.0 ms |
| Feature panel under budget | Manual composition | yes | 10/10 | 3/3 | — | — | 4/4 | — | 3/3 | verified | 0.0 ms | 282.0 ms |
| Feature panel under budget | Surface graph search | no | 0/10 | 0/3 | — | — | 0/4 | — | 0/3 | rejected | 8.2 ms | 367.6 ms |
| Feature panel under budget | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel under budget | Workflow orchestration | no | 0/10 | 0/3 | — | — | 0/4 | — | 0/3 | rejected | 6.3 ms | 157.1 ms |
| Feature panel under budget | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor coupling diagnosis | MORI | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | composed | 5.5 ms | 2.04 s |
| Sensor coupling diagnosis | Manual composition | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 0.0 ms | 2.14 s |
| Sensor coupling diagnosis | Surface graph search | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 10.3 ms | 1.04 s |
| Sensor coupling diagnosis | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor coupling diagnosis | Workflow orchestration | no | 0/11 | 0/3 | — | — | 0/4 | — | 0/4 | rejected | 6.8 ms | 267.9 ms |
| Sensor coupling diagnosis | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment recovery | MORI | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | composed | 11.7 ms | 663.7 ms |
| Duplicate payment recovery | Manual composition | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 0.0 ms | 182.2 ms |
| Duplicate payment recovery | Surface graph search | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 10.2 ms | 190.2 ms |
| Duplicate payment recovery | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment recovery | Workflow orchestration | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 18.2 ms | 181.2 ms |
| Duplicate payment recovery | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Typed CSV ingest | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 403.5 ms |
| Typed CSV ingest | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 87.4 ms |
| Typed CSV ingest | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.4 ms | 89.3 ms |
| Typed CSV ingest | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Typed CSV ingest | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.3 ms | 96.0 ms |
| Typed CSV ingest | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV exact dedupe | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.8 ms | 441.2 ms |
| CSV exact dedupe | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 160.8 ms |
| CSV exact dedupe | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.1 ms | 130.2 ms |
| CSV exact dedupe | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV exact dedupe | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 1.9 ms | 178.4 ms |
| CSV exact dedupe | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV canonical sort | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.1 ms | 612.6 ms |
| CSV canonical sort | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 95.2 ms |
| CSV canonical sort | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.5 ms | 96.6 ms |
| CSV canonical sort | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV canonical sort | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.5 ms | 90.2 ms |
| CSV canonical sort | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Text normalisation | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 365.8 ms |
| Text normalisation | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 84.0 ms |
| Text normalisation | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.2 ms | 87.3 ms |
| Text normalisation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Text normalisation | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.3 ms | 90.3 ms |
| Text normalisation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Edit-distance similarity | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 370.1 ms |
| Edit-distance similarity | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 88.1 ms |
| Edit-distance similarity | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.8 ms | 83.2 ms |
| Edit-distance similarity | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Edit-distance similarity | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.3 ms | 84.0 ms |
| Edit-distance similarity | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Top-k selection | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 346.7 ms |
| Top-k selection | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 82.2 ms |
| Top-k selection | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.6 ms | 80.9 ms |
| Top-k selection | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Top-k selection | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.2 ms | 1.2 ms |
| Top-k selection | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| OLS regression | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.7 ms | 372.1 ms |
| OLS regression | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 82.7 ms |
| OLS regression | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.2 ms | 91.7 ms |
| OLS regression | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| OLS regression | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.3 ms | 85.6 ms |
| OLS regression | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Ridge regression | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.6 ms | 359.4 ms |
| Ridge regression | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 82.2 ms |
| Ridge regression | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.9 ms | 91.3 ms |
| Ridge regression | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Ridge regression | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.2 ms | 88.0 ms |
| Ridge regression | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Bootstrap mean CI | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 412.0 ms |
| Bootstrap mean CI | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 115.1 ms |
| Bootstrap mean CI | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.7 ms | 105.1 ms |
| Bootstrap mean CI | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Bootstrap mean CI | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.2 ms | 105.9 ms |
| Bootstrap mean CI | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Pearson correlation | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.8 ms | 1.72 s |
| Pearson correlation | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 656.1 ms |
| Pearson correlation | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.9 ms | 815.0 ms |
| Pearson correlation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Pearson correlation | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.4 ms | 769.2 ms |
| Pearson correlation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Spearman correlation | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.8 ms | 2.36 s |
| Spearman correlation | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 895.9 ms |
| Spearman correlation | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.9 ms | 741.2 ms |
| Spearman correlation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Spearman correlation | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.2 ms | 687.1 ms |
| Spearman correlation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Histogram | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 383.7 ms |
| Histogram | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 81.1 ms |
| Histogram | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.8 ms | 83.6 ms |
| Histogram | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Histogram | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.3 ms | 92.6 ms |
| Histogram | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| FFT peak spectrum | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 381.1 ms |
| FFT peak spectrum | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 77.3 ms |
| FFT peak spectrum | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.8 ms | 166.2 ms |
| FFT peak spectrum | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| FFT peak spectrum | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 2.3 ms | 106.5 ms |
| FFT peak spectrum | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Moving average | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 414.0 ms |
| Moving average | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 95.3 ms |
| Moving average | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.7 ms | 91.5 ms |
| Moving average | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Moving average | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 1.5 ms | 1.5 ms |
| Moving average | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Column z-scoring | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 2.5 ms | 370.6 ms |
| Column z-scoring | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 172.4 ms |
| Column z-scoring | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.4 ms | 107.2 ms |
| Column z-scoring | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Column z-scoring | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.2 ms | 1.2 ms |
| Column z-scoring | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| PCA projection | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 411.3 ms |
| PCA projection | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 92.1 ms |
| PCA projection | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.9 ms | 86.3 ms |
| PCA projection | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| PCA projection | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.1 ms | 93.0 ms |
| PCA projection | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| K-means clustering | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 434.8 ms |
| K-means clustering | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 149.3 ms |
| K-means clustering | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.7 ms | 175.2 ms |
| K-means clustering | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| K-means clustering | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.6 ms | 175.6 ms |
| K-means clustering | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Cargo load planning | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.7 ms | 574.8 ms |
| Cargo load planning | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 227.2 ms |
| Cargo load planning | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 2.3 ms | 265.8 ms |
| Cargo load planning | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Cargo load planning | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 3.1 ms | 132.6 ms |
| Cargo load planning | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent budget selection | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified_uncertified | 0.6 ms | 443.8 ms |
| Latent budget selection | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 95.9 ms |
| Latent budget selection | Surface graph search | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 0.3 ms | 0.3 ms |
| Latent budget selection | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent budget selection | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 1.1 ms | 1.1 ms |
| Latent budget selection | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Viterbi HMM decoding | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 574.4 ms |
| Viterbi HMM decoding | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 131.0 ms |
| Viterbi HMM decoding | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.8 ms | 107.2 ms |
| Viterbi HMM decoding | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Viterbi HMM decoding | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.7 ms | 113.0 ms |
| Viterbi HMM decoding | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent layered path solver | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified_uncertified | 1.1 ms | 422.5 ms |
| Latent layered path solver | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 95.7 ms |
| Latent layered path solver | Surface graph search | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 0.4 ms | 0.4 ms |
| Latent layered path solver | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent layered path solver | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.5 ms | 1.5 ms |
| Latent layered path solver | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Weighted interval scheduling | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.6 ms | 504.9 ms |
| Weighted interval scheduling | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 104.8 ms |
| Weighted interval scheduling | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.0 ms | 105.1 ms |
| Weighted interval scheduling | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Weighted interval scheduling | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.3 ms | 106.2 ms |
| Weighted interval scheduling | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Battery peak-shaving (extended) | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | latent | 23.8 ms | 3.03 s |
| Battery peak-shaving (extended) | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 1.80 s |
| Battery peak-shaving (extended) | Surface graph search | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 13.7 ms | 149.3 ms |
| Battery peak-shaving (extended) | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Battery peak-shaving (extended) | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 11.5 ms | 11.5 ms |
| Battery peak-shaving (extended) | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Budget policy validation | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 359.6 ms |
| Budget policy validation | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 106.7 ms |
| Budget policy validation | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 3.6 ms | 126.8 ms |
| Budget policy validation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Budget policy validation | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.4 ms | 93.6 ms |
| Budget policy validation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature catalogue build | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.6 ms | 426.4 ms |
| Feature catalogue build | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 89.3 ms |
| Feature catalogue build | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.1 ms | 138.0 ms |
| Feature catalogue build | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature catalogue build | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 2.1 ms | 105.1 ms |
| Feature catalogue build | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Selection problem build | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.2 ms | 390.5 ms |
| Selection problem build | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 100.3 ms |
| Selection problem build | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.8 ms | 121.5 ms |
| Selection problem build | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Selection problem build | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.8 ms | 142.7 ms |
| Selection problem build | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Optimal feature panel | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | latent | 0.9 ms | 391.0 ms |
| Optimal feature panel | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 95.3 ms |
| Optimal feature panel | Surface graph search | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 0.4 ms | 0.4 ms |
| Optimal feature panel | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Optimal feature panel | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 2.0 ms | 2.0 ms |
| Optimal feature panel | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel certificate | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 2.2 ms | 379.4 ms |
| Feature panel certificate | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 86.4 ms |
| Feature panel certificate | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.1 ms | 84.4 ms |
| Feature panel certificate | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel certificate | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.1 ms | 90.2 ms |
| Feature panel certificate | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor log parsing | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 2.2 ms | 457.8 ms |
| Sensor log parsing | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 98.4 ms |
| Sensor log parsing | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.9 ms | 100.4 ms |
| Sensor log parsing | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor log parsing | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 3.5 ms | 115.1 ms |
| Sensor log parsing | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor resampling | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.3 ms | 469.9 ms |
| Sensor resampling | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 115.5 ms |
| Sensor resampling | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.2 ms | 123.2 ms |
| Sensor resampling | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor resampling | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.8 ms | 113.3 ms |
| Sensor resampling | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Detrend and z-score channels | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 2.8 ms | 466.6 ms |
| Detrend and z-score channels | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 122.7 ms |
| Detrend and z-score channels | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.9 ms | 137.4 ms |
| Detrend and z-score channels | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Detrend and z-score channels | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 2.6 ms | 129.8 ms |
| Detrend and z-score channels | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor lag scan | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.6 ms | 445.1 ms |
| Sensor lag scan | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 139.7 ms |
| Sensor lag scan | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.5 ms | 140.4 ms |
| Sensor lag scan | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor lag scan | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 4.4 ms | 143.1 ms |
| Sensor lag scan | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Surrogate coupling report | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 5.1 ms | 2.28 s |
| Surrogate coupling report | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 652.9 ms |
| Surrogate coupling report | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 15.4 ms | 1.34 s |
| Surrogate coupling report | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Surrogate coupling report | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 8.8 ms | 719.4 ms |
| Surrogate coupling report | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest route between cities | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.6 ms | 492.1 ms |
| Shortest route between cities | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 129.6 ms |
| Shortest route between cities | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.8 ms | 141.4 ms |
| Shortest route between cities | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest route between cities | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.6 ms | 110.8 ms |
| Shortest route between cities | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest rail itinerary | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 723.8 ms |
| Shortest rail itinerary | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 137.9 ms |
| Shortest rail itinerary | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.0 ms | 114.3 ms |
| Shortest rail itinerary | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest rail itinerary | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.9 ms | 110.5 ms |
| Shortest rail itinerary | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest task dependency path | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.6 ms | 430.1 ms |
| Shortest task dependency path | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 166.2 ms |
| Shortest task dependency path | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.9 ms | 138.3 ms |
| Shortest task dependency path | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest task dependency path | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 3.9 ms | 150.5 ms |
| Shortest task dependency path | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Account equivalence groups | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.9 ms | 464.5 ms |
| Account equivalence groups | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 136.7 ms |
| Account equivalence groups | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.0 ms | 139.7 ms |
| Account equivalence groups | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Account equivalence groups | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 3.8 ms | 111.3 ms |
| Account equivalence groups | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Alias equivalence groups | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.9 ms | 423.3 ms |
| Alias equivalence groups | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 98.2 ms |
| Alias equivalence groups | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.8 ms | 95.4 ms |
| Alias equivalence groups | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Alias equivalence groups | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.3 ms | 96.0 ms |
| Alias equivalence groups | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Audit policy validation | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 444.0 ms |
| Audit policy validation | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 104.8 ms |
| Audit policy validation | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.9 ms | 206.0 ms |
| Audit policy validation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Audit policy validation | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.5 ms | 112.5 ms |
| Audit policy validation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment ledger normalization | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.8 ms | 422.4 ms |
| Payment ledger normalization | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 106.8 ms |
| Payment ledger normalization | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.3 ms | 106.8 ms |
| Payment ledger normalization | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment ledger normalization | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.5 ms | 104.9 ms |
| Payment ledger normalization | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair blocking | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.2 ms | 407.4 ms |
| Payment pair blocking | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 109.9 ms |
| Payment pair blocking | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.6 ms | 108.8 ms |
| Payment pair blocking | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair blocking | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.0 ms | 108.3 ms |
| Payment pair blocking | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair scoring | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 2.4 ms | 492.5 ms |
| Payment pair scoring | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 293.1 ms |
| Payment pair scoring | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 6.5 ms | 131.1 ms |
| Payment pair scoring | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair scoring | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 6.9 ms | 162.0 ms |
| Payment pair scoring | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate policy classifier | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 8.7 ms | 778.4 ms |
| Duplicate policy classifier | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 124.6 ms |
| Duplicate policy classifier | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 5.7 ms | 144.2 ms |
| Duplicate policy classifier | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate policy classifier | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 3.0 ms | 115.1 ms |
| Duplicate policy classifier | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment audit report | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 11.4 ms | 570.4 ms |
| Duplicate payment audit report | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 132.7 ms |
| Duplicate payment audit report | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 14.1 ms | 171.9 ms |
| Duplicate payment audit report | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment audit report | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 16.8 ms | 154.1 ms |
| Duplicate payment audit report | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |

## Method boundaries

- **MORI** — Latent-aware typed planner + isolated validation + necessity certificate. Best-first typed search over surface and latent operator contracts, binding candidate DAGs and validating every candidate in a fresh isolated worker; surface-only closure, singleton check, validator mutation audit, fresh-worker replay and leave-one-out ablation produce a necessity certificate. *Boundary:* Uses the declared contracts and latent roles; never sees expected test outputs during planning or execution.
- **Manual composition** — Hand-authored valid plan per goal. A human expert who already knows the answer writes the valid plan by hand for each goal. It is validated on the same cases. Search time is zero because no search happens. *Boundary:* Upper-bound reference that encodes the answer; it is not an automated discovery method and has no certificate.
- **Surface graph search** — MORI planner with latent affordances disabled. The same typed best-first planner restricted to advertised surface contracts. Any plans it finds are executed and validated in the same isolated worker with the same validators. *Boundary:* Cannot use latent roles; for goals whose solution needs one, it can only propose advertised shortcuts.
- **LLM tool selection** — Local Ollama qwen3.5:4b selects an operator sequence from the full catalogue. A local Ollama model (qwen3.5:4b by default) receives the goal types and the full 55-operator catalogue (including latent roles) and returns a JSON operator sequence in three attempts. Each sequence is wired into a plan by a deterministic typed binder, then validated on all cases. *Boundary:* Small local model, not a frontier model. It only selects operator keys; a separate deterministic binder handles wiring and the same validators judge the result.
- **Workflow orchestration** — Greedy keyword/type chaining of advertised tools. Scores advertised tools (latent roles hidden) by text overlap with the goal request and type overlap with the required outputs, greedily chains type-compatible tools, binds the chain into a plan and validates it. *Boundary:* Semantic tool matching with greedy type chaining; no backtracking, no latent roles, no proof search.
- **Coding agent** — Local Ollama qwen3.5:4b writes a standalone solve(inputs) function. A local Ollama model receives a precise input/output specification per goal and writes standalone Python (`solve(inputs) -> dict`) in up to two attempts (up to 2400 generated tokens each, stopping early if an attempt verifies). Each attempt runs in a restricted subprocess (network disabled, writes denied, CPU and wall-clock limits) and is judged with the same goal validators on all cases. *Boundary:* Small local model asked to re-implement the algorithm from a specification, not to compose the library. Single-shot code generation with no REPL or test feedback; not a full agentic IDE. Generated code runs only inside the restricted baseline worker, never in MORI's engine.

## Provenance & caveats

- Local LLM baseline: Ollama at `http://127.0.0.1:11434`, model `qwen3.5:4b`, num_ctx 4096. Available at run time: False. This is a small local model, not a frontier model, so LLM numbers should not be read as state-of-the-art LLM tool-selection performance.
- `manual_predefined` is an upper-bound reference that encodes the answer; search time is zero by definition. It is not an automated method.
- Every plan produced by a plan-based baseline is executed and validated with the same isolated worker and the same validators used for MORI. The coding agent's Python code runs in a separate restricted worker and is judged by the same validators.
- MORI's certificate and necessity claims are relative to the declared 53-component library and the selected goal contracts; they are not claims of world-first novelty or general natural-language understanding.
- Hidden test expectations are never shown to any method, planner, executor or model prompt.
- Extended goals use explicit provenance splits: development and public cases are exposed contexts, while held-out and adversarial cases are hidden. Coding-agent rows without a declared specification remain honestly unavailable.

## Reproduction

```bash
uv run mori benchmark
# include the extended MORI 2.0 goal suite:
uv run mori benchmark --extended --skip-llm
# skip the local LLM baselines (reported as skipped, not as failures):
uv run mori benchmark --skip-llm
```
