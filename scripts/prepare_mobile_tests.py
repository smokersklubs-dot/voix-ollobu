"""Generate a private review diff for the verified mobile worktree test only.

--test applies this diff and the capture worktree diff to disposable copies.
No install, Git fetch, checkout, staging, commit or edit of the mobile tree.
"""
import argparse
import difflib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

TARGET = "mobile/__tests__/voice.test.ts"
EXPECTED = "52aca9f275a737940abfe680bc099cb9441cca0a"


def generate(checkout):
    raw = (checkout / TARGET).read_bytes()
    blob = subprocess.check_output(
        ["git", "--no-lazy-fetch", "-C", str(checkout), "hash-object", "--stdin"], input=raw
    ).decode("ascii").strip()
    if blob != EXPECTED:
        raise ValueError(f"Contenu local inattendu de {TARGET}")
    original = raw.decode("utf-8").splitlines(keepends=True)
    lines = [""] + original

    def before(n, code):
        lines[n] = code + "\n" + lines[n]

    def change(n, token, replacement):
        if lines[n].count(token) != 1:
            raise ValueError(f"Contexte inattendu à la ligne {n}")
        lines[n] = lines[n].replace(token, replacement)

    before(73, """    ws.msg({ type: "capture_ready", captureEpoch: 0 });
    expect(s.state).toMatchObject({ status: "connecting", listening: false });""")
    before(79, """    expect(ws.json().slice(-2)).toEqual([
      { type: "mute", on: true, captureEpoch: 1 },
      { type: "mute", on: false, captureEpoch: 2 },
    ]);
    expect(s.state.listening).toBe(false);
    ws.msg({ type: "capture_ready", captureEpoch: 2 });
    expect(s.state.listening).toBe(false);
    s.audio.pcm!(toBase64(new Uint8Array(640)), 0.02);
    ws.msg({ type: "capture_ready", captureEpoch: 0 });
    expect(s.state.listening).toBe(false);
    ws.msg({ type: "capture_ready", captureEpoch: 2 });""")
    before(86, """    next.msg({ type: "capture_ready", captureEpoch: 0 });
    expect(s.state).toMatchObject({ status: "reconnecting", listening: false });
    s.audio.pcm!(toBase64(new Uint8Array(640)), 0.03);
    ws.msg({ type: "capture_ready", captureEpoch: 0 });
    next.msg({ type: "capture_ready", captureEpoch: 2 });
    expect(s.state).toMatchObject({ status: "reconnecting", listening: false });""")
    before(91, """    expect(old.state).toMatchObject({ status: "live", listening: false });
    old.sockets[0].msg({ type: "vad", speaking: true });
    expect(old.state.listening).toBe(false);
    old.audio.pcm!(toBase64(new Uint8Array(640)), 0.05);
    old.sockets[0].msg({ type: "capture_ready", captureEpoch: 0 });
    expect(old.state.listening).toBe(false);
    old.sockets[0].msg({ type: "vad", speaking: true });""")
    # Keep the original assertion on provider labels and confirmed listening,
    # after checking the socket state and the actual outgoing PCM.
    confirmed = lines[355]
    change(355, "listening: true", "listening: false")
    before(360, '    ws.msg({ type: "vad", speaking: true });\n' + confirmed.rstrip())
    change(454, "on: true", "on: true, captureEpoch: 1")
    return "".join(difflib.unified_diff(
        original, "".join(lines).splitlines(keepends=True), "a/" + TARGET, "b/" + TARGET
    ))


def verify(checkout):
    # Import only the local generator. Nothing from the source checkout is imported by Python.
    if __package__:
        from .prepare_capture_patch import WORKTREE_BLOBS, generate as capture
    else:
        from prepare_capture_patch import WORKTREE_BLOBS, generate as capture

    modules = checkout / "mobile/node_modules"
    if not (modules / ".bin/jest").is_file():
        raise ValueError("Jest local absent, aucune installation automatique.")
    with tempfile.TemporaryDirectory(prefix="voix-mobile-") as folder:
        root = Path(folder)
        for directory in ("mobile/src", "server/src/clientshared"):
            shutil.copytree(checkout / directory, root / directory)
        for path in [*WORKTREE_BLOBS, TARGET, "mobile/package.json", "mobile/tsconfig.json"]:
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(checkout / path, dest)
        # Recheck the exact bytes that will be patched, even if the source moved.
        for patch in (capture(root, worktree=True), generate(root)):
            for args in (["--check"], []):
                subprocess.run(["git", "apply", "--no-index", *args, "-"], cwd=root,
                               input=patch.encode("utf-8"), check=True)
        (root / "mobile/node_modules").symlink_to(modules, target_is_directory=True)
        report = root / "report.json"
        env = dict(os.environ, CI="true", BABEL_DISABLE_CACHE="1", EXPO_NO_TELEMETRY="1",
                   EXPO_OFFLINE="1", npm_config_offline="true", TMPDIR=folder, HOME=folder)
        proc = subprocess.run(
            [str(modules / ".bin/jest"), "--ci", "--runInBand", "--no-cache", "--no-watchman",
             "--silent", "--json", "--outputFile", str(report), "--runTestsByPath", "__tests__/voice.test.ts"],
            cwd=root / "mobile", env=env, capture_output=True, timeout=100,
        )
        if proc.returncode or not report.is_file():
            raise RuntimeError("Échec du test Jest ciblé. Aucune sortie privée exportée.")
        data = json.loads(report.read_text(encoding="utf-8"))
        count = data["numTotalTests"]
        if not (data["success"] and data["numPassedTestSuites"] == data["numTotalTestSuites"] == 1
                and data["numPassedTests"] == count == 38):
            raise RuntimeError("Suite mobile incomplète.")
        print("Jest mobile ciblé, copie temporaire du chantier local")
        print("Deux correctifs appliqués sur copies vérifiées. Exécution en série.")
        print(f"Suites réussies 1/1. Tests réussis {count}/{count}. Échecs 0. Ignorés 0.")
        print("Périphériques et WebSocket simulés. Aucune qualification physique.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--test", action="store_true", help="Appliquer les deux correctifs sur copies puis lancer Jest.")
    args = parser.parse_args()
    if args.test:
        verify(args.checkout.resolve())
    else:
        sys.stdout.buffer.write(generate(args.checkout).encode("utf-8"))
