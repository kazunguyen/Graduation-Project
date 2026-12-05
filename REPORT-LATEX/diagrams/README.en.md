# Diagram sources

[Tiếng Việt](README.md) | **English**

[Root README](../../README.en.md) · [Figures used in the thesis](../images/README.en.md)

Each diagram is a self-contained HTML file (embedded SVG), drawn following the conventions of the `diagram-design` skill
(the folder where the skill is installed on the machine, written `<diagram-design>` in the commands below). LaTeX does not read the HTML but the vector PDF
with the same name in `../images/`. To change a diagram: edit the HTML here, export the PDF again, then build the thesis.

| Diagram (HTML) | PDF used in the thesis | Where it is used |
|---|---|---|
| `grace_module_truy_xuat.html` | `images/grace_module_truy_xuat.pdf` | 2.2.4, demonstration retrieval module |
| `grace_module_cpg.html` | `images/grace_module_cpg.pdf` | 2.2.4, CPG extraction module |
| `grace_module_prompt.html` | `images/grace_module_prompt.pdf` | 2.2.4, LLM call module |
| `grace_quy_trinh.html` | `images/grace_quy_trinh.pdf` | 2.2.4, training and testing procedure |
| `logistic_pipeline.html` | `images/logistic_pipeline.pdf` | 2.3.2, steps of logistic regression |
| `grace_arm_prompt.html` | `images/grace_arm_prompt.pdf` | 5.1, how an arm is scored |
| `grace_b3_pool.html` | `images/grace_b3_pool.pdf` | 5.1, B3 demo pair pool |
| `grace_b3_demo.html` | `images/grace_b3_demo.pdf` | 5.1, B3 demo block |
| `eval_lock.html` | `images/eval_lock.pdf` | 4.3.2, choosing C and the threshold, then locking |
| `lave_pipeline.html` | `images/lave_pipeline.pdf` | 4.2, the LAVE pipeline on an example function |
| `lave_src34.html` | `images/lave_src34.pdf` | 4.3.1, building SRC-34 |

## Export the PDFs again

Needs Python and Playwright (`pip install playwright`, `playwright install chromium`). From the
`REPORT-LATEX` folder, replace `<ten>` with the name of the diagram:

```powershell
python <diagram-design>\scripts\export_pdf.py diagrams\<ten>.html images\<ten>.pdf
```

Check the layout before exporting:

```powershell
python <diagram-design>\scripts\self_check.py diagrams\<ten>.html
python <diagram-design>\scripts\verify_geometry.py diagrams\<ten>.html
```
