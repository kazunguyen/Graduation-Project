# GCloud deployment configuration

Set the values in `../.env.gcloud`; that local file is ignored by Git. Keep `.env.gcloud.example` as the tracked schema for the variables.

Do not put passwords, API keys, or a service-account JSON key in this file. Vertex AI should use your Google login locally and an attached service account when the job runs.

## Build and push the Vertex image

From the project root in Bash/WSL:

```bash
chmod +x deployment/build_and_push.sh deployment/upload_step03_input.sh
./deployment/build_and_push.sh
```

This uses Cloud Build, so Docker Desktop does not need to run locally. The `.gcloudignore` file excludes historical caches and local data from the build upload. The image contains code and dependencies only. Run `./deployment/upload_step03_input.sh` separately to copy the data to Cloud Storage before submitting the Vertex job.

The image contains Step 03 and Step 04 code/dependencies only. The image pins a CUDA-compatible PyTorch version because recent Transformers releases require PyTorch 2.5 or newer.

## Run Step 03 on Vertex GPU

```bash
chmod +x deployment/submit_step03_vertex.sh
./deployment/submit_step03_vertex.sh
```

The script creates one `n1-standard-4` + one NVIDIA T4 Custom Job by default, uses the uploaded Step 03 input, and writes outputs to a timestamped prefix in the configured bucket. Override those defaults by adding `VERTEX_MACHINE_TYPE`, `VERTEX_ACCELERATOR_TYPE`, and `VERTEX_ACCELERATOR_COUNT` to `.env.gcloud`.

## Run Step 04 training on Vertex CPU

Set this successful Step 03 prefix in the ignored `.env.gcloud` file:

```bash
STEP03_OUTPUT_URI=gs://grace-filter-grace-enhanced-2026/grace-filter/step_03/runs/20260929T152129Z
PREFILTER_MAX_SKIPPED_VULNERABILITIES=0
```

Then rebuild once and submit:

```bash
./deployment/build_and_push.sh
chmod +x deployment/submit_step04_vertex.sh
./deployment/submit_step04_vertex.sh
```

Step 04 uses CPU (`n1-standard-4`) by default, avoiding the T4 quota. It reuses the already-uploaded Step 03 data/artifacts, writes to `grace-filter/step_04/runs/<UTC timestamp>/`, and needs no additional upload.
