# GRACE ablation benchmark

This offline report does not establish causal attribution unless the pair differs in exactly one preregistered factor. Previously inspected test results are exploratory, not a fresh confirmatory evaluation.

Common target IDs across all supplied runs: **2604**

## Per-run results

| Run | n IDs | Valid | Coverage | F1 | MCC | Balanced accuracy | Always-0 F1 | Always-1 F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| control | 2604 | 2260 | 0.868 | 0.3699 | 0.0948 | 0.5407 | 0.0000 | 0.6131 |
  - vs always-0: paired ΔF1=0.3699, 95% CI [0.3381, 0.4010], McNemar p=0.246126.
  - vs always-1: paired ΔF1=-0.2432, 95% CI [-0.2761, -0.2087], McNemar p=2.77377e-12.
| treatment | 2604 | 2272 | 0.873 | 0.3644 | 0.0730 | 0.5318 | 0.0000 | 0.6151 |
  - vs always-0: paired ΔF1=0.3644, 95% CI [0.3338, 0.3942], McNemar p=0.768611.
  - vs always-1: paired ΔF1=-0.2506, 95% CI [-0.2845, -0.2185], McNemar p=2.43329e-10.

## Paired comparisons

Bootstrap intervals are percentile 95% intervals for metric deltas on the same record IDs. Model-vs-model comparisons use the intersection of valid predictions; trivial-baseline comparisons use each run's valid IDs. McNemar tests compare paired correctness disagreements.

### control − treatment

Common valid n=2144; exact McNemar p=0.181135.
- f1: Δ=0.0119, 95% bootstrap CI [-0.0100, 0.0341]
- mcc: Δ=0.0218, 95% bootstrap CI [-0.0084, 0.0529]
- balanced_accuracy: Δ=0.0092, 95% bootstrap CI [-0.0037, 0.0226]
