"""Matched software voice campaign: 150 turns, CPU first (or strict dual CUDA).

Three models x two passes x 25 fixed recordings; alternatively six passes
for one independently selected finalist. There is no model download here,
no remote provisioning and no end-user audio. A fresh directory is required.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

from engine.qwen_profiles import PROFILES
from scripts import bench_v21, score_v18, score_v20

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("qwen3:1.7b", "minicpm5:2b-q4", "minicpm5:2b-q8")
PAIR = ("minicpm5:2b-q4", "lfm2.5:2.6b-q4")
EDGE = "lfm2.5:350m-q4"
ALL_MODELS = (*MODELS, PAIR[1], EDGE)
V26_MODELS = (*PAIR, EDGE)
SLUG = dict(zip(ALL_MODELS, ("qwen", "mini-q4", "mini-q8", "lfm-q4", "lfm-350m"), strict=True))


def schedule(finalist=None, *, pair=False, pilot=False):
    if finalist is not None and (finalist not in ALL_MODELS or pair):
        raise ValueError("Profil hors campagne")
    if pilot and (finalist != EDGE or pair):
        raise ValueError("Le pilote CPU exige le candidat 350M seul")
    # Reverse the profile order over the two passes, and alternate the corpus
    # order. One independent worker per block; identical audio for each model.
    orders = ([(finalist,)] * (1 if pilot else 6) if finalist else
              [PAIR, PAIR[::-1], PAIR] if pair else [MODELS, MODELS[::-1]])
    return [(f"{SLUG[key]}-{i}-{'extra' if transfer else 'core'}", key, transfer)
            for i, order in enumerate(orders, 1)
            for key in order
            for transfer in (bool(i % 2 == 0), bool(i % 2))]


def environment(model, device, threads, compact, flash, *, fast_cpu=False, v26=False):
    if model not in ALL_MODELS or device not in ("cpu", "cuda-llm"):
        raise ValueError("Profil ou matériel inconnu")
    if ((compact or fast_cpu or model in (PAIR[1], EDGE)) and device != "cpu") or (flash and device != "cuda-llm"):
        raise ValueError("Réglage incompatible avec le matériel")
    if model == EDGE and not v26:
        raise ValueError("350M exige le profil CPU V26 vérifié")
    if v26 and (not fast_cpu or not compact or device != "cpu" or model not in V26_MODELS):
        raise ValueError("V26 exige le candidat CPU MiniCPM/LFM compact")
    env = bench_v21.environment(device, "candidat", threads=threads,
                               cuda_stt=device == "cuda-llm", cuda_fast=flash)
    # No fact shortcuts, so the benchmark really measures the selected model.
    env.update(VOICE_QWEN_PROFILE=model, VOICE_LOCAL_TOOLS="0",
               VOICE_QUICK_FACTS="0", VOICE_QWEN_COMPACT=str(int(compact)))
    if fast_cpu:
        # Private early recognition on silence is still active; avoid a
        # second, non-preemptible UI preview in the same STT lane.
        env.update(VOICE_V24_CPU_FAST="1", VOICE_PARTIALS="0", VOICE_QWEN_MMAP="0")
    if v26:
        env["VOICE_V26_CPU_FAST"] = "1"
    return env


def write_json(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")


def hardware(device):
    data = {"system": platform.system(), "machine": platform.machine(),
            "availableCpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity")
            else os.cpu_count()}
    if data["system"] == "Linux":
        cpu = Path("/proc/cpuinfo").read_text().splitlines()
        data["cpu"] = next((line.split(":", 1)[1].strip() for line in cpu
                            if line.startswith("model name") and ":" in line), "unknown")
    if device == "cuda-llm":
        # No GPU UUID, host name or account identifier in the report.
        data["gpu"] = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
             "--format=csv,noheader"], text=True).strip()
    return data


def run(root, device="cpu", threads=(3, 3, 2), *, compact=False, flash=False, finalist=None, pair=False, fast_cpu=False, v26=False, pilot=False):
    root = root.resolve()
    if root.is_relative_to(ROOT):
        raise ValueError("Dossier neuf hors du dépôt requis")
    plan = schedule(finalist, pair=pair, pilot=pilot)
    if finalist == EDGE and not v26:
        raise ValueError("350M exige le profil CPU V26 vérifié")
    if pair and device != "cpu":
        raise ValueError("La comparaison V24 exige CPU")
    workers = {key: environment(key, device, threads, compact, flash, fast_cpu=fast_cpu, v26=v26)
               for key in {key for _, key, _ in plan}}
    root.mkdir(mode=0o700, exist_ok=False)
    metadata = dict(device=device, finalist=finalist, compact=compact, flash=flash,
                    threads=list(threads), pair=pair, fastCpu=fast_cpu, v26=v26, pilot=pilot, hardware=hardware(device),
                    commit=subprocess.check_output(["git", "rev-parse", "HEAD"],
                                                   cwd=ROOT, text=True).strip())
    write_json(root / "campaign.json", metadata)
    cmd = [sys.executable, "-m", "tests.browser_free", str(root / "stimuli")]
    for transfer in (False, True):
        subprocess.run([*cmd, "--generate", *(["--transfer"] if transfer else [])],
                       cwd=ROOT, env=environment(MODELS[0], "cpu", threads, False, False),
                       check=True)
    records = root / "mesures"
    records.mkdir()
    outcomes = {}
    blocked = set()
    for name, key, transfer in plan:
        print(f"Essai {name}: {key}", flush=True)
        report = records / (name + ".json")
        if key in blocked:
            # The first missing report remains a failure. Never retry the same
            # failed startup repeatedly or turn omitted work into a result.
            outcomes[name] = {"exitCode": 125, "report": False}
            print(f"Non lancé: {key}, rapport précédent absent.", flush=True)
        else:
            result = subprocess.run([*cmd, *(["--transfer"] if transfer else [])], cwd=ROOT,
                                    env=dict(workers[key], DIALOGUE_REPORT=str(report)), check=False)
            outcomes[name] = {"exitCode": result.returncode, "report": report.is_file()}
            if not report.is_file():
                blocked.add(key)
        # Each result is written once; interrupted campaigns cannot be resumed
        # on different hardware or silently filled with copies of past results.
        write_json(root / (name + ".status.json"), outcomes[name])
    write_json(root / "outcomes.json", outcomes)
    if not all(x["report"] for x in outcomes.values()):
        print("Campagne incomplète: rapports manquants; aucun score qualifiant.", file=sys.stderr)
        return 2
    form, _ = collect(root)
    write_json(root / "avis.json", form)
    print("Revue sémantique obligatoire: modifier uniquement les verdicts dans avis.json.")
    return 2 if any(x["exitCode"] for x in outcomes.values()) else 0


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect(root):
    metadata = read(root / "campaign.json")
    device = metadata["device"]
    if device not in ("cpu", "cuda-llm"):
        raise ValueError("Matériel non prévu")
    pilot = metadata.get("pilot", False)
    if type(pilot) is not bool:
        raise ValueError("Mode pilote invalide")
    if metadata["finalist"] == EDGE and (device != "cpu" or not metadata.get("v26")
                                       or not metadata.get("fastCpu") or not metadata["compact"]):
        raise ValueError("350M exige le profil CPU V26 vérifié")
    plan = schedule(metadata["finalist"], pair=metadata.get("pair", False), pilot=pilot)
    outcome = read(root / "outcomes.json")
    if set(outcome) != {name for name, _, _ in plan}:
        raise ValueError("Campagne incomplète")
    if {p.stem for p in (root / "mesures").glob("*.json")} != set(outcome):
        raise ValueError("Rapports manquants ou inattendus")
    refs, all_rows, settings, seen = {}, {}, None, set()
    form = {}
    for name, key, transfer in plan:
        info = outcome[name]
        if (info["report"] is not True or type(info["exitCode"]) is not int
                or read(root / (name + ".status.json")) != info):
            raise ValueError("Statut invalide ou rapport manquant")
        doc = read(root / "mesures" / (name + ".json"))
        # Do not accept byte-identical copied reports as independent trials.
        digest = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
        if digest in seen:
            raise ValueError("Rapport dupliqué")
        seen.add(digest)
        score_v18._check_backend(doc)
        backend = doc["backend"]
        if (backend["profile"] != key or backend["requested"] != ("cpu" if device == "cpu" else "cuda")
                or backend["backend"] != ("cpu" if device == "cpu" else "cuda")
                or backend["fallback"] is not None or doc["localTools"] is not False):
            raise ValueError("Modèle réel ou matériel attendu non confirmé")
        opt = doc["optimizations"]
        if (opt.get("VOICE_QWEN_COMPACT") != str(int(metadata["compact"]))
                or opt.get("VOICE_V24_CPU_FAST") != ("1" if metadata.get("fastCpu") else None)
                or opt.get("VOICE_V26_CPU_FAST") != ("1" if metadata.get("v26") else None)
                or (metadata.get("fastCpu") and (opt.get("VOICE_QWEN_MMAP") != "0" or opt.get("VOICE_PARTIALS") != "0"))
                or opt.get("VOICE_V21_CALL") != "1"
                or opt.get("VOICE_V17_DRAFT") != "1"
                or opt.get("VOICE_V17_PICO") != "1"
                or opt.get("VOICE_QWEN_CUDA_FAST") != ("1" if metadata["flash"] else None)
                or doc["threads"] != dict(zip(("WHISPER_THREADS", "VOICE_LLM_THREADS",
                                               "MODEL_THREADS"), map(str, metadata["threads"]), strict=True))):
            raise ValueError("Réglages différents de la campagne annoncée")
        if device == "cuda-llm":
            # Use the same strict Whisper provenance checks as V21.
            # Its Qwen-only _split is not appropriate for MiniCPM.
            speech = doc.get("speechRecognition", {})
            if (opt.get("VOICE_WHISPER_DEVICE") != "cuda" or set(speech) != {"base", "small"}
                    or any(v.get("requested") != "cuda" or v.get("backend") != "cuda"
                           or not re.fullmatch(r"CUDA[0-9]{1,3}", str(v.get("device", ""))) for v in speech.values())):
                raise ValueError("Whisper CUDA non confirmé")
        elif metadata.get("fastCpu"):
            speech = doc.get("speechRecognition", {})
            if (opt.get("VOICE_WHISPER_DEVICE") != "cpu" or speech.get("fast", {}).get("backend") != "cpu"
                    or any(v.get("requested") != "cpu" or v.get("backend") != "cpu" for v in speech.values())):
                raise ValueError("Whisper quantifié CPU non confirmé")
            if metadata.get("v26"):
                from engine.inference import TINY_SHA256
                if (speech["fast"].get("sha256") != TINY_SHA256
                        or speech["fast"].get("model") != "ggml-tiny.bin"):
                    raise ValueError("Whisper Tiny V26 non confirmé")
            if doc.get("runtime") != {"llama-cpp-python": "0.3.38", "pywhispercpp": "1.4.0"}:
                raise ValueError("Runtime V24 épinglé non confirmé")
        elif "speechRecognition" in doc or "VOICE_WHISPER_DEVICE" in opt:
            raise ValueError("Le banc CPU ne peut pas contenir un profil STT GPU")
        fixed = {k: v for k, v in doc.items() if k not in ("backend", "model", "runs")}
        if settings is not None and fixed != settings:
            raise ValueError("Matériel, corpus ou réglages différents")
        settings = fixed
        _, rows = score_v18._check(refs.setdefault(transfer, doc), doc, transfer)
        if info["exitCode"] and not any(r.get("failed") for r in rows):
            raise ValueError("Processus en erreur sans trace d'échec")
        for r in rows:
            if r.get("notAttempted"):
                raise ValueError("Un tour a été omis")
            if r.get("failed"):
                continue
            if r["source"] not in ("llm", "clarification"):
                raise ValueError("Raccourci local interdit sur ce banc")
            if r["source"] == "llm" and any(
                r.get("llm" + f.title()) != backend[f] for f in ("profile", "backend", "fallback")
            ):
                raise ValueError("Provenance du tour non confirmée")
        all_rows.setdefault(key, []).extend(score_v18._pairs(rows, name, form))
    return form, all_rows


def score(root):
    form, rows = collect(root)
    reviews = read(root / "avis.json")
    if not isinstance(reviews, dict) or reviews.keys() != form.keys():
        raise ValueError("Avis absents ou périmés")
    for key, entry in reviews.items():
        if (entry.keys() != form[key].keys() or entry["turns"] != form[key]["turns"]
                or entry["verdict"] not in ("correct", "late", "wrong")):
            raise ValueError("Revue sémantique incomplète ou modifiée")
    result = {}
    for key, group in rows.items():
        graded = [(r, reviews[ref]["verdict"] if ref else grade) for r, grade, ref in group]
        # Clarification and every failed or late result remain in denominator.
        stats = score_v18._summary(graded)
        stats["minRequired"] = (95 * len(group) + 99) // 100
        stats["meanStages"] = score_v20._means(graded)
        result[key] = stats
    metadata = read(root / "campaign.json")
    pilot = metadata.get("pilot", False)
    total = 25 if pilot else 150
    if sum(r["attempts"] for r in result.values()) != total:
        raise ValueError(f"{total} tours obligatoires")
    return {"profiles": result, "totalAttempts": total, "pilot": pilot,
            "require95Met": not pilot and any(r["targetMet"] for r in result.values()),
            "finalistConfirmed": not pilot and metadata["finalist"] is not None
            and all(r["targetMet"] for r in result.values()),
            "device": metadata["device"], "physical": False,
            "validation": "confirmed Web Audio onset plus textual semantic review"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda-llm"), default="cpu")
    parser.add_argument("--threads", type=bench_v21.thread_profile, default=(3, 3, 2))
    parser.add_argument("--compact", action="store_true", help="CPU: compact context with safe promotion")
    parser.add_argument("--flash", action="store_true", help="CUDA: optional Flash Attention")
    parser.add_argument("--cpu-pair", action="store_true", help="75 turns each MiniCPM Q4 and LFM2.5 Q4")
    parser.add_argument("--fast-cpu", action="store_true", help="Quantized Base STT, no redundant previews, resident weights")
    parser.add_argument("--v26-cpu", action="store_true", help="Experimental Tiny + conservative refinement and faster prefill")
    parser.add_argument("--finalist", choices=ALL_MODELS, help="Independent 150-turn confirmation")
    parser.add_argument("--pilot", action="store_true", help="25 turns only, no 150-turn qualification")
    parser.add_argument("--score", action="store_true")
    parser.add_argument("--require-95", action="store_true")
    args = parser.parse_args()
    if args.require_95 and not args.score:
        parser.error("--require-95 requires --score")
    if args.score:
        result = score(args.directory)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 2 if args.require_95 and not result["require95Met"] else 0
    return run(args.directory, args.device, args.threads, compact=args.compact,
               flash=args.flash, finalist=args.finalist, pair=args.cpu_pair, fast_cpu=args.fast_cpu, v26=args.v26_cpu, pilot=args.pilot)


if __name__ == "__main__":
    raise SystemExit(main())
