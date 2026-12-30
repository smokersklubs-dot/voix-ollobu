#!/usr/bin/env bash
# A dedicated, non-root Linux checkout only. Never uses Docker, systemd,
# production configuration, an existing runner or a paid service.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
usage() { echo "Usage: bash scripts/qualify_vps_voice_models.sh check|prepare|run|confirm|prepare-fast|prepare-v26|prepare-edge|upgrade-fast|pair|pair-v26|confirm-fast|confirm-v26|pilot-edge ABSOLUTE_WORK_DIR [STT,LLM,TTS] [FINALIST]"; exit 2; }
[[ $# -ge 2 && $# -le 4 && "$2" == /* ]] || usage
mode="$1"; work="$2"; threads="${3:-3,3,2}"
[[ "$threads" =~ ^[1-9][0-9]?,[1-9][0-9]?,[1-9][0-9]?$ ]] || usage
[[ "$EUID" != 0 ]] || { echo "Exécuter comme utilisateur non privilégié, pas root."; exit 2; }
root="$(pwd -P)"
case "$(realpath -m "$work")/" in "$root/"*) usage;; esac
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || { echo "Checkout suivi modifié. Utiliser une copie dédiée."; exit 2; }
[[ ! -L "$work" && ! -L models ]] || usage
export CUDA_VISIBLE_DEVICES=""
export CMAKE_BUILD_PARALLEL_LEVEL=2
export PYTHONUNBUFFERED=1
preflight() {
    local missing=0
    for tool in python3.12 gcc g++ cmake ffmpeg git nice; do
        if ! command -v "$tool" >/dev/null; then echo "Manquant: $tool"; missing=1; fi
    done
    if command -v python3.12 >/dev/null; then
        python3.12 -c 'from ctypes import CDLL; CDLL("libseccomp.so.2"); CDLL("libsndfile.so.1")' || missing=1
        python3.12 -m venv --help >/dev/null || missing=1
    fi
    local available
    available="$(awk '$1=="MemAvailable:" {print $2}' /proc/meminfo)"
    [[ "$available" =~ ^[0-9]+$ && "$available" -ge 8388608 ]] || {
        echo "Moins de 8 Gio de RAM disponibles: ne pas charger Q8 sur ce VPS partagé."; missing=1;
    }
    printf 'CPU visibles: '; nproc
    printf 'RAM disponible (Kio): %s\n' "$available"
    (( missing == 0 ))
}
profiles=(qwen3:1.7b minicpm5:2b-q4 minicpm5:2b-q8)
case "$mode" in
  check)
    preflight
    df -h "$root"
    echo "Contrôles préliminaires seulement. Aucun essai de voix."
    ;;
  prepare)
    preflight
    [[ ! -e "$work" ]] || { echo "Utiliser un dossier neuf."; exit 2; }
    mkdir -m 700 "$work"
    python3.12 -m venv "$work/venv"
    source "$work/venv/bin/activate"
    CMAKE_ARGS="-DGGML_CUDA=OFF -DGGML_NATIVE=ON -DGGML_OPENMP=ON" \
      nice -n 10 python -m pip install --no-cache-dir --no-binary=llama-cpp-python,pywhispercpp \
      -c constraints-linux.txt -r requirements-models.txt playwright==1.62.0
    python -m pip check
    for model in "${profiles[@]}"; do
        nice -n 10 python -m scripts.models --profile "$model"
    done
    nice -n 10 python -m scripts.kitten_fr --pack pico
    python -m playwright install --only-shell chromium
    printf '%s\n' "$root" > "$work/checkout.txt"
    ;;
  upgrade-fast)
    preflight
    [[ -x "$work/venv/bin/python" && -f "$work/checkout.txt" && "$(cat "$work/checkout.txt")" == "$root" ]] || usage
    source "$work/venv/bin/activate"
    # Runtime package only, pinned official PyPI source, no global update.
    pkg="$work/runtime038/llama_cpp_python-0.3.38.tar.gz"
    mkdir -p "$work/runtime038"
    if [[ ! -f "$pkg" ]]; then
        python - "$pkg" <<'PYCODE'
