# Thesis figures

[Tiếng Việt](README.md) | **English**

[Root README](../../README.en.md) · [Diagram sources](../diagrams/README.en.md)

The UET logo (1200 x 1200 px) is uploaded to the root of the letX project as `UET_VNU_logo_highres.png`.
Copy in the repository: [`REPORT-LATEX/UET_VNU_logo_highres.png`](../UET_VNU_logo_highres.png).

Download source: https://cdn.haitrieu.com/wp-content/uploads/2021/10/Logo-DH-Cong-Nghe-UET.png
Source page: https://haitrieu.com/blogs/vector-logo-truong-dai-hoc-cong-nghe-uet/

`cover.tex` includes the image directly with `\includegraphics`. Do not use `\IfFileExists`, because on letX
this command does not see the uploaded file and always falls back to the alternative branch.
