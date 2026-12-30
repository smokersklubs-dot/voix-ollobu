"""One-off benchmark of the exact Ollama model layers on CPU. Public prompts only."""

import argparse
import hashlib
import json
import re
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path
from urllib.request import urlopen

from engine.pc_compare import PROBES
from engine.pc_ollama import _MANIFESTS, pc_prompt

REGISTRY = "https://registry.ollama.ai/v2/library/qwen3/"


def layer(name):
    with urlopen(REGISTRY + "manifests/" + name.split(":")[1], timeout=30) as reply:
        manifest = reply.read(65536)
    if hashlib.sha256(manifest).hexdigest() != _MANIFESTS[name]:
        raise ValueError("Le manifeste Ollama a changé")
    (model,) = [
        row
        for row in json.loads(manifest)["layers"]
        if row.get("mediaType") == "application/vnd.ollama.image.model"
    ]
    if (
        not re.fullmatch("sha256:[0-9a-f]{64}", model["digest"])
        or not 1e8 < model["size"] < 3e9
    ):
        raise ValueError("Couche de modèle incorrecte")
    return model


def fetch(name, dest):
    entry = layer(name)
    checksum = hashlib.sha256()
    with (
        urlopen(REGISTRY + "blobs/" + entry["digest"], timeout=120) as response,
        dest.open("xb") as file,
    ):
        if not response.url.startswith("https://"):
            raise ValueError("HTTPS obligatoire")
        while part := response.read(1048576):
            checksum.update(part)
            file.write(part)
            if file.tell() > entry["size"]:
                raise ValueError("Taille de poids incorrecte")
        if file.tell() != entry["size"] or checksum.hexdigest() != entry["digest"][7:]:
            raise ValueError("Empreinte de poids incorrecte")
    return entry["digest"]


def run(name, path, digest):
    from llama_cpp import Llama

    rows = []
    with closing(
        Llama(
            model_path=str(path),
            verbose=False,
            n_threads=4,
            n_threads_batch=4,
            n_ctx=4096,
            n_batch=256,
            n_ubatch=128,
            use_mmap=True,
            n_gpu_layers=0,
        )
    ) as model:
        # Force mapped weights into RAM. No test question in the warm-up.
        model.create_completion(prompt="Hello", max_tokens=1)
        for i, probe in enumerate(PROBES, 1):
            model.reset()
            prompt = pc_prompt(name, probe.messages())
            start = time.perf_counter()
            first = None
            answer = ""
            reason = None
            for chunk in model.create_completion(
                prompt=prompt,
                max_tokens=96,
                temperature=0.32,
                seed=17,
                stop=["<|im_end|>", "<|im_start|>"],
                stream=True,
            ):
                choice = chunk["choices"][0]
                reason = choice.get("finish_reason") or reason
                text = choice["text"]
                if text.strip() and first is None:
                    first = time.perf_counter() - start
                answer += text
            elapsed = time.perf_counter() - start
            if first is None:
                raise RuntimeError("Réponse vide")
            rows.append(
                {
                    "index": i,
                    "lang": probe.lang,
                    "firstMs": round(1000 * first),
                    "totalMs": round(1000 * elapsed),
                    "complete": reason == "stop",
                    "score": probe.score(answer) if reason == "stop" else "non reconnu",
                    "answer": answer.strip()[:360] if reason == "stop" else "",
                }
            )
    return {
        "model": name,
        "layer": digest,
        "threads": 4,
        "backend": "llama.cpp CPU, Q4_K_M",
        "rows": rows,
        "exact": sum(x["score"] == "exact" for x in rows),
        "recognized": sum(x["score"] != "non reconnu" for x in rows),
        "firstMedianMs": statistics.median(x["firstMs"] for x in rows),
        "totalMedianMs": statistics.median(x["totalMs"] for x in rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=tuple(_MANIFESTS), required=True)
    parser.add_argument("--download", action="store_true", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "model.gguf")
        for attempt in range(3):
            try:
                digest = fetch(args.model, path)
                break
            except OSError:
                path.unlink(missing_ok=True)
                if attempt == 2:
                    raise RuntimeError("Poids indisponibles") from None
                time.sleep(3)
        result = run(args.model, path, digest)
        print("OLLOBU-CPU " + json.dumps(result, ensure_ascii=True), flush=True)
        if not result["recognized"]:
            raise RuntimeError("Aucune réponse exploitable sur les neuf questions")


if __name__ == "__main__":
    main()
