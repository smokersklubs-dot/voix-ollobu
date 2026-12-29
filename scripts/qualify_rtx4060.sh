#!/usr/bin/env bash
# Dedicated Linux / WSL2 checkout, never registers a public self-hosted runner.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
usage() { echo "Usage: bash scripts/qualify_rtx4060.sh prepare|run ABSOLUTE_NEW_DIR"; exit 2; }
[[ $# == 2 && "$2" == /* ]] || usage
mode="$1"
work="$2"
root="$(pwd -P)"
case "$(realpath -m "$work")/" in "$root/"*) usage;; esac
smi="$(command -v nvidia-smi || true)"
if [[ -z "$smi" && -x /usr/lib/wsl/lib/nvidia-smi ]]; then smi=/usr/lib/wsl/lib/nvidia-smi; fi
[[ -n "$smi" ]] || { echo "NVIDIA inaccessible. Ouvrir WSL2 sur le PC RTX 4060."; exit 2; }
gpu="$("$smi" --query-gpu=uuid,name --format=csv,noheader | awk -F ', *' '$2 ~ /RTX 4060( Laptop GPU)?$/ {print $1}')"
[[ -n "$gpu" && "$gpu" != *$'\n'* ]] || { echo "Une seule RTX 4060 doit être identifiable."; exit 2; }
export CUDA_VISIBLE_DEVICES="$gpu"
export CMAKE_BUILD_PARALLEL_LEVEL=3
export PYTHONUNBUFFERED=1
if [[ "$mode" == prepare ]]; then
    command -v nvcc >/dev/null || { echo "CUDA toolkit Linux (nvcc) requis; aucune installation système automatique."; exit 2; }
    command -v python3.12 >/dev/null || { echo "Python 3.12 requis."; exit 2; }
    [[ ! -e "$work" ]] || { echo "Dossier de préparation déjà existant."; exit 2; }
    mkdir -m 700 "$work"
    python3.12 -m venv "$work/venv"
    source "$work/venv/bin/activate"
    CMAKE_ARGS="-DGGML_CUDA=ON -DGGML_NATIVE=ON -DGGML_OPENMP=ON -DCMAKE_CUDA_ARCHITECTURES=89" \
      python -m pip install --no-cache-dir --no-binary=llama-cpp-python,pywhispercpp \
      -c constraints-linux.txt -r requirements-models.txt playwright==1.62.0
    python -m pip check
    python -m scripts.models --profile qwen3:1.7b
    python -m scripts.kitten_fr --pack pico
    python -m playwright install --only-shell chromium
    echo "Préparation terminée. Relancer avec run et le même dossier."
elif [[ "$mode" == run ]]; then
    [[ -x "$work/venv/bin/python" ]] || usage
    source "$work/venv/bin/activate"
    # Fail on missing local model or dependency; no silent download/fallback.
    python -m pip check
    python -m scripts.models --check --profile qwen3:1.7b
    python -m scripts.kitten_fr --check --pack pico
    run="$(mktemp -d "$work/campaign.XXXXXXXX")"
    git rev-parse HEAD > "$run/commit.txt"
    "$smi" --id="$gpu" --query-gpu=name,driver_version,memory.total,memory.free --format=csv > "$run/gpu.csv"
    # Same 25 questions per profile. Three matched configurations, 150 trials.
    # A failure is retained, not replaced by a faster retry.
    status=0
    python -m scripts.bench_v21 "$run/base" --device cuda-llm --cuda-stt --threads 3,3,2 || status=2
    python -m scripts.bench_v21 "$run/small" --device cuda-llm --cuda-stt --threads 3,3,2 --small-first || status=2
    python -m scripts.bench_v21 "$run/flash" --device cuda-llm --cuda-stt --threads 3,3,2 --small-first --cuda-fast || status=2
    echo "Rapports locaux: $run. Revue sémantique obligatoire avant --require-95."
    exit "$status"
else
    usage
fi
