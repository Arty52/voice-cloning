#!/usr/bin/env bash
set -euo pipefail

engine="${1:?Usage: bash voice_lab/scripts/setup.sh qwen-mlx|openvoice-v2}"
case "$engine" in
  qwen-mlx) environment_name=qwen ;;
  openvoice-v2) environment_name=openvoice ;;
  *) echo 'Unsupported evaluation engine.' >&2; exit 2 ;;
esac

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
runtime_root="${VOICE_LAB_ROOT:-$project_root/storage/voice-lab-evaluation}"
environment_path="$runtime_root/environments/$environment_name"
uv venv --allow-existing --python "${VOICE_LAB_PYTHON:-python3.12}" --cache-dir "$runtime_root/download-cache" "$environment_path"
# OpenVoice's package metadata pins obsolete, unrelated UI/ASR dependencies.
# This complete tested lock deliberately installs the converter's dependency set.
uv pip install --no-deps --python "$environment_path/bin/python" --cache-dir "$runtime_root/download-cache" \
  -r "$project_root/voice_lab/requirements/$engine.txt"
echo "Prepared isolated environment: $environment_path"
