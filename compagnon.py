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
from cerveau_local import reflechir


def cerveau_compagnon(texte, historique=None, langue="fr"):
    """Cerveau du compagnon : modèle local d'abord, démo en repli.

    Confidentialité d'abord, choix de Bernard : le modèle local sur
    le serveur répond. S'il est injoignable, repli propre sur le
    cerveau de démonstration, jamais de silence.
    """
    reponse, etat = reflechir(texte, historique=historique, langue=langue)
    if reponse:
        return reponse
    return cerveau_demo(texte)


class AppelCompagnon:
    """Un appel vocal complet avec le compagnon de Bernard."""

    def __init__(self, cerveau=None, profil="bernard", client="bernard",
                 langue="fr", apprentissage=None):
        self.langue_cerveau = langue
        self.appel = AppelVocal(
            profil=profil,
            cerveau=cerveau or (lambda texte: cerveau_compagnon(
                texte, langue=self.langue_cerveau)))
        self.client = client
        self.langue = langue
        self.apprentissage = apprentissage or Apprentissage()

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
