# CUDA runtime is required for BGE-Code encoding in Step 03.
FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip python3-venv build-essential ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/bin/python3 /usr/local/bin/python

WORKDIR /app
COPY step_03_prefilter_features/requirements.txt /app/step_03_prefilter_features/requirements.txt
COPY step_04_prefilter_training/requirements.txt /app/step_04_prefilter_training/requirements.txt
COPY deployment/requirements.vertex.txt /app/deployment/requirements.vertex.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r /app/deployment/requirements.vertex.txt

COPY step_03_prefilter_features/src /app/step_03_prefilter_features/src
COPY step_04_prefilter_training/src /app/step_04_prefilter_training/src
COPY deployment/run_step03_vertex.py /app/deployment/run_step03_vertex.py
COPY deployment/run_step04_vertex.py /app/deployment/run_step04_vertex.py
COPY deployment/run_vertex.py /app/deployment/run_vertex.py

ENTRYPOINT ["python", "/app/deployment/run_vertex.py"]
