"""Probe local compute backends inside the same offline worker as inference."""

import json
from concurrent.futures import ThreadPoolExecutor
from engine.device import policy, layers, speech_providers
from engine.isolate import offline


def probe():
    import llama_cpp as llama
    import onnxruntime as rt

    rt.disable_telemetry_events()
    device = policy()
    session = rt.SessionOptions()
    return dict(
        requested=device,
        onnx=speech_providers(rt, session),
        llamaLayers=layers(llama),
        offlineWorker=True,
        proof="configuration only, not a hardware benchmark",
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(1, initializer=offline) as pool:
        try:
            print(json.dumps(pool.submit(probe).result(), indent=2))
        except (ValueError, RuntimeError) as exc:
            raise SystemExit(str(exc))
