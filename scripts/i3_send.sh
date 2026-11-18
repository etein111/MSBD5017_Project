#!/usr/bin/env zsh
# I3: sign and send one day's commitments. Run in your own terminal:
#   zsh scripts/i3_send.sh <day> <manifest-uri-base>          # dry run (default)
#   zsh scripts/i3_send.sh <day> <manifest-uri-base> --send   # really send
# The private key is only read from the env file and handed to cast; it is never printed.
set -euo pipefail
cd "$(dirname "$0")/.."
day=${1:?day, e.g. 2026-11-18}
base=${2:?manifest URI base, e.g. https://raw.githubusercontent.com/.../live}
source ~/.msbd5017/sepolia_deployer.env
# Mainnet head check before sending: Alchemy if configured, else public dRPC.
[[ -f ~/.msbd5017/mainnet_rpc.env ]] && source ~/.msbd5017/mainnet_rpc.env
export ETH_RPC_URL=${ETH_RPC_URL:-https://eth.drpc.org}
if [[ ${3:-} == --send ]]; then
  .venv/bin/python -m scripts.commit_live "runs/i3/$day" --manifest-uri-base "$base" \
    | tee "runs/i3/$day/commit_live.out.json"
else
  .venv/bin/python -m scripts.commit_live "runs/i3/$day" --manifest-uri-base "$base" --dry-run
fi
