# Evaluation summary: report RQ2-RQ4 additional analysis (components removed from LAVE) (pen1)

delta = M(A) - M(B); 95% CI from a paired group bootstrap (5,000 draws, seed 20261117); MCC at the PQVE threshold.

## Model metrics on the test split (AP / AUROC / MCC)

| Dataset | Model | AP | AUROC | MCC |
|---|---|---|---|---|
| devign | P_post | 0.70070 | 0.73847 | 0.35965 |
| devign | P_pre | 0.68448 | 0.71543 | 0.28681 |
| devign | RQ2_no_B2_flip_cue | 0.70059 | 0.73516 | 0.33776 |
| devign | RQ2_no_B2_nolabel_cue | 0.70368 | 0.74040 | 0.35733 |
| devign | RQ2_no_B2_rand_mean | 0.70072 | 0.73835 | 0.35443 |
| devign | RQ3_B2_replaced_by_B2_nocpg | 0.69550 | 0.73131 | 0.33863 |
| reveal | P_post | 0.46017 | 0.83688 | 0.42060 |
| reveal | P_pre | 0.33865 | 0.81252 | 0.35340 |
| reveal | RQ2_no_B2_flip_cue | 0.40575 | 0.82518 | 0.36216 |
| reveal | RQ2_no_B2_nolabel_cue | 0.47801 | 0.83850 | 0.40077 |
| reveal | RQ2_no_B2_rand_mean | 0.45881 | 0.83676 | 0.42469 |
| reveal | RQ3_B2_replaced_by_B2_nocpg | 0.41471 | 0.82098 | 0.37381 |

## Comparisons

| Comparison (A - B) | Dataset | dAP [95% CI] | dAUROC [95% CI] | dMCC [95% CI] | Report match |
|---|---|---|---|---|---|
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | devign | +0.0001 [-0.0094; +0.0096] | +0.0033 [-0.0035; +0.0103] | +0.0219 [+0.0000; +0.0433] | 1/24 |
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | reveal | +0.0544 [+0.0157; +0.0906] | +0.0117 [-0.0054; +0.0283] | +0.0584 [+0.0181; +0.1004] | 1/24 |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | devign | -0.0030 [-0.0083; +0.0017] | -0.0019 [-0.0050; +0.0010] | +0.0023 [-0.0103; +0.0150] | 0/24 |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | reveal | -0.0178 [-0.0530; +0.0200] | -0.0016 [-0.0164; +0.0119] | +0.0198 [-0.0104; +0.0500] | 0/24 |
| LAVE - LAVE without the mean B2-rand score | devign | -0.0000 [-0.0005; +0.0004] | +0.0001 [-0.0002; +0.0005] | +0.0052 [+0.0014; +0.0098] | 3/24 |
| LAVE - LAVE without the mean B2-rand score | reveal | +0.0014 [-0.0025; +0.0071] | +0.0001 [-0.0014; +0.0018] | -0.0041 [-0.0126; +0.0020] | 3/24 |
| LAVE - LAVE with B2 replaced by B2_nocpg | devign | +0.0052 [-0.0058; +0.0160] | +0.0072 [+0.0000; +0.0143] | +0.0210 [-0.0008; +0.0421] | 1/24 |
| LAVE - LAVE with B2 replaced by B2_nocpg | reveal | +0.0455 [+0.0117; +0.0809] | +0.0159 [-0.0004; +0.0323] | +0.0468 [+0.0100; +0.0846] | 1/24 |
| LAVE (P_post) - PQVE (P_pre) | devign | +0.0162 [-0.0016; +0.0341] | +0.0230 [+0.0101; +0.0366] | +0.0728 [+0.0408; +0.1044] | 6/30 |
| LAVE (P_post) - PQVE (P_pre) | reveal | +0.1215 [+0.0687; +0.1716] | +0.0244 [+0.0020; +0.0475] | +0.0672 [+0.0140; +0.1180] | 6/30 |
