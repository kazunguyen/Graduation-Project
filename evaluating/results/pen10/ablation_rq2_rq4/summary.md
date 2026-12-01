# Evaluation summary: report RQ2-RQ4 additional analysis (components removed from LAVE) (pen10)

delta = M(A) - M(B); 95% CI from a paired group bootstrap (5,000 draws, seed 20261117); MCC of each model at its own threshold.

## Model metrics on the test split (AP / AUROC / MCC)

| Dataset | Model | AP | AUROC | MCC |
|---|---|---|---|---|
| devign | P_post | 0.71409 | 0.74133 | 0.32407 |
| devign | P_pre | 0.68492 | 0.71230 | 0.28126 |
| devign | RQ2_no_B2_flip_cue | 0.71097 | 0.73599 | 0.32720 |
| devign | RQ2_no_B2_nolabel_cue | 0.71428 | 0.74081 | 0.35336 |
| devign | RQ2_no_B2_rand_mean | 0.71423 | 0.74136 | 0.34908 |
| devign | RQ3_B2_replaced_by_B2_nocpg | 0.70506 | 0.73325 | 0.33856 |
| reveal | P_post | 0.44654 | 0.80899 | 0.37638 |
| reveal | P_pre | 0.33693 | 0.78393 | 0.33676 |
| reveal | RQ2_no_B2_flip_cue | 0.38236 | 0.79092 | 0.36368 |
| reveal | RQ2_no_B2_nolabel_cue | 0.44570 | 0.80673 | 0.37251 |
| reveal | RQ2_no_B2_rand_mean | 0.44654 | 0.80887 | 0.37736 |
| reveal | RQ3_B2_replaced_by_B2_nocpg | 0.40933 | 0.79813 | 0.35832 |

## Comparisons

| Comparison (A - B) | Dataset | dAP [95% CI] | dAUROC [95% CI] | dMCC [95% CI] | Report match |
|---|---|---|---|---|---|
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | devign | +0.0031 [-0.0037; +0.0099] | +0.0053 [+0.0002; +0.0105] | -0.0031 [-0.0439; +0.0354] | - |
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | reveal | +0.0642 [+0.0423; +0.0874] | +0.0181 [+0.0106; +0.0260] | +0.0127 [-0.0234; +0.0500] | - |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | devign | -0.0002 [-0.0022; +0.0018] | +0.0005 [-0.0010; +0.0020] | -0.0293 [-0.0553; -0.0031] | - |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | reveal | +0.0008 [-0.0034; +0.0050] | +0.0023 [-0.0001; +0.0047] | +0.0039 [-0.0146; +0.0203] | - |
| LAVE - LAVE without the mean B2-rand score | devign | -0.0001 [-0.0006; +0.0003] | -0.0000 [-0.0004; +0.0003] | -0.0250 [-0.0477; -0.0026] | - |
| LAVE - LAVE without the mean B2-rand score | reveal | +0.0000 [-0.0010; +0.0011] | +0.0001 [-0.0004; +0.0007] | -0.0010 [-0.0032; +0.0000] | - |
| LAVE - LAVE with B2 replaced by B2_nocpg | devign | +0.0090 [+0.0004; +0.0175] | +0.0081 [+0.0017; +0.0144] | -0.0145 [-0.0442; +0.0142] | - |
| LAVE - LAVE with B2 replaced by B2_nocpg | reveal | +0.0372 [+0.0095; +0.0684] | +0.0109 [-0.0006; +0.0208] | +0.0181 [-0.0187; +0.0569] | - |
| LAVE (P_post) - PQVE (P_pre) | devign | +0.0292 [+0.0150; +0.0434] | +0.0290 [+0.0182; +0.0401] | +0.0428 [+0.0106; +0.0735] | - |
| LAVE (P_post) - PQVE (P_pre) | reveal | +0.1096 [+0.0772; +0.1445] | +0.0251 [+0.0141; +0.0361] | +0.0396 [+0.0001; +0.0783] | - |
