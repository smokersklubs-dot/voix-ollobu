"""Registre hors ligne de tests. Aucune synthèse, preuve juridique ou suppression de fichiers."""

import json
import os
from datetime import datetime, timezone

TEXTES_ENREGISTREMENT = {
    "fr": [
        "Bonjour, je suis ravi de vous présenter nos packagings personnalisés.",
        "Votre commande de cinq cents boîtes rigides avec dorure est prête.",
        "Le pelliculage mat protège le carton et donne un toucher doux.",
        "Nous vérifions chaque échantillon avant le lancement en production.",
        "Merci pour votre confiance, à très bientôt.",
    ],
    "zh": [
        "您好，很高兴为您介绍我们的定制包装。",
        "您的五百个烫金硬盒订单已经准备好了。",
        "哑膜可以保护纸板，手感也更柔软。",
        "生产之前，我们会仔细检查每一个样品。",
        "感谢您的信任，期待下次合作。",
    ],
}


class VoixClient:
    def __init__(self, chemin="voix_clients.json"):
        self.chemin = chemin
        self.voix = {}
        if os.path.exists(chemin):
            with open(chemin, encoding="utf-8") as f:
                self.voix = json.load(f)

    def _sauver(self):
        with open(self.chemin, "w", encoding="utf-8") as f:
            json.dump(self.voix, f, ensure_ascii=False, indent=2)

    def creer(self, client, langue="fr", accord_ecrit=False):
        if accord_ecrit is not True:
            return None, (
                "Accord écrit requis : uniquement sa propre voix, "
                "ou une voix avec accord clair."
            )
        self.voix[client] = {
            "langue": langue,
            "accord_ecrit": True,
            "date_accord": datetime.now(timezone.utc).isoformat(),
            "enregistrements": [],
            "versions": [],
            "version_active": None,
        }
        self._sauver()
        return self.voix[client], "ok"

    def ajouter_enregistrement(self, client, chemin_audio, texte):
        voix = self.voix.get(client)
        if not voix or voix["accord_ecrit"] is not True:
            return None, "Voix inconnue ou accord absent."
        voix["enregistrements"].append({"audio": chemin_audio, "texte": texte})
        self._sauver()
        return len(voix["enregistrements"]), "ok"

    def nouvelle_version(self, client, qualite_mesuree, *, validation=False):
        """Une version améliorée, mesurée avant mise en service."""
        voix = self.voix.get(client)
        if not voix or voix.get("accord_ecrit") is not True:
            return None, "Voix inconnue ou accord absent."
        if type(qualite_mesuree) not in (int, float) or not 0 <= qualite_mesuree <= 1:
            raise ValueError("Score attendu entre 0 et 1")
        version = {
            "numero": len(voix["versions"]) + 1,
            "qualite": qualite_mesuree,
            "enregistrements": len(voix["enregistrements"]),
            "date": datetime.now(timezone.utc).isoformat(),
        }
        voix["versions"].append(version)
        precedente = voix["version_active"]
        if validation is not True:
            resultat = "Proposition enregistrée, en attente de validation."
        elif precedente is None or qualite_mesuree > precedente["qualite"]:
            voix["version_active"] = version
            resultat = "Version de référence du registre mise à jour."
        else:
            resultat = "Version gardée en réserve, qualité inférieure."
        self._sauver()
        return version, resultat

    def revoquer(self, client):
        """Retirer les métadonnées du registre. Les fichiers sources restent sous le contrôle du titulaire."""
        if client in self.voix:
            del self.voix[client]
            self._sauver()
            return True
        return False

    def plan(self, client):
        voix = self.voix.get(client)
        if not voix:
            return None
        return {
            "client": client,
            "langue": voix["langue"],
            "enregistrements": len(voix["enregistrements"]),
            "textes_a_enregistrer": TEXTES_ENREGISTREMENT.get(
                voix["langue"], TEXTES_ENREGISTREMENT["fr"]
            ),
            "version_active": voix["version_active"],
            "dossier_renseigne": len(voix["enregistrements"]) >= 3,
            "pret_a_cloner": False,  # Aucun contrôle des droits et des sources dans ce registre.
        }
