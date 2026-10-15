#!/usr/bin/env bash
set -euo pipefail
cd "$HOME/grace-codet5-task"
mkdir -p logs outputs
ready=0
for attempt in $(seq 1 90); do
  if nvidia-smi --query-gpu=name --format=csv,noheader > logs/gpu.txt 2>&1; then ready=1; break; fi
  sleep 10
done
if [ "$ready" != 1 ]; then echo 'NVIDIA driver did not become ready'; exit 1; fi
base_python=''
for candidate in /opt/conda/bin/python /opt/conda/envs/pytorch/bin/python /opt/pytorch/bin/python /usr/bin/python3 /usr/local/bin/python3; do
  if [ -x "$candidate" ] && "$candidate" -c "import torch; assert torch.cuda.is_available()"; then base_python="$candidate"; break; fi
done
if [ -z "$base_python" ]; then echo 'No CUDA-enabled image Python found'; exit 1; fi
"$base_python" -m venv --system-site-packages .venv
.venv/bin/python -m pip install --no-input transformers==5.5.3
.venv/bin/python -c "import torch; from transformers import AutoModelForSeq2SeqLM, RobertaTokenizer; assert torch.cuda.is_available(); print(torch.__version__, torch.cuda.get_device_name(0))"
printf '%s\n' "$base_python" > logs/base_python.txt
