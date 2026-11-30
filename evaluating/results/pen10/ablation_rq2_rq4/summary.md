# Evaluation summary: report RQ2-RQ4 additional analysis (components removed from LAVE) (pen10)

delta = M(A) - M(B); 95% CI from a paired group bootstrap (5,000 draws, seed 20261117); MCC at the PQVE threshold.

## Model metrics on the test split (AP / AUROC / MCC)

| Dataset | Model | AP | AUROC | MCC |
|---|---|---|---|---|
| devign | P_post | 0.71390 | 0.74461 | 0.36100 |
| devign | P_pre | 0.68448 | 0.71543 | 0.28681 |
| devign | RQ2_no_B2_flip_cue | 0.71108 | 0.73961 | 0.34899 |
| devign | RQ2_no_B2_nolabel_cue | 0.71415 | 0.74387 | 0.36173 |
| devign | RQ2_no_B2_rand_mean | 0.71391 | 0.74452 | 0.35574 |
| devign | RQ3_B2_replaced_by_B2_nocpg | 0.70427 | 0.73526 | 0.33819 |
| reveal | P_post | 0.48433 | 0.84491 | 0.41651 |
| reveal | P_pre | 0.33865 | 0.81252 | 0.35340 |
| reveal | RQ2_no_B2_flip_cue | 0.39760 | 0.82403 | 0.37140 |
| reveal | RQ2_no_B2_nolabel_cue | 0.47644 | 0.83892 | 0.39765 |
| reveal | RQ2_no_B2_rand_mean | 0.47711 | 0.84525 | 0.42235 |
| reveal | RQ3_B2_replaced_by_B2_nocpg | 0.43793 | 0.83382 | 0.38597 |

## Comparisons

| Comparison (A - B) | Dataset | dAP [95% CI] | dAUROC [95% CI] | dMCC [95% CI] | Report match |
|---|---|---|---|---|---|
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | devign | +0.0028 [-0.0041; +0.0096] | +0.0050 [-0.0001; +0.0100] | +0.0120 [-0.0067; +0.0311] | 24/24 |
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | reveal | +0.0867 [+0.0512; +0.1232] | +0.0209 [+0.0088; +0.0333] | +0.0451 [+0.0031; +0.0873] | 24/24 |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | devign | -0.0002 [-0.0023; +0.0018] | +0.0007 [-0.0008; +0.0022] | -0.0007 [-0.0091; +0.0074] | 24/24 |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | reveal | +0.0079 [-0.0176; +0.0355] | +0.0060 [-0.0034; +0.0176] | +0.0189 [-0.0063; +0.0438] | 24/24 |
| LAVE - LAVE without the mean B2-rand score | devign | -0.0000 [-0.0004; +0.0004] | +0.0001 [-0.0003; +0.0004] | +0.0053 [+0.0007; +0.0101] | 24/24 |
| LAVE - LAVE without the mean B2-rand score | reveal | +0.0072 [-0.0074; +0.0232] | -0.0003 [-0.0044; +0.0035] | -0.0058 [-0.0278; +0.0144] | 24/24 |
| LAVE - LAVE with B2 replaced by B2_nocpg | devign | +0.0096 [+0.0009; +0.0181] | +0.0093 [+0.0031; +0.0156] | +0.0228 [+0.0032; +0.0421] | 24/24 |
| LAVE - LAVE with B2 replaced by B2_nocpg | reveal | +0.0464 [+0.0143; +0.0807] | +0.0111 [+0.0014; +0.0206] | +0.0305 [+0.0003; +0.0608] | 24/24 |
| LAVE (P_post) - PQVE (P_pre) | devign | +0.0294 [+0.0149; +0.0439] | +0.0292 [+0.0186; +0.0400] | +0.0742 [+0.0452; +0.1031] | 30/30 |
| LAVE (P_post) - PQVE (P_pre) | reveal | +0.1457 [+0.0976; +0.1949] | +0.0324 [+0.0123; +0.0527] | +0.0631 [+0.0128; +0.1129] | 30/30 |
