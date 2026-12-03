#!/bin/bash
#SBATCH --job-name=i1-gpu-demo
#SBATCH --partition=normal
#SBATCH --account=mscbdtspod2026
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gpus=1
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/mscbdtspod2026/cyeah/m5017/outputs/i1_%j.out

# I1 on real data and a real model: one replay cutoff, every step traced.
#
#   decode -> metrics table -> Qwen2.5-7B planner (guided JSON) -> executor
#          -> SignalRecord -> commitSignal arguments -> L0-L3 verifier
#
# The dataset comes from scripts/pipeline/i1_replay_from_dataset.py (cut from the
# published B7 release). Same two-environment shape as a6.slurm.
#
#   I1_DATASET=/scratch/.../runs/i1-real/dataset sbatch scripts/slurm/i1_gpu.slurm
set -uo pipefail

ROOT=/scratch/mscbdtspod2026/cyeah/m5017
CODE=$ROOT/code
MODEL=$ROOT/models/Qwen2.5-7B-Instruct

DATASET=${I1_DATASET:-$ROOT/runs/i1-real/dataset}
OUT=${I1_OUT:-$ROOT/runs/i1-gpu-demo}
CONFIG=${I1_CONFIG:-C}
ASSET=${I1_ASSET:-WETH}
LIMIT=${I1_LIMIT:-1}

PORT=8100
VLLM_LOG=$ROOT/logs/i1_vllm_${SLURM_JOB_ID}.log

source /cm/shared/apps/Anaconda3/2023.09-0/etc/profile.d/conda.sh
export PYTHONNOUSERSITE=1

echo "host=$(hostname) job=${SLURM_JOB_ID}"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

cd "$CODE"

# ------------------------------------------------------------ CPU preflight
conda activate m5017
python scripts/preflight.py --slurm scripts/slurm/i1_gpu.slurm \
  || { echo "FATAL: preflight failed"; exit 1; }
conda deactivate

for path in "$DATASET" "$MODEL"; do
  [ -e "$path" ] || { echo "FATAL: missing $path (set I1_DATASET)"; exit 1; }
done

# ------------------------------------------------------------------- vLLM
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
  if curl -sf "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; then
    echo "vllm server is up"; up=1; break
  fi
  if ! kill -0 $SERVER_PID 2>/dev/null; then
    echo "FATAL: vllm server exited during startup"; tail -60 "$VLLM_LOG"; exit 1
  fi
  sleep 5
done
if [ "$up" -ne 1 ]; then
  echo "FATAL: vllm server did not become healthy in 450s"; tail -60 "$VLLM_LOG"
  kill $SERVER_PID; exit 1
fi
conda deactivate

# --------------------------------------------------------------- pipeline
conda activate m5017
export PYTHONNOUSERSITE=1
python scripts/pipeline/i1_gpu_demo.py \
  --dataset "$DATASET" \
  --out "$OUT" \
  --config "$CONFIG" \
  --asset "$ASSET" \
  --limit "$LIMIT" \
  --model-url "http://127.0.0.1:$PORT/v1"
RC=$?

kill $SERVER_PID 2>/dev/null
echo "i1 demo exit=$RC"
echo "traces under $OUT/*/trace.jsonl"
exit $RC
