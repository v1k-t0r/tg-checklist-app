#!/bin/bash
# Puts dictation's speech model in its bucket (terraform/asr.tf), once per TinyASR version:
# the English/Russian/Ukrainian model and Silero VAD, gzipped as published, from the commit of
# github.com/dkaraush/tinyasr that static/asr/ is built from, checked against the hashes that
# static/asr/worker.js checks them against too. Under tinyasr-<commit>/, as ASR_MODELS in
# static/index.html names it; the files at a URL never change, so browsers may keep them for ever.
#
#   .github/scripts/upload_asr_models.sh "$(terraform -chdir=terraform output -raw asr_models_bucket)"
#
# Needs gcloud, signed in as someone who may write to the bucket (the project's owner).
set -euo pipefail

bucket=${1:?usage: $0 BUCKET}
commit=c2e03f26442ab2e4b9e14c3919a85eede2f86d84
files=(
  "en-ru-uk.tzf.gz 5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53"
  "silero_vad.onnx.gz 4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13"
)

# The same hashes as the worker's, so the two can't drift apart.
worker="$(dirname "$0")/../../static/asr/worker.js"
for f in "${files[@]}"; do
  grep -q "'${f% *}', '${f#* }'" "$worker" || { echo "$f: not the hash in $worker" >&2; exit 1; }
done

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for f in "${files[@]}"; do
  name=${f% *} sha256=${f#* }
  curl -fsSL -o "$tmp/$name" "https://github.com/dkaraush/tinyasr/raw/$commit/models/$name"
  echo "$sha256  $tmp/$name" | sha256sum -c -
  # No Content-Encoding: the worker unzips them itself, and checks the bytes as downloaded.
  gcloud storage cp "$tmp/$name" "gs://$bucket/tinyasr-${commit:0:7}/$name" \
    --content-type=application/octet-stream --cache-control="public, max-age=31536000, immutable"
done
