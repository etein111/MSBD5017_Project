#!/bin/bash
#SBATCH --job-name=i1-llm-replay
#SBATCH --partition=normal
#SBATCH --account=mscbdtspod2026
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gpus=1
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/mscbdtspod2026/cyeah/m5017/outputs/i1_llm_%j.out

# I1 full-window replay with a real LLM: every cutoff, the model picks the plan.
#   IS B (52) -> OOS B (52) -> IS C reuse -> OOS C reuse -> eval.replay
# Same two-environment shape as a6.slurm (vLLM in `retool`, client in `m5017`).
set -uo pipefail

ROOT=/scratch/mscbdtspod2026/cyeah/m5017
CODE=$ROOT/code
MODEL=$ROOT/models/Qwen2.5-7B-Instruct
IS_DATA=$ROOT/runs/b1/is-dataset-v1
OOS_DATA=$ROOT/runs/b1/oos-dataset-v1
OUT=$ROOT/runs/replay-llm
PORT=8100
VLLM_LOG=$ROOT/logs/i1_llm_vllm_${SLURM_JOB_ID}.log

source /cm/shared/apps/Anaconda3/2023.09-0/etc/profile.d/conda.sh
export PYTHONNOUSERSITE=1

echo "host=$(hostname) job=${SLURM_JOB_ID}"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

cd "$CODE"

# ------------------------------------------------------------ CPU preflight
conda activate m5017
python scripts/preflight.py --slurm scripts/slurm/i1_llm_replay.slurm \
  || { echo "FATAL: preflight failed"; exit 1; }
conda deactivate

for path in "$IS_DATA" "$OOS_DATA" "$MODEL"; do
  [ -e "$path" ] || { echo "FATAL: missing $path"; exit 1; }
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
URL="http://127.0.0.1:$PORT/v1"
mkdir -p "$OUT"

echo "== IS B (LLM, 52 signals) =="
python scripts/pipeline/i1_replay_all.py \
  --dataset "$IS_DATA" --window is --config B --source llm \
  --model-url "$URL" --out "$OUT" --counter "$OUT/trials.json"
echo "IS B exit=$?"

echo "== OOS B (LLM, 52 signals) =="
python scripts/pipeline/i1_replay_all.py \
  --dataset "$OOS_DATA" --window oos --config B --source llm \
  --model-url "$URL" --out "$OUT" --counter "$OUT/trials.json"
echo "OOS B exit=$?"

echo "== IS C (reuse B) =="
python scripts/pipeline/i1_replay_all.py --reuse-b "$OUT" --window is --out "$OUT"
echo "IS C exit=$?"

echo "== OOS C (reuse B) =="
python scripts/pipeline/i1_replay_all.py --reuse-b "$OUT" --window oos --out "$OUT"
echo "OOS C exit=$?"

echo "== eval.replay =="
python -m eval.replay --runs "$OUT" --out "$OUT/eval"
RC=$?

kill $SERVER_PID 2>/dev/null
echo "i1-llm-replay exit=$RC"
exit $RC
