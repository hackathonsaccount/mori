# MORI benchmark report

Generated: 2026-12-19T11:43:48+00:00 · MORI 0.1.0 · Python 3.12.16 · macOS-27.0-arm64-arm-64bit · 6 CPUs

Note: MORI 2.0 full extended deterministic benchmark; LLM and coding-agent baselines skipped because no local Ollama runtime/frontier API access was available.

All numbers below come from a real execution of every method on the same 500 test cases (48 goals × visible / development / public / holdout / heldout / adversarial suites). Unavailable methods are reported as unavailable, never replaced with estimates.

## Headline

| Method | Goals verified | Certified latent / composed | Tests passed | Proposals → bound plans | Visible-only successes | Avg. search / generation | Total wall time |
|---|---:|---:|---:|---:|---:|---:|---:|
| MORI | 48/48 | 4 / 14 | 500/500 (100.0%) | 57 → 57 | 0 | 2.5 ms | 38.45 s |
| Manual composition | 48/48 | — | 500/500 (100.0%) | 48 → 48 | 0 | 0.0 ms | 10.93 s |
| Surface graph search | 42/48 | — | 438/500 (87.6%) | 51 → 49 | 0 | 2.4 ms | 9.01 s |
| LLM tool selection | unavailable | — | — | — | — | — | — |
| Workflow orchestration | 34/48 | — | 354/500 (70.8%) | 48 → 40 | 0 | 3.9 ms | 14.68 s |
| Coding agent | unavailable | — | — | — | — | — | — |

## Per-goal results

