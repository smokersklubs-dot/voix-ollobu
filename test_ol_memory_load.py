"""Loopback HTTP qualification of per-client persisted corrections. No model calls."""
import json
import tempfile
import threading
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import serveur_vocal as server
from apprentissage import Apprentissage


class MemoryLoadTests(unittest.TestCase):
    def test_isolation_across_concurrent_clients_and_restart(self):
        with tempfile.TemporaryDirectory() as d, patch.multiple(
                server, DONNEES=d, _registres={}, _debits={}), patch(
                "compagnon.reflechir", return_value=(None, "offline")):
            registry = server.registres()
            clients = [registry["clients"].creer_client(f"Test {i}") for i in range(4)]
            for client, _ in clients:
                registry["consentements"].accorder(client, "appel", "2026-12-31")

            def send(i, text):
                client, token = clients[i]
                req = urllib.request.Request(
                    url, data=json.dumps({"texte": text, "duree_minutes": 0.01}).encode(),
                    headers={"X-Ollobu-Client": client, "X-Voix-Jeton": token,
                             "Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10) as response:
                    result = json.load(response)
                self.assertEqual(result["source_reponse"], "repli_demo")
                return result["entendu"]

            def exercise(i):
                for j in range(25):
                    text = f"Compte {i} essai {j}."
                    self.assertEqual(send(i, text), text)

            for phase in range(2):
                server._registres.clear()
                with server.creer_serveur("127.0.0.1", 0) as http:
                    url = f"http://127.0.0.1:{http.server_port}/appel"
                    thread = threading.Thread(target=http.serve_forever, daemon=True)
                    thread.start()
                    try:
                        with ThreadPoolExecutor(max_workers=4) as pool:
                            if phase == 0:
                                list(pool.map(exercise, range(4)))
                            else:
                                answers = list(pool.map(send, range(4), ["Mot commun."] * 4))
                                self.assertEqual(answers, [f"Terme {i}." for i in range(4)])
                    finally:
                        http.shutdown()
                        thread.join(timeout=5)
                        self.assertFalse(thread.is_alive())
                files = list(Path(d, "apprentissages").glob("*.json"))
                self.assertEqual(len(files), 4)
                owners = set()
                for path in files:
                    memory = Apprentissage(path)
                    rows = memory.donnees["observations"]
                    self.assertEqual(len(rows), 25 if phase == 0 else 27)
                    client = rows[0]["client"]
                    owners.add(client)
                    i = [c[0] for c in clients].index(client)
                    self.assertTrue(all(row["client"] == client for row in rows))
                    self.assertEqual([row["entendu"] for row in rows[:25]],
                                     [f"Compte {i} essai {j}." for j in range(25)])
                    if phase == 0:
                        memory.observer(client, "fr", "Mot commun.", corrige=f"Terme {i}.")
                self.assertEqual(owners, {c[0] for c in clients})
