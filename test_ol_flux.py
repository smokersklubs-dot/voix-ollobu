import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import cerveau_local as cerveau
from moteur_vocal import MoteurVocal, decouper_phrases, phrases_en_flux


def evenement(texte, fin=None):
    data = {"choices": [{"index": 0, "delta": {"content": texte}, "finish_reason": fin}]}
    return ("data: " + json.dumps(data, ensure_ascii=False) + "\n\n").encode()


class Flux(unittest.TestCase):
    def test_fragmentation(self):
        phrase = "Montant 3.14 euros. Prêt ? 你好。再见！" + "z"*721
        attendu = ["Montant 3.14 euros.", "Prêt ?", "你好。", "再见！"] + ["z"*180]*4 + ["z"]
        self.assertEqual(decouper_phrases(phrase), attendu)
        for taille in (1, 2, 19, 179, 180, 181):
            flux = (phrase[i:i+taille] for i in range(0,len(phrase),taille))
            self.assertEqual(list(phrases_en_flux(flux)), attendu)

    def test_interruption(self):
        ferme = []
        def fragments(*args):
            try:
                yield "Premier segment. "
                self.fail("lecture supplémentaire après interruption")
            finally:
                ferme.append(True)
        with patch.object(cerveau, "reflechir_flux", fragments):
            m = MoteurVocal()
            g = m.reponse_en_flux("Question")
            self.assertEqual(next(g)["phrase"],"Premier segment.")
            m.interrompre()
            self.assertEqual(list(g),[])
            self.assertEqual(ferme,[True])

    def test_http_first_segment_precedes_last_token(self):
        release = threading.Event()
        sent = threading.Event()
        requests = []
        class Local(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.end_headers()
                self.wfile.write(evenement("Bonjour. "))
                self.wfile.flush()
                release.wait(5)
                sent.set()
                self.wfile.write(evenement("À demain.","stop")+b"data: [DONE]\n\n")
        with ThreadingHTTPServer(("127.0.0.1",0),Local) as srv:
            th = threading.Thread(target=srv.serve_forever,daemon=True)
            th.start()
            try:
                with patch.object(cerveau,"adresse_modele",return_value=f"http://127.0.0.1:{srv.server_port}"):
                    m=MoteurVocal()
                    g=m.reponse_en_flux("Test")
                    self.assertEqual(next(g)["phrase"], "Bonjour.")
                    self.assertFalse(sent.is_set())
                    release.set()
                    self.assertEqual([x["phrase"] for x in g],["À demain."])
                    self.assertTrue(requests[0]["stream"])
                    self.assertEqual(len(requests),1)
                    self.assertEqual(m.journal[0]["etape"],"premier_segment_texte")
            finally:
                release.set()
                srv.shutdown()
                th.join(3)

    def test_refus_incomplet(self):
        from io import BytesIO
        for data in (evenement("abc"),evenement("abc","length"),evenement("<thi"),
                     evenement("abc")+b"data: [DONE]\n",b"data: [DONE]\n",b"x"*65537):
            with patch.object(cerveau.urllib.request,"urlopen",return_value=BytesIO(data)):
                with self.assertRaises(ValueError):
                    list(cerveau.reflechir_flux("test"))
