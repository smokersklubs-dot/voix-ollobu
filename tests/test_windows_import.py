"""Offline-only checks. Disposable bare repositories, mock identity and no browser."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "scripts/windows"
URL = "https://github.com/smokersklubs-dot/voix-ollobu.git"
BRANCH = "refs/heads/codex/voix-locale"
REPO = {
    "id": 789, "full_name": "smokersklubs-dot/voix-ollobu",
    "name": "voix-ollobu", "owner": {"login": "smokersklubs-dot"},
    "private": True, "visibility": "private", "archived": False, "disabled": False,
    "permissions": {"push": True, "admin": True},
}

# Only two simulated API calls exist and jq evaluates the real policy expression.
FAKE_GH = r"""#!/usr/bin/env bash
set -euo pipefail
[[ "$#" == 6 && "$1" == api && "$2" == --hostname && "$3" == github.com && "$5" == --jq ]]
case "$4" in
  user) printf '{"login":"%s"}' "$FAKE_LOGIN" | jq -r "$6" ;;
  repos/smokersklubs-dot/voix-ollobu)
    i=$(cat "$SANDBOX/count")
    i=$((i+1))
    printf '%s\n' "$i" > "$SANDBOX/count"
    if [[ "$i" == "$RACE_AT" ]]; then
      git --git-dir="$SANDBOX/destination.git" update-ref refs/heads/codex/voix-locale "$OLD_COMMIT"
    fi
    if [[ "$i" -ge "$CHANGE_AT" ]]; then
      jq -r "$6" "$SANDBOX/changed.json"
    else
      jq -r "$6" "$SANDBOX/repo.json"
    fi
    ;;
  *) exit 40 ;;
