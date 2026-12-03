#!/bin/bash
#SBATCH --job-name=a6-prompt-ablation
#SBATCH --partition=normal
#SBATCH --account=mscbdtspod2026
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gpus=1
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/mscbdtspod2026/cyeah/m5017/outputs/a6_%j.out

# A6 precondition: 3 prompt variants x N guided samples, same two-environment
# shape as a4.slurm (vLLM in `retool`, client in `m5017`). ~60-72 samples.
set -uo pipefail

ROOT=/scratch/mscbdtspod2026/cyeah/m5017
MODEL=$ROOT/models/Qwen2.5-7B-Instruct
PORT=8100
LOG=$ROOT/logs/a6_vllm_${SLURM_JOB_ID}.log

source /cm/shared/apps/Anaconda3/2023.09-0/etc/profile.d/conda.sh
export PYTHONNOUSERSITE=1

echo "host=$(hostname) job=${SLURM_JOB_ID}"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

conda activate retool
python -m vllm.entrypoints.openai.api_server \
  --model "$MODEL" \
  --served-model-name qwen2.5-7b-instruct \
  --host 127.0.0.1 --port $PORT \
  --max-model-len 8192 \
  --gpu-memory-utilization 0.85 \
  --guided-decoding-backend xgrammar \
  > "$LOG" 2>&1 &
SERVER_PID=$!

up=0
for _ in $(seq 1 90); do
  if curl -sf "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; then
    echo "vllm server is up"; up=1; break
  fi
  if ! kill -0 $SERVER_PID 2>/dev/null; then
    echo "FATAL: vllm server exited during startup"; tail -60 "$LOG"; exit 1
  fi
  sleep 5
done
if [ "$up" -ne 1 ]; then
  echo "FATAL: vllm server did not become healthy in 450s"; tail -60 "$LOG"; kill $SERVER_PID; exit 1
fi

conda deactivate
conda activate m5017
export PYTHONNOUSERSITE=1
cd "$ROOT/code"
VLLM_BASE_URL="http://127.0.0.1:$PORT/v1" python scripts/experiments/a6_ablation.py
RC=$?

kill $SERVER_PID 2>/dev/null
echo "ablation exit=$RC"
exit $RC
