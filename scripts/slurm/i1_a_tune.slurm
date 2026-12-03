#!/bin/bash
#SBATCH --job-name=i1-a-and-tune
#SBATCH --partition=normal
#SBATCH --account=mscbdtspod2026
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gpus=1
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/mscbdtspod2026/cyeah/m5017/outputs/i1_a_%j.out

# Config A (free-text baseline) over both windows, then the agent-tuning loop.
#   IS A (52) -> OOS A (52) -> agent_tune (6 rounds on IS, freeze, report)
# vLLM in `retool`, client in `m5017`.
set -uo pipefail

ROOT=/scratch/mscbdtspod2026/cyeah/m5017
CODE=$ROOT/code
MODEL=$ROOT/models/Qwen2.5-7B-Instruct
IS_DATA=$ROOT/runs/b1/is-dataset-v1
OOS_DATA=$ROOT/runs/b1/oos-dataset-v1
OUT=$ROOT/runs/replay-llm
TUNE=$ROOT/runs/agent-tune
PORT=8101
VLLM_LOG=$ROOT/logs/i1_a_vllm_${SLURM_JOB_ID}.log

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
URL="http://127.0.0.1:$PORT/v1"
mkdir -p "$OUT" "$TUNE"

echo "== IS A (free text) =="
python scripts/pipeline/i1_replay_a.py --dataset "$IS_DATA" --window is --model-url "$URL" --out "$OUT"
echo "exit=$?"

echo "== OOS A (free text) =="
python scripts/pipeline/i1_replay_a.py --dataset "$OOS_DATA" --window oos --model-url "$URL" --out "$OUT"
echo "exit=$?"

echo "== agent tune (IS, 6 rounds) =="
python scripts/pipeline/agent_tune.py --dataset "$IS_DATA" --window is --asset WETH \
  --rounds 6 --model-url "$URL" --out "$TUNE"
RC=$?

kill $SERVER_PID 2>/dev/null
echo "i1-a-and-tune exit=$RC"
exit $RC