esac
"""


@unittest.skipUnless(os.name == "posix" and all(shutil.which(x) for x in ("git", "bash", "jq")),
                     "Offline import checks use POSIX Git, Bash and jq")
class WindowsImport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="voix-local-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.remote = self.root / "destination.git"
        self.origin = self.root / "source"
        self.archive = self.root / "archive avec espaces/voix-ollobu"
        self.script = self.archive / "scripts/windows/importer.sh"
        self.script.parent.mkdir(parents=True)
        self.bundle = self.archive / "historique/voix-ollobu.bundle"
        self.bundle.parent.mkdir()
        (self.archive / "private.txt").write_text("outside bundle")
        # No auth context or inherited local configuration. No real gh executable.
        binaries = self.root / "bin"
        binaries.mkdir()
        gh = binaries / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(0o700)
        git = binaries / "git"
        git.write_text("#!/usr/bin/env bash\nexport GIT_ALLOW_PROTOCOL=file\nexec " +
                       shlex.quote(shutil.which("git")) + ' "$@"\n')
        git.chmod(0o700)
        self.env = dict(
            PATH=str(binaries)+":/usr/bin:/bin:/usr/local/bin", HOME=str(self.root),
            TMPDIR=str(self.root), SANDBOX=str(self.root), FAKE_LOGIN="smokersklubs-dot",
            CHANGE_AT="999", RACE_AT="999", GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
        )
        script = (SOURCE / "importer.sh").read_text()
        self.assertEqual(script.count(URL), 1)
        script = script.replace(URL, shlex.quote(str(self.remote)))
        self.assertNotIn("https://", script)
        self.script.write_text(script)
        (self.root / "count").write_text("0")
        (self.root / "repo.json").write_text(json.dumps(REPO))
        (self.root / "changed.json").write_text(json.dumps({**REPO, "private": False}))
        self.git("init", "--bare", "-q", str(self.remote))
        self.git("init", "-q", "-b", "codex/voix-locale", str(self.origin))
        self.old = self.commit("First")
        self.env["OLD_COMMIT"] = self.old
        self.tip = self.commit("Second")
        self.git("-C", str(self.origin), "bundle", "create", str(self.bundle), "HEAD", BRANCH)
        self.sign()

    def sign(self):
        checksum = hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        Path(str(self.bundle)+".sha256").write_text(checksum + "  voix-ollobu.bundle\n")

    def git(self, *args):
        return subprocess.check_output(["git", *args], env=self.env, cwd=self.root, text=True).strip()

    def commit(self, msg):
        (self.origin / "inside").write_text(msg)
        self.git("-C", str(self.origin), "add", "inside")
        self.git("-C", str(self.origin), "-c", "user.name=Test", "-c",
                 "user.email=test@example.invalid", "commit", "-qm", msg)
        return self.git("-C", str(self.origin), "rev-parse", "HEAD")

    def refs(self):
        return self.git("--git-dir="+str(self.remote), "for-each-ref", "--format=%(refname) %(objectname)")

    def execute(self, *, success=False, agreement="IMPORTER", **env):
        proc = subprocess.run(["bash", "--noprofile", "--norc", "-p", str(self.script)],
                              cwd=self.root, env={**self.env, **env}, input=agreement+"\n",
                              capture_output=True, timeout=15, text=True)
        self.assertEqual(proc.returncode == 0, success, proc.stderr + proc.stdout)
        self.assertFalse(list(self.root.glob("tmp.*")), "isolated temporary repository left behind")
        return proc.stdout + proc.stderr

    def test_create_once_and_keep_extracted_files_out(self):
        msg = self.execute(success=True)
        self.assertIn("Depot vide", msg)
        self.assertIn("Verification reussie", msg)
        self.assertEqual(self.refs(), f"{BRANCH} {self.tip}")
        self.assertEqual(self.git("--git-dir="+str(self.remote), "ls-tree", "--name-only", BRANCH), "inside")
        self.assertEqual((self.root / "count").read_text().strip(), "4")
        self.assertIn("existe deja", self.execute(success=True))

    def test_wrong_account_public_admin_rename_archive_and_missing_flags(self):
        self.execute(FAKE_LOGIN="other")
        for update in ({"private": False}, {"visibility": "public"}, {"permissions": {"push": True}},
                       {"owner": {"login": "other"}}, {"full_name": "other/voix-ollobu"},
                       {"archived": True}, {"disabled": True}, {"id": None}):
            (self.root / "repo.json").write_text(json.dumps({**REPO, **update}))
            self.execute()
        self.assertEqual(self.refs(), "")

    def test_visibility_changed_at_last_check_inside_pre_push(self):
        self.execute(CHANGE_AT="3")
        self.assertEqual((self.root / "count").read_text().strip(), "3")
        self.assertEqual(self.refs(), "")

    def test_replaced_repository_cannot_receive_the_branch(self):
        (self.root / "changed.json").write_text(json.dumps({**REPO, "id": 790}))
        self.execute(CHANGE_AT="2")
        self.assertEqual(self.refs(), "")

    def test_ref_created_during_confirmation_cannot_be_fast_forwarded(self):
        self.git("-C", str(self.origin), "push", "-q", str(self.remote), self.old+":refs/heads/seed")
        self.execute(RACE_AT="2")
        self.assertEqual(self.refs(), f"{BRANCH} {self.old}\nrefs/heads/seed {self.old}")
        self.execute()
        self.assertEqual(self.refs(), f"{BRANCH} {self.old}\nrefs/heads/seed {self.old}")

    def test_cancel_before_push(self):
        self.execute(agreement="")
        self.assertEqual(self.refs(), "")

    def test_reject_invalid_checksum_and_other_branches_before_api(self):
        with self.bundle.open("ab") as out:
            out.write(b"altered")
        self.assertIn("SHA-256", self.execute())
        self.git("-C", str(self.origin), "branch", "unrelated")
        self.git("-C", str(self.origin), "bundle", "create", str(self.bundle), "--all")
        self.sign()
        self.assertIn("inattendue", self.execute())
        self.assertEqual((self.root / "count").read_text().strip(), "0")
        self.assertEqual(self.refs(), "")

    def test_launchers_use_an_explicit_chrome_and_dedicated_script(self):
        open_cmd = (SOURCE / "01-ouvrir-chrome.cmd").read_text()
        self.assertIn('start "" "%CHROME%" --new-window "https://github.com/smokersklubs-dot/voix-ollobu/settings"', open_cmd)
        self.assertNotIn("gh api", open_cmd)
        run_cmd = (SOURCE / "02-importer.cmd").read_text()
        self.assertIn('"%GITROOT%\\bin\\bash.exe" --noprofile --norc -p "%~dp0importer.sh"', run_cmd)
        self.assertNotIn("chrome.exe", run_cmd.lower())
