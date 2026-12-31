"""Appel avec le compagnon : la boucle vocale branchée sur ton outil.

Le compagnon, c'est ton bot généraliste : chef d'orchestre, mémoire,
spécialistes packaging et travail partagé. Ce module relie la voix
au compagnon, dans les deux sens :

    Bernard parle -> dictee.py écrit -> compagnon réfléchit et agit
         ^                                      |
         +------ voicebox.py parle <------------+

Le cerveau du compagnon se branche par une simple fonction :
texte entendu -> texte de réponse. En démonstration, cerveau_demo.
Avec ton outil complet, on branche son agent, puis le vrai modèle IA.
"""
from appel_vocal import AppelVocal, cerveau_demo
from dictee import nettoyer_transcription
from apprentissage import Apprentissage
from cerveau_local import reflechir, nom_modele


def cerveau_compagnon(texte, historique=None, langue="fr"):
    """Cerveau du compagnon : modèle local d'abord, démo en repli.

    Confidentialité d'abord, choix de Bernard : le modèle local sur
    le serveur répond. S'il est injoignable, repli propre sur le
    cerveau de démonstration, jamais de silence.
    """
    return _reponse_avec_source(texte, historique, langue)[0]


def _reponse_avec_source(texte, historique=None, langue="fr"):
    reponse, etat = reflechir(texte, historique=historique, langue=langue)
    if etat == "ok" and isinstance(reponse, str) and reponse.strip():
        return reponse, "api_modele_configure"
    return cerveau_demo(texte), "repli_demo"


class AppelCompagnon:
    """Un appel vocal complet avec le compagnon de Bernard."""

    def __init__(self, cerveau=None, profil="bernard", client="bernard",
                 langue="fr", apprentissage=None):
        self.langue_cerveau = langue
        self.source_reponse = "cerveau_injecte" if cerveau is not None else "non_execute"
        self.modele_demande = None
        self.appel = AppelVocal(
            profil=profil,
            cerveau=cerveau if cerveau is not None else self._repondre_local)
        self.client = client
        self.langue = langue
        self.apprentissage = apprentissage or Apprentissage()

    def _repondre_local(self, texte):
        self.modele_demande = nom_modele()
        self.source_reponse = "non_execute"
        reponse, self.source_reponse = _reponse_avec_source(
            texte, historique=self.appel.historique, langue=self.langue_cerveau)
        return reponse

    def demarrer(self):
        return self.appel.demarrer()

    def dire(self, texte_ou_transcription, corrige=None, satisfait=None):
        """Bernard a parlé, le texte est transcrit, le compagnon répond.

        L'apprentissage observe chaque tour : entendu, correction,
        satisfaction, latence. Les corrections déjà apprises et
        validées sont appliquées avant de répondre.
        """
        brut = nettoyer_transcription(texte_ou_transcription)
        propre = self.apprentissage.appliquer_corrections(brut)
        tour = self.appel.tour(propre)
        self.apprentissage.observer(
            self.client, self.langue, brut,
            corrige=corrige or (propre if propre != brut else None),
            satisfait=satisfait, latence=tour["latence_secondes"])
        return {
            "entendu": tour["entendu"],
            "reponse": tour["reponse"],
            "phrases_a_dire": tour["phrases"],
            "latence_secondes": tour["latence_secondes"],
            "source_reponse": self.source_reponse,
            "modele_demande": self.modele_demande,
            "audio_rendu": False,
            "qualification_conversation": False,
            "nature_latence": "texte_vers_plan_de_parole",
        }

    def interrompre(self):
        return self.appel.interrompre()

    def terminer(self):
        return self.appel.terminer()

    def resume(self):
        return self.appel.resume()


def simulation_compagnon():
    appel = AppelCompagnon()
    lignes = [appel.demarrer()]
    for phrase in ["bonjour compagnon",
                   "où en est ma commande Dupont",
                   "prépare un message pour la Chine",
                   "merci au revoir"]:
        tour = appel.dire(phrase)
        lignes.append(f"Bernard : {tour['entendu']}")
        lignes.append(f"Compagnon : {tour['reponse']}")
    lignes.append(appel.terminer())
    return "\n".join(lignes)


if __name__ == "__main__":
    print(simulation_compagnon())
