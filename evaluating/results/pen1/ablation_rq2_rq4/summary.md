# Evaluation summary: report RQ2-RQ4 additional analysis (components removed from LAVE) (pen1)

delta = M(A) - M(B); 95% CI from a paired group bootstrap (5,000 draws, seed 20261117); MCC of each model at its own threshold.

## Model metrics on the test split (AP / AUROC / MCC)

| Dataset | Model | AP | AUROC | MCC |
|---|---|---|---|---|
| devign | P_post | 0.69982 | 0.73527 | 0.34254 |
| devign | P_pre | 0.68492 | 0.71230 | 0.28126 |
| devign | RQ2_no_B2_flip_cue | 0.69968 | 0.73142 | 0.31173 |
| devign | RQ2_no_B2_nolabel_cue | 0.70354 | 0.73748 | 0.33853 |
| devign | RQ2_no_B2_rand_mean | 0.69992 | 0.73527 | 0.34858 |
| devign | RQ3_B2_replaced_by_B2_nocpg | 0.69707 | 0.72941 | 0.33547 |
| reveal | P_post | 0.46644 | 0.81067 | 0.40683 |
| reveal | P_pre | 0.33693 | 0.78393 | 0.33676 |
| reveal | RQ2_no_B2_flip_cue | 0.39846 | 0.79507 | 0.36347 |
| reveal | RQ2_no_B2_nolabel_cue | 0.45861 | 0.81146 | 0.40329 |
| reveal | RQ2_no_B2_rand_mean | 0.46648 | 0.81069 | 0.39450 |
| reveal | RQ3_B2_replaced_by_B2_nocpg | 0.42196 | 0.79642 | 0.37027 |

## Comparisons

| Comparison (A - B) | Dataset | dAP [95% CI] | dAUROC [95% CI] | dMCC [95% CI] | Report match |
|---|---|---|---|---|---|
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | devign | +0.0001 [-0.0090; +0.0092] | +0.0039 [-0.0030; +0.0107] | +0.0308 [-0.0056; +0.0652] | - |
| LAVE - LAVE without the B2-flip score and the B2 - B2-flip signal | reveal | +0.0680 [+0.0390; +0.0959] | +0.0156 [+0.0040; +0.0271] | +0.0434 [+0.0032; +0.0829] | - |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | devign | -0.0037 [-0.0093; +0.0010] | -0.0022 [-0.0051; +0.0008] | +0.0040 [-0.0110; +0.0187] | - |
| LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal | reveal | +0.0078 [-0.0106; +0.0226] | -0.0008 [-0.0094; +0.0071] | +0.0035 [-0.0291; +0.0333] | - |
| LAVE - LAVE without the mean B2-rand score | devign | -0.0001 [-0.0006; +0.0004] | +0.0000 [-0.0004; +0.0004] | -0.0060 [-0.0165; +0.0043] | - |
| LAVE - LAVE without the mean B2-rand score | reveal | -0.0000 [-0.0007; +0.0007] | -0.0000 [-0.0006; +0.0006] | +0.0123 [+0.0003; +0.0234] | - |
| LAVE - LAVE with B2 replaced by B2_nocpg | devign | +0.0028 [-0.0083; +0.0139] | +0.0059 [-0.0014; +0.0131] | +0.0071 [-0.0185; +0.0321] | - |
| LAVE - LAVE with B2 replaced by B2_nocpg | reveal | +0.0445 [+0.0049; +0.0801] | +0.0142 [+0.0013; +0.0276] | +0.0366 [+0.0040; +0.0710] | - |
| LAVE (P_post) - PQVE (P_pre) | devign | +0.0149 [-0.0027; +0.0327] | +0.0230 [+0.0099; +0.0367] | +0.0613 [+0.0275; +0.0941] | - |
| LAVE (P_post) - PQVE (P_pre) | reveal | +0.1295 [+0.0833; +0.1713] | +0.0267 [+0.0066; +0.0467] | +0.0701 [+0.0227; +0.1174] | - |
