"""Generate a private review diff from a pinned, user-owned Git snapshot.

Only stdout receives the patch. No checkout, network fetch, index update or branch
operation. --worktree accepts only the five reviewed local file contents.
"""
import argparse
import difflib
from pathlib import Path
import subprocess
import sys

BASE = "49309ac441f136f1df6e8ee113b522d4697bbbe7"
BLOBS = {
    "server/src/voice/session.ts": "fb13934f8ae07a78ac0295356de2e7021f4dc992",
    "mobile/src/voice/serverCall.ts": "9c03d3f716db00e589ef2645c9c9b7a480951257",
    "web/src/lib/voice.ts": "35d2730897e6a6ff4118b7dd03ea688f3f55fcb2",
    "web/src/components/CallBar.tsx": "4d7b4052bece83c596e067795a47ccb0f63b3549",
    "mobile/src/components/CallPanel.tsx": "14615b22ce4e5938969223dea1929ab1dc42a9df",
}


WORKTREE_BLOBS = {
    **BLOBS,
    "server/src/voice/session.ts": "b8d79dd597e32d03fa3670ad7485b902c77f7bb4",
    "mobile/src/voice/serverCall.ts": "83a837ecc1fe983ba07090c8619da60e57b7ba0c",
    "web/src/lib/voice.ts": "9f200a2c09beb5d2d79e50682646b4a7b3f51116",
}

# The validated web and server snapshots retain these edit sites. Mobile already
# has capturePending, so the worktree variant has its own lifecycle below.
WORKTREE_LINES = {
    "server/src/voice/session.ts": {700: 701, 702: 703, 740: 741, 766: 767},
    "web/src/lib/voice.ts": {22: 23, 206: 219, 229: 243, 258: 272, 259: 273, 362: 379, 390: 408},
}