| Goal | Method | Verified | Tests passed | Visible | Development | Public | Holdout | Held-out | Adversarial | Classification | Search / generation | Total |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| Battery peak-shaving | MORI | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | latent | 14.9 ms | 2.71 s |
| Battery peak-shaving | Manual composition | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 0.0 ms | 988.4 ms |
| Battery peak-shaving | Surface graph search | no | 0/11 | 0/3 | — | — | 0/4 | — | 0/4 | rejected | 9.4 ms | 133.5 ms |
| Battery peak-shaving | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Battery peak-shaving | Workflow orchestration | no | 0/11 | 0/3 | — | — | 0/4 | — | 0/4 | rejected | 9.0 ms | 9.0 ms |
| Battery peak-shaving | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel under budget | MORI | yes | 10/10 | 3/3 | — | — | 4/4 | — | 3/3 | latent | 5.4 ms | 394.9 ms |
| Feature panel under budget | Manual composition | yes | 10/10 | 3/3 | — | — | 4/4 | — | 3/3 | verified | 0.0 ms | 82.9 ms |
| Feature panel under budget | Surface graph search | no | 0/10 | 0/3 | — | — | 0/4 | — | 0/3 | rejected | 2.3 ms | 74.2 ms |
| Feature panel under budget | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel under budget | Workflow orchestration | no | 0/10 | 0/3 | — | — | 0/4 | — | 0/3 | rejected | 4.3 ms | 76.8 ms |
| Feature panel under budget | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor coupling diagnosis | MORI | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | composed | 3.6 ms | 1.35 s |
| Sensor coupling diagnosis | Manual composition | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 0.0 ms | 459.1 ms |
| Sensor coupling diagnosis | Surface graph search | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 5.0 ms | 653.7 ms |
| Sensor coupling diagnosis | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor coupling diagnosis | Workflow orchestration | no | 0/11 | 0/3 | — | — | 0/4 | — | 0/4 | rejected | 4.1 ms | 159.7 ms |
| Sensor coupling diagnosis | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment recovery | MORI | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | composed | 6.9 ms | 510.8 ms |
| Duplicate payment recovery | Manual composition | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 0.0 ms | 181.5 ms |
| Duplicate payment recovery | Surface graph search | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 13.7 ms | 247.0 ms |
| Duplicate payment recovery | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment recovery | Workflow orchestration | yes | 11/11 | 3/3 | — | — | 4/4 | — | 4/4 | verified | 21.4 ms | 257.9 ms |
| Duplicate payment recovery | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Typed CSV ingest | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.6 ms | 446.7 ms |
| Typed CSV ingest | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 70.1 ms |
| Typed CSV ingest | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.7 ms | 93.5 ms |
| Typed CSV ingest | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Typed CSV ingest | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.6 ms | 79.7 ms |
| Typed CSV ingest | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV exact dedupe | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.8 ms | 342.0 ms |
| CSV exact dedupe | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 69.9 ms |
| CSV exact dedupe | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.0 ms | 66.8 ms |
| CSV exact dedupe | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV exact dedupe | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 1.3 ms | 69.5 ms |
| CSV exact dedupe | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV canonical sort | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.8 ms | 287.2 ms |
| CSV canonical sort | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 81.7 ms |
| CSV canonical sort | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.0 ms | 70.0 ms |
| CSV canonical sort | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| CSV canonical sort | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.4 ms | 64.7 ms |
| CSV canonical sort | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Text normalisation | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 272.0 ms |
| Text normalisation | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 82.4 ms |
| Text normalisation | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.6 ms | 67.6 ms |
| Text normalisation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Text normalisation | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.1 ms | 63.7 ms |
| Text normalisation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Edit-distance similarity | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 269.6 ms |
| Edit-distance similarity | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 98.4 ms |
| Edit-distance similarity | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.7 ms | 71.1 ms |
| Edit-distance similarity | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Edit-distance similarity | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.8 ms | 66.9 ms |
| Edit-distance similarity | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Top-k selection | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 259.9 ms |
| Top-k selection | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 67.0 ms |
| Top-k selection | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.6 ms | 67.6 ms |
| Top-k selection | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Top-k selection | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.2 ms | 1.2 ms |
| Top-k selection | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| OLS regression | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.6 ms | 288.9 ms |
| OLS regression | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 64.6 ms |
| OLS regression | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.9 ms | 68.8 ms |
| OLS regression | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| OLS regression | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.2 ms | 70.6 ms |
| OLS regression | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Ridge regression | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.7 ms | 275.2 ms |
| Ridge regression | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 69.5 ms |
| Ridge regression | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.8 ms | 63.9 ms |
| Ridge regression | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Ridge regression | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.1 ms | 65.8 ms |
| Ridge regression | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Bootstrap mean CI | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 326.8 ms |
| Bootstrap mean CI | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 106.4 ms |
| Bootstrap mean CI | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.8 ms | 99.0 ms |
| Bootstrap mean CI | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Bootstrap mean CI | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.5 ms | 100.3 ms |
| Bootstrap mean CI | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Pearson correlation | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.6 ms | 2.58 s |
| Pearson correlation | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 900.7 ms |
| Pearson correlation | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.7 ms | 995.7 ms |
| Pearson correlation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Pearson correlation | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.3 ms | 1.67 s |
| Pearson correlation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Spearman correlation | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 2.4 ms | 4.31 s |
| Spearman correlation | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 1.05 s |
| Spearman correlation | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.8 ms | 795.2 ms |
| Spearman correlation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Spearman correlation | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.3 ms | 795.7 ms |
| Spearman correlation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Histogram | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 462.8 ms |
| Histogram | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 103.3 ms |
| Histogram | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.3 ms | 123.1 ms |
| Histogram | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Histogram | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.8 ms | 131.8 ms |
| Histogram | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| FFT peak spectrum | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.8 ms | 633.3 ms |
| FFT peak spectrum | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 146.7 ms |
| FFT peak spectrum | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.3 ms | 129.5 ms |
| FFT peak spectrum | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| FFT peak spectrum | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 2.0 ms | 129.4 ms |
| FFT peak spectrum | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Moving average | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 561.7 ms |
| Moving average | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 101.8 ms |
| Moving average | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.0 ms | 116.9 ms |
| Moving average | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Moving average | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 1.6 ms | 1.6 ms |
| Moving average | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Column z-scoring | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 598.0 ms |
| Column z-scoring | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 171.1 ms |
| Column z-scoring | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.6 ms | 206.9 ms |
| Column z-scoring | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Column z-scoring | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 2.4 ms | 2.4 ms |
| Column z-scoring | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| PCA projection | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.2 ms | 576.5 ms |
| PCA projection | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 151.1 ms |
| PCA projection | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.3 ms | 139.2 ms |
| PCA projection | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| PCA projection | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.6 ms | 145.4 ms |
| PCA projection | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| K-means clustering | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.7 ms | 609.0 ms |
| K-means clustering | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 124.0 ms |
| K-means clustering | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.2 ms | 202.3 ms |
| K-means clustering | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| K-means clustering | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.8 ms | 290.4 ms |
| K-means clustering | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Cargo load planning | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 1.1 ms | 1.03 s |
| Cargo load planning | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 440.5 ms |
| Cargo load planning | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.4 ms | 324.8 ms |
| Cargo load planning | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Cargo load planning | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 3.0 ms | 218.3 ms |
| Cargo load planning | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent budget selection | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified_uncertified | 1.5 ms | 988.9 ms |
| Latent budget selection | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 309.3 ms |
| Latent budget selection | Surface graph search | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 0.6 ms | 0.6 ms |
| Latent budget selection | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent budget selection | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 2.2 ms | 2.2 ms |
| Latent budget selection | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Viterbi HMM decoding | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.2 ms | 832.8 ms |
| Viterbi HMM decoding | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 193.9 ms |
| Viterbi HMM decoding | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.4 ms | 160.8 ms |
| Viterbi HMM decoding | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Viterbi HMM decoding | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.1 ms | 187.7 ms |
| Viterbi HMM decoding | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent layered path solver | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified_uncertified | 1.7 ms | 619.8 ms |
| Latent layered path solver | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 174.8 ms |
| Latent layered path solver | Surface graph search | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 0.5 ms | 0.6 ms |
| Latent layered path solver | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Latent layered path solver | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.5 ms | 1.5 ms |
| Latent layered path solver | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Weighted interval scheduling | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.9 ms | 814.4 ms |
| Weighted interval scheduling | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 205.7 ms |
| Weighted interval scheduling | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.4 ms | 1.17 s |
| Weighted interval scheduling | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Weighted interval scheduling | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 34.6 ms | 7.71 s |
| Weighted interval scheduling | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Battery peak-shaving (extended) | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | latent | 34.6 ms | 6.60 s |
| Battery peak-shaving (extended) | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 2.05 s |
| Battery peak-shaving (extended) | Surface graph search | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 12.4 ms | 195.2 ms |
| Battery peak-shaving (extended) | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Battery peak-shaving (extended) | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 11.7 ms | 11.7 ms |
| Battery peak-shaving (extended) | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Budget policy validation | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 386.1 ms |
| Budget policy validation | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 83.2 ms |
| Budget policy validation | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.8 ms | 82.9 ms |
| Budget policy validation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Budget policy validation | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.2 ms | 89.6 ms |
| Budget policy validation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature catalogue build | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 385.6 ms |
| Feature catalogue build | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 87.5 ms |
| Feature catalogue build | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.9 ms | 77.8 ms |
| Feature catalogue build | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature catalogue build | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.5 ms | 80.7 ms |
| Feature catalogue build | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Selection problem build | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.4 ms | 337.9 ms |
| Selection problem build | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 81.7 ms |
| Selection problem build | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.6 ms | 84.1 ms |
| Selection problem build | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Selection problem build | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.9 ms | 91.5 ms |
| Selection problem build | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Optimal feature panel | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | latent | 0.8 ms | 339.9 ms |
| Optimal feature panel | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 80.0 ms |
| Optimal feature panel | Surface graph search | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 0.4 ms | 0.4 ms |
| Optimal feature panel | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Optimal feature panel | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 1.7 ms | 1.7 ms |
| Optimal feature panel | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel certificate | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.0 ms | 336.9 ms |
| Feature panel certificate | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 80.6 ms |
| Feature panel certificate | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.8 ms | 85.8 ms |
| Feature panel certificate | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Feature panel certificate | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.0 ms | 80.9 ms |
| Feature panel certificate | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor log parsing | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 381.1 ms |
| Sensor log parsing | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 82.9 ms |
| Sensor log parsing | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.7 ms | 79.2 ms |
| Sensor log parsing | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor log parsing | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.2 ms | 77.8 ms |
| Sensor log parsing | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor resampling | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.7 ms | 365.1 ms |
| Sensor resampling | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 112.5 ms |
| Sensor resampling | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.2 ms | 112.0 ms |
| Sensor resampling | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor resampling | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.4 ms | 113.1 ms |
| Sensor resampling | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Detrend and z-score channels | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 1.7 ms | 436.8 ms |
| Detrend and z-score channels | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 157.0 ms |
| Detrend and z-score channels | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 4.2 ms | 139.0 ms |
| Detrend and z-score channels | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Detrend and z-score channels | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 4.2 ms | 161.2 ms |
| Detrend and z-score channels | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor lag scan | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 2.1 ms | 660.4 ms |
| Sensor lag scan | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 148.4 ms |
| Sensor lag scan | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.5 ms | 125.1 ms |
| Sensor lag scan | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Sensor lag scan | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 3.8 ms | 136.8 ms |
| Sensor lag scan | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Surrogate coupling report | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 6.7 ms | 1.97 s |
| Surrogate coupling report | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 579.4 ms |
| Surrogate coupling report | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 5.9 ms | 907.8 ms |
| Surrogate coupling report | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Surrogate coupling report | Workflow orchestration | no | 0/11 | — | 0/2 | 0/3 | — | 0/4 | 0/2 | rejected | 6.1 ms | 502.7 ms |
| Surrogate coupling report | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest route between cities | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.4 ms | 313.6 ms |
| Shortest route between cities | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 69.3 ms |
| Shortest route between cities | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.7 ms | 75.4 ms |
| Shortest route between cities | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest route between cities | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.1 ms | 75.2 ms |
| Shortest route between cities | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest rail itinerary | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.4 ms | 325.9 ms |
| Shortest rail itinerary | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 77.1 ms |
| Shortest rail itinerary | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.8 ms | 73.8 ms |
| Shortest rail itinerary | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest rail itinerary | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.4 ms | 78.0 ms |
| Shortest rail itinerary | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest task dependency path | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.5 ms | 305.8 ms |
| Shortest task dependency path | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 69.1 ms |
| Shortest task dependency path | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.6 ms | 69.3 ms |
| Shortest task dependency path | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Shortest task dependency path | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.1 ms | 85.0 ms |
| Shortest task dependency path | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Account equivalence groups | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 323.8 ms |
| Account equivalence groups | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 79.7 ms |
| Account equivalence groups | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.9 ms | 93.0 ms |
| Account equivalence groups | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Account equivalence groups | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 4.6 ms | 106.7 ms |
| Account equivalence groups | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Alias equivalence groups | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 0.7 ms | 397.4 ms |
| Alias equivalence groups | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 83.9 ms |
| Alias equivalence groups | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.0 ms | 79.3 ms |
| Alias equivalence groups | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Alias equivalence groups | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.9 ms | 81.0 ms |
| Alias equivalence groups | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Audit policy validation | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.5 ms | 336.2 ms |
| Audit policy validation | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 76.9 ms |
| Audit policy validation | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.8 ms | 72.0 ms |
| Audit policy validation | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Audit policy validation | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.2 ms | 72.1 ms |
| Audit policy validation | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment ledger normalization | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 0.7 ms | 344.5 ms |
| Payment ledger normalization | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 79.8 ms |
| Payment ledger normalization | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.0 ms | 103.2 ms |
| Payment ledger normalization | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment ledger normalization | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 1.4 ms | 86.1 ms |
| Payment ledger normalization | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair blocking | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.3 ms | 339.5 ms |
| Payment pair blocking | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 76.7 ms |
| Payment pair blocking | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.5 ms | 79.7 ms |
| Payment pair blocking | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair blocking | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 1.6 ms | 78.9 ms |
| Payment pair blocking | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair scoring | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 1.8 ms | 361.0 ms |
| Payment pair scoring | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 85.6 ms |
| Payment pair scoring | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 2.4 ms | 87.2 ms |
| Payment pair scoring | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Payment pair scoring | Workflow orchestration | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 4.8 ms | 92.1 ms |
| Payment pair scoring | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate policy classifier | MORI | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | composed | 4.3 ms | 405.8 ms |
| Duplicate policy classifier | Manual composition | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 0.0 ms | 89.7 ms |
| Duplicate policy classifier | Surface graph search | yes | 10/10 | — | 2/2 | 3/3 | — | 3/3 | 2/2 | verified | 5.5 ms | 108.4 ms |
| Duplicate policy classifier | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate policy classifier | Workflow orchestration | no | 0/10 | — | 0/2 | 0/3 | — | 0/3 | 0/2 | rejected | 2.5 ms | 87.5 ms |
| Duplicate policy classifier | Coding agent | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment audit report | MORI | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | composed | 7.5 ms | 455.2 ms |
| Duplicate payment audit report | Manual composition | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 0.0 ms | 103.8 ms |
| Duplicate payment audit report | Surface graph search | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 11.5 ms | 136.7 ms |
| Duplicate payment audit report | LLM tool selection | — | unavailable | — | — | — | — | — | — | unavailable | — | — |
| Duplicate payment audit report | Workflow orchestration | yes | 11/11 | — | 2/2 | 3/3 | — | 4/4 | 2/2 | verified | 15.1 ms | 116.3 ms |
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
