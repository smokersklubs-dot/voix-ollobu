"""Tests du moteur vocal Ollobu. Lancement : python3 test_moteur_vocal.py"""
from moteur_vocal import MoteurVocal, decouper_phrases, decrire_profils

assert decouper_phrases("Bonjour Bernard. Ta commande avance bien !") == [
    "Bonjour Bernard.", "Ta commande avance bien !"]
assert "fr_FR-siwis-medium" in decrire_profils()
assert "zh-CN" in decrire_profils()
assert "Plan vocal" in MoteurVocal().decrire_plan("Bonjour Bernard. On y va.")
assert "interrompue" in MoteurVocal().interrompre()
assert "Moteur vocal" in MoteurVocal().etat()

print("Tous les tests du moteur vocal passent.")
