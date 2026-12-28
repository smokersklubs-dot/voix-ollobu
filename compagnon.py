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


class AppelCompagnon:
    """Un appel vocal complet avec le compagnon de Bernard."""

    def __init__(
        self,
        cerveau=None,
        profil="bernard",
        client="bernard",
        langue="fr",
        apprentissage=None,
        compagnon="demo",
    ):
        self.appel = AppelVocal(profil=profil, cerveau=cerveau or cerveau_demo)
        self.client = client
        self.langue = langue
        self.apprentissage = apprentissage
        self.compagnon = compagnon

    def demarrer(self):
        return self.appel.demarrer()

    def dire(self, texte_ou_transcription, corrige=None, satisfait=None):
        """Bernard a parlé, le texte est transcrit, le compagnon répond.

        Le carnet explicite peut observer chaque tour avec consentement. Les corrections déjà apprises et
        validées sont appliquées avant de répondre.
        """
        brut = nettoyer_transcription(texte_ou_transcription)
        propre = brut
        if self.apprentissage is not None:
            propre = self.apprentissage.traiter(
                brut,
                client=self.client,
                langue=self.langue,
                mode="call",
                compagnon=self.compagnon,
                corrige=corrige,
                satisfait=satisfait,
            )
        tour = self.appel.tour(propre)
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
    for phrase in [
        "bonjour compagnon",
        "où en est ma commande Dupont",
        "prépare un message pour la Chine",
        "merci au revoir",
    ]:
        tour = appel.dire(phrase)
        lignes.append(f"Bernard : {tour['entendu']}")
        lignes.append(f"Compagnon : {tour['reponse']}")
    lignes.append(appel.terminer())
    return "\n".join(lignes)


if __name__ == "__main__":
    print(simulation_compagnon())
