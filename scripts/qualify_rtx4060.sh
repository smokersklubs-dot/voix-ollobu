#!/usr/bin/env bash
# Dedicated Linux / WSL2 checkout, never registers a public self-hosted runner.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
usage() { echo "Usage: bash scripts/qualify_rtx4060.sh check|prepare|run ABSOLUTE_WORK_DIR"; exit 2; }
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
preflight() {
    local missing=0
    for tool in nvcc python3.12 gcc g++ cmake ffmpeg; do
        if ! command -v "$tool" >/dev/null; then echo "Manquant: $tool"; missing=1; fi
    done
    if command -v python3.12 >/dev/null; then
        python3.12 -c 'from ctypes import CDLL; CDLL("libseccomp.so.2"); CDLL("libsndfile.so.1")' || missing=1
        python3.12 -m venv --help >/dev/null || missing=1
    fi
    "$smi" --id="$gpu" --query-gpu=name,driver_version,memory.total,memory.free --format=csv
    if (( missing )); then echo 'Pré-requis incomplets. Aucun changement système effectué.'; return 2; fi
}
if [[ "$mode" == check ]]; then
    preflight
    echo 'Pré-contrôle réussi. Aucune inférence GPU encore mesurée.'
    exit 0
elif [[ "$mode" == prepare ]]; then
    preflight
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
    # Compare Flash Attention against Base/Small, changing only one flag.
    python -m scripts.bench_v21 "$run/flash" --device cuda-llm --cuda-stt --threads 3,3,2 --cuda-fast || status=2
    # Package only synthetic measurements (no model, audio, secrets or UUID).
    python - "$run" <<'PY'
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED
root = Path(sys.argv[1])
with ZipFile(root / "rapports.zip", "x", ZIP_DEFLATED) as out:
    for path in [root / "commit.txt", root / "gpu.csv", *root.glob("*/mesures/*.json")]:
        if path.is_file():
            out.write(path, path.relative_to(root))
PY
    echo "Rapports locaux: $run/rapports.zip. Revue sémantique obligatoire avant --require-95."
    if command -v wslpath >/dev/null; then wslpath -w "$run/rapports.zip"; fi
    exit "$status"
else
    usage
fi
