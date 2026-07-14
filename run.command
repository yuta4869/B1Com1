#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PROJECT_DIR}/.venv/bin/python"

if [[ ! -x "${PYTHON}" ]]; then
  echo "Python環境がありません。先に README のセットアップを実行してください。"
  read -r "?Enterで終了します…"
  exit 1
fi

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
cd "${PROJECT_DIR}"
exec "${PYTHON}" "${PROJECT_DIR}/b1_native/app.py"