def edit(path, source, worktree=False):
    anchors = WORKTREE_LINES.get(path, {}) if worktree else {}
    lines = [""] + source.splitlines(keepends=True)

    def before(n, code):
        n = anchors.get(n, n)
        lines[n] = code + "\n" + lines[n]

    def change(n, token, replacement):
        n = anchors.get(n, n)
        if lines[n].count(token) != 1:
            raise ValueError(f"Contexte inattendu dans {path} à la ligne {n}")
        lines[n] = lines[n].replace(token, replacement)

    if path.endswith("/session.ts"):
        before(594, "  let capturePending = true, captureEpoch = 0;")
        change(700, "if (", "if (!buf.length || ")
        before(702, """      if (capturePending && !(rt ? rtMuted : session!.muted)) {
        if (!currentAccess()) { ws.close(4403, "access revoked"); return; }
        capturePending = false;
        send(JSON.stringify({ type: "capture_ready", captureEpoch }));
      }""")
        before(710, """    if (msg.type === "mute") {
      capturePending = true;
      captureEpoch = typeof msg.captureEpoch === "number" && Number.isSafeInteger(msg.captureEpoch)
        ? msg.captureEpoch : 0;
    }""")
        for n in (740, 766):
            change(n, "callId,", "callId, captureAck: true,")
    elif worktree and path.endswith("/serverCall.ts"):
        before(81, """  private captureEpoch = 0;
  private captureSent = false;
  private captureAck = false;""")
        before(103, """    this.captureEpoch = 0;
    this.captureSent = this.captureAck = false;""")
        change(125, ") ws.send(", ") { this.captureSent = true; ws.send(")
        change(125, ";\n", "; }\n")
        change(204, "this.capturePending =", "this.capturePending = this.captureAck =")
        change(208, "!this.capturePending", "!this.capturePending || this.d.muted()")
        change(208, "listening: !this.d.muted()", "listening: false")
        change(211, "this.capturePending", """this.capturePending && this.captureSent && !this.d.muted() &&
            (m.captureEpoch ?? 0) === this.captureEpoch""")
        change(216, 'case "vad":', """case "vad":
        if (!this.captureAck && this.captureSent && m.speaking === true)
          this.d.patch({ listening: true });
       """)
        change(284, "this.ready && !this.capturePending && !on", "false")
        before(284, """    this.captureSent = false;
    this.capturePending = this.captureAck;
    if (this.ready && on) this.d.patch({ status: "live", listening: false });""")
        change(286, ", on }", ", on, captureEpoch: ++this.captureEpoch }")
    elif path.endswith("/serverCall.ts"):
        before(69, """  private captureEpoch = 0;
  private captureSent = false;
  private captureAck = false;""")
        before(86, """    this.captureEpoch = 0;
    this.captureSent = this.captureAck = false;""")
        change(107, ") ws.send(", ") { this.captureSent = true; ws.send(")
        change(107, ";\n", "; }\n")
        before(144, "        this.captureAck = m.captureAck === true;")
        change(147, "listening: !this.d.muted()", "listening: false")
        before(149, """      case "capture_ready":
        if (this.captureAck && this.captureSent && !this.d.muted() && (m.captureEpoch ?? 0) === this.captureEpoch)
          this.d.patch({ listening: true });
        break;""")
        change(149, 'case "vad":', '''case "vad":
        if (!this.captureAck && this.captureSent && m.speaking === true)
          this.d.patch({ listening: true });
       ''')
        change(215, "this.ready && !on", "false")
        before(215, "    this.captureSent = false;")
        change(217, ", on }", ", on, captureEpoch: ++this.captureEpoch }")
    elif path.endswith("/voice.ts"):
        before(22, "  captureSent: boolean; captureAck: boolean; captureEpoch: number;")
        before(206, "    captureSent: false, captureAck: false, captureEpoch: 0,")
        change(229, "if (", "if (ready && ")
        change(229, ") ws.send(", ") { c.captureSent = true; ws.send(")
        change(229, ";\n", "; }\n")
        change(258, "listening: true", "listening: false")
        change(258, "ready = true;", "ready = true; c.captureAck = m.captureAck === true;")
        change(259, "{ voiceMark", """{
      if (!c.captureAck && c.captureSent && m.speaking === true && !getCall()?.muted)
        patch({ listening: true });
      voiceMark""")
        before(259, """    else if (m.type === "capture_ready" && ready && c.captureAck && c.captureSent &&
             (m.captureEpoch ?? 0) === c.captureEpoch && !getCall()?.muted) patch({ listening: true });""")
        change(362, ", on }", ", on, captureEpoch: ++c.captureEpoch }")
        before(362, "  c.captureSent = false;\n  patch({ listening: false });")
        before(390, "  if (conn === c) serverMute(!!getCall()?.muted);")
    elif path.endswith("/CallBar.tsx"):
        before(134, '  else if (call.pipeline === "server" && !call.listening) status = t("common.connecting");')
        change(140, "isLive ?", 'isLive && (call.pipeline !== "server" || call.listening) ?')
    elif path.endswith("/CallPanel.tsx"):
        change(51, ': t("call.listening")', ''':
      call.pipeline === "server" && !call.listening ? t("call.connecting") : t("call.listening")''')
    else:
        raise ValueError(path)
    return "".join(lines)


def generate(repo, worktree=False):
    def git(*args, data=None):
        return subprocess.check_output(
            ["git", "--no-lazy-fetch", "-C", str(repo), *args], input=data
        ).decode("utf-8")

    diff = []
    for path, digest in (WORKTREE_BLOBS if worktree else BLOBS).items():
        if worktree:
            raw = (repo / path).read_bytes()
            if git("hash-object", "--stdin", data=raw).strip() != digest:
                raise ValueError(f"Contenu local inattendu de {path}")
            original = raw.decode("utf-8")
        else:
            ref = f"{BASE}:{path}"
            if git("rev-parse", ref).strip() != digest:
                raise ValueError(f"Révision inattendue de {path}")
            original = git("show", ref)
        modified = edit(path, original, worktree)
        diff.extend(difflib.unified_diff(
            original.splitlines(True), modified.splitlines(True), "a/" + path, "b/" + path))
    return "".join(diff)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--worktree", action="store_true", help="Lire les cinq fichiers locaux vérifiés.")
    args = parser.parse_args()
    sys.stdout.buffer.write(generate(args.checkout, args.worktree).encode("utf-8"))