import sys
import urllib.request
from pathlib import Path
p = Path(sys.argv[1])
url = "https://files.pythonhosted.org/packages/6c/50/e3eba8a25c3927659da15d80bdc3f5ce8692f4f7cda16eeabde5185e1164/llama_cpp_python-0.3.38.tar.gz"
with urllib.request.urlopen(url, timeout=180) as src, p.with_suffix(".part").open("xb") as out:
    while chunk := src.read(1048576):
        out.write(chunk)
p.with_suffix(".part").rename(p)
PYCODE
    fi
    printf '%s  %s\n' 0570c9736b5e2a239b651da18687238eeba7fc2369dcdfd8cbb009dc1321e23f "$pkg" | sha256sum -c -
    nice -n 10 env CMAKE_ARGS="-DGGML_CUDA=OFF -DGGML_NATIVE=ON -DGGML_OPENMP=ON" \
        python -m pip install --no-cache-dir --no-deps "$pkg"
    python -m pip check
    python -c 'from importlib.metadata import version; assert version("llama-cpp-python") == "0.3.38"'
    ;;
  prepare-fast|prepare-v26|prepare-edge)
    preflight
    [[ -x "$work/venv/bin/python" && -f "$work/checkout.txt" && "$(cat "$work/checkout.txt")" == "$root" ]] || usage
    source "$work/venv/bin/activate"
    python -m pip check
    extra=()
    if [[ "$mode" == prepare-v26 || "$mode" == prepare-edge ]]; then extra=(--benchmark); fi
    if [[ "$mode" == prepare-edge ]]; then
        profiles=(lfm2.5:350m-q4)
    else
        profiles=(minicpm5:2b-q4 lfm2.5:2.6b-q4)
    fi
    for model in "${profiles[@]}"; do
        nice -n 10 python -m scripts.models --fast-cpu "${extra[@]}" --profile "$model"
    done
    ;;
  run|confirm|pair|confirm-fast|pair-v26|confirm-v26|pilot-edge)
    preflight
    [[ -x "$work/venv/bin/python" && -f "$work/checkout.txt" && "$(cat "$work/checkout.txt")" == "$root" ]] || usage
    source "$work/venv/bin/activate"
    python -m pip check
    args=()
    model_args=()
    if [[ "$mode" == pair || "$mode" == confirm-fast || "$mode" == pair-v26 || "$mode" == confirm-v26 || "$mode" == pilot-edge ]]; then
        model_args=(--fast-cpu)
        args=(--fast-cpu)
        python -c 'from importlib.metadata import version; assert version("llama-cpp-python") == "0.3.38" and version("pywhispercpp") == "1.4.0"'
    fi
    if [[ "$mode" == pair-v26 || "$mode" == confirm-v26 || "$mode" == pilot-edge ]]; then
        args+=(--v26-cpu)
        model_args+=(--benchmark)
    fi
    if [[ "$mode" == pilot-edge ]]; then
        [[ $# -le 3 ]] || usage
        profiles=(lfm2.5:350m-q4)
        args+=(--finalist lfm2.5:350m-q4 --pilot)
    elif [[ "$mode" == confirm || "$mode" == confirm-fast || "$mode" == confirm-v26 ]]; then
        [[ $# == 4 ]] || usage
        case "$4" in qwen3:1.7b|minicpm5:2b-q4|minicpm5:2b-q8|lfm2.5:2.6b-q4) profiles=("$4");; lfm2.5:350m-q4) [[ "$mode" == confirm-v26 ]] || usage; profiles=("$4");; *) usage;; esac
        args+=(--finalist "$4")
    else
        [[ $# -le 3 ]] || usage
        if [[ "$mode" == pair || "$mode" == pair-v26 ]]; then
            profiles=(minicpm5:2b-q4 lfm2.5:2.6b-q4)
            args+=(--cpu-pair)
        fi
    fi
    for model in "${profiles[@]}"; do
        python -m scripts.models --check "${model_args[@]}" --profile "$model"
    done
    python -m scripts.kitten_fr --check --pack pico
    # Fresh directory (bench creates it), no deployments, credentials or uploads.
    stamp="$(mktemp -d "$work/voice.XXXXXXXX")"
    rmdir "$stamp"
    echo "Rapports et revue: $stamp"
    nice -n 10 python -m scripts.bench_voice_models "$stamp" --threads "$threads" --compact "${args[@]}"
    ;;
  *) usage;;
esac
