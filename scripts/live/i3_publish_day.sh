#!/usr/bin/env zsh
# I3: publish one day's verifier bundles to the public data repo and print the
# manifest URI base to pass to scripts/i3_send.sh. The base is pinned to the
# commit SHA, so what a third party downloads is exactly what was committed.
#   zsh scripts/i3_publish_day.sh 2026-11-18
# DATA_REPO: local clone of arianaxinjie/msbd5017-data (default below).
set -euo pipefail
project=$(cd "$(dirname "$0")/.." && pwd)
repo=${DATA_REPO:-$HOME/Desktop/MSc/MSBD5017/publish/msbd5017-data}
day=${1:?day, e.g. 2026-11-18}
src=$project/runs/i3/$day
[[ -f $src/signals.json ]] || { echo "no signals.json in $src" >&2; exit 1; }

cd $repo
git pull --ff-only -q
dest=live/$day
mkdir -p $dest
rsync -a --delete $src/bundles/ $dest/bundles/
cp $src/signals.json $dest/signals.json   # the pre-commit summary, for reference
git add $dest
git commit -q -m "Publish the I3 live bundles for $day"
git push -q
sha=$(git rev-parse HEAD)
base=https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/$sha/live
first=$(ls $dest/bundles | head -1)
code=$(curl -s -o /dev/null -w '%{http_code}' $base/$day/bundles/$first/manifest.json)
echo "commit=$sha"
echo "base=$base"
echo "check $first/manifest.json -> HTTP $code"
