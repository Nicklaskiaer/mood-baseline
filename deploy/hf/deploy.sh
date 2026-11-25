#!/usr/bin/env bash
# Deploy the app to a Hugging Face Space: deploy/hf/deploy.sh <user>/<space>   (needs `hf auth login`)
# The replayed features come from a public Kaggle dataset, so they ship inside the Space.
set -euo pipefail
SPACE=${1:?usage: deploy.sh <user>/<space>}
ROOT=$(git rev-parse --show-toplevel)
HF=${HF:-hf}
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

cd "$ROOT"
git ls-files app src config data/personas pyproject.toml | while read -r f; do
  mkdir -p "$STAGE/$(dirname "$f")"; cp "$f" "$STAGE/$f"
done
mkdir -p "$STAGE/data/processed"
cp data/processed/features.parquet "$STAGE/data/processed/"
cp deploy/hf/{Dockerfile,requirements.txt,README.md} "$STAGE/"

$HF repos create "$SPACE" --type space --space-sdk docker --public --exist-ok
$HF upload "$SPACE" "$STAGE" . --repo-type space --delete "*" --commit-message "Deploy $(git rev-parse --short HEAD)"
echo "Space: https://huggingface.co/spaces/$SPACE"
echo "App:   https://${SPACE/\//-}.hf.space   (first build takes ~5-10 min)"
