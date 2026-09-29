# GCloud deployment configuration

Set the values in `../.env.gcloud`; that local file is ignored by Git. Keep `.env.gcloud.example` as the tracked schema for the variables.

Do not put passwords, API keys, or a service-account JSON key in this file. Vertex AI should use your Google login locally and an attached service account when the job runs.

## Build and push the Step 03 image

From the project root in Bash/WSL:

```bash
chmod +x deployment/build_and_push.sh deployment/upload_step03_input.sh
./deployment/build_and_push.sh
```

This uses Cloud Build, so Docker Desktop does not need to run locally. The `.gcloudignore` file excludes historical caches and local data from the build upload. The image contains code and dependencies only. Run `./deployment/upload_step03_input.sh` separately to copy the data to Cloud Storage before submitting the Vertex job.

## Run Step 03 on Vertex GPU

```bash
chmod +x deployment/submit_step03_vertex.sh
./deployment/submit_step03_vertex.sh
```

The script creates one `n1-standard-4` + one NVIDIA T4 Custom Job by default, uses the uploaded Step 03 input, and writes outputs to a timestamped prefix in the configured bucket. Override those defaults by adding `VERTEX_MACHINE_TYPE`, `VERTEX_ACCELERATOR_TYPE`, and `VERTEX_ACCELERATOR_COUNT` to `.env.gcloud`.
