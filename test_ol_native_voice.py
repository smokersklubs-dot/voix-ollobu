"""Native companion and HTTP-level provenance tests; no external model or account used."""
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from unittest.mock import patch
from apprentissage import Apprentissage
from compagnon import AppelCompagnon
import serveur_vocal as server
import cerveau_local
from latence import _verdict, resumer

class ProvenanceTests(unittest.TestCase):
    def test_native_response_distinguishes_fallback_and_model_api(self):
        with tempfile.TemporaryDirectory() as d:
            app = AppelCompagnon(apprentissage=Apprentissage(os.path.join(d,"learning.json")))
            with patch("compagnon.reflechir", return_value=(None,"down")):
                first = app.dire("Bonjour")
            self.assertEqual(first["source_reponse"],"repli_demo")
            def brain(texte, historique, langue):
                self.assertEqual(len(historique),1)
                return "Réponse du service.","ok"
            with patch("compagnon.reflechir", side_effect=brain):
                second = app.dire("Merci")
            self.assertEqual(second["source_reponse"],"api_modele_configure")
            self.assertFalse(second["audio_rendu"])
            self.assertFalse(second["qualification_conversation"])
            self.assertEqual(second["nature_latence"],"texte_vers_plan_de_parole")

    def test_injected_brain_is_not_model_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            app=AppelCompagnon(cerveau=lambda _: "test",apprentissage=Apprentissage(os.path.join(d,"learn.json")))
            self.assertEqual(app.dire("Bonjour")["source_reponse"],"cerveau_injecte")

    def test_empty_model_payload_not_success(self):
        from unittest.mock import MagicMock
        for payload in [{"choices":[{"message":{"content":" "}}]},
                        {"choices":[{"message":{"content":"text"}}],"error":"failure"}]:
            response=MagicMock()
            response.__enter__.return_value.read.return_value=json.dumps(payload).encode()
            with patch("cerveau_local.urllib.request.urlopen",return_value=response):
                self.assertIsNone(cerveau_local.reflechir("Bonjour")[0])

class NativeHttpTests(unittest.TestCase):
    def test_authenticated_memory_identity_and_real_http(self):
        with tempfile.TemporaryDirectory() as d, patch.multiple(server,DONNEES=d,JETON="synthetic-admin-token",_registres={},_debits={}):
            # Real local HTTP service and real file-backed learning registries.
            records=server.registres()
            a=dict(zip(("id","jeton"),records["clients"].creer_client("Alpha")))
            b=dict(zip(("id","jeton"),records["clients"].creer_client("Beta")))
            for c in (a,b):
                records["consentements"].accorder(c["id"],"appel","2026-12-28")
            http=server.creer_serveur("127.0.0.1",0)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            try:
                base="http://127.0.0.1:"+str(http.server_port)
                def call(c,text):
                    req=urllib.request.Request(base+"/appel",data=json.dumps({"texte":text,"duree_minutes":0.01}).encode(),
                        headers={"Content-Type":"application/json","X-Ollobu-Client":c["id"],"X-Voix-Jeton":c["jeton"]},method="POST")
                    with urllib.request.urlopen(req,timeout=3) as r:return json.load(r)
                with patch("compagnon.reflechir",return_value=(None,"offline")):
                    self.assertEqual(call(a,"Alpha uniquement")["source_reponse"],"repli_demo")
                    self.assertEqual(call(b,"Beta uniquement")["source_reponse"],"repli_demo")
                from pathlib import Path
                files=list(Path(d,"apprentissages").glob("*.json"))
                self.assertEqual(len(files),2)
                records=[json.loads(f.read_text())["observations"] for f in files]
                self.assertEqual({o[0]["client"] for o in records},{a["id"],b["id"]})
                self.assertTrue(all(len(o)==1 for o in records))
            finally:
                http.shutdown();http.server_close();thread.join(timeout=3)

class LatencyBudgetTests(unittest.TestCase):
    def test_fast_median_does_not_hide_slow_tail(self):
        data={c:resumer([0.1]*9+[1.0]) for c in ("oreilles","cerveau","voix")}
        result=_verdict(data,0.8)
        self.assertLess(result["premiere_reponse_p50_s"],0.8)
        self.assertGreater(result["premiere_reponse_p95_s"],0.8)
        self.assertFalse(result["budget_respecte"])
