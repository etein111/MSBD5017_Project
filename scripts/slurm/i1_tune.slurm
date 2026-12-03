#!/bin/bash
#SBATCH --job-name=i1-tune
#SBATCH --partition=normal
#SBATCH --account=mscbdtspod2026
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gpus=1
#SBATCH --time=00:40:00
#SBATCH --output=/scratch/mscbdtspod2026/cyeah/m5017/outputs/i1_tune_%j.out

# Agent loop: the model tunes (template, direction, theta) on IS, 6 rounds.
set -uo pipefail

ROOT=/scratch/mscbdtspod2026/cyeah/m5017
CODE=$ROOT/code
MODEL=$ROOT/models/Qwen2.5-7B-Instruct
IS_DATA=$ROOT/runs/b1/is-dataset-v1
TUNE=$ROOT/runs/agent-tune
PORT=8102
VLLM_LOG=$ROOT/logs/i1_tune_vllm_${SLURM_JOB_ID}.log

source /cm/shared/apps/Anaconda3/2023.09-0/etc/profile.d/conda.sh
export PYTHONNOUSERSITE=1

echo "host=$(hostname) job=${SLURM_JOB_ID}"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
cd "$CODE"

conda activate retool
python -m vllm.entrypoints.openai.api_server \
  --model "$MODEL" \
  --served-model-name qwen2.5-7b-instruct \
  --host 127.0.0.1 --port $PORT \
  --max-model-len 8192 \
  --gpu-memory-utilization 0.85 \
  --guided-decoding-backend xgrammar \
  > "$VLLM_LOG" 2>&1 &
SERVER_PID=$!

up=0
for _ in $(seq 1 90); do
  if curl -sf "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; then up=1; break; fi
  if ! kill -0 $SERVER_PID 2>/dev/null; then echo "FATAL: vllm down"; tail -60 "$VLLM_LOG"; exit 1; fi
  sleep 5
done
[ "$up" -eq 1 ] || { echo "FATAL: vllm timeout"; kill $SERVER_PID; exit 1; }
conda deactivate

conda activate m5017
export PYTHONNOUSERSITE=1
mkdir -p "$TUNE"

python scripts/pipeline/agent_tune.py --dataset "$IS_DATA" --window is --asset WETH \
  --rounds 6 --model-url "http://127.0.0.1:$PORT/v1" --out "$TUNE"
RC=$?

kill $SERVER_PID 2>/dev/null
echo "i1-tune exit=$RC"
exit $RC
