"""Tests latence + phrases de test Ollobu. Simulation uniquement :
aucun appel réseau, le mode réel de latence n'est jamais lancé ici.
Lancement : python3 test_latence_phrases.py"""
import os

from langues import VOIX_COUVERTES
from phrases_test import (PHRASES_TEST, controler_phrases, evaluer_langue,
                          evaluer_toutes, phrases_pour, rapport_evaluation,
                          scorer_transcription, verifier_couverture)

# --- Couverture des 15 langues prêtes voix ---
assert VOIX_COUVERTES == {"fr", "zh", "en", "es", "de", "it", "pt", "nl",
                          "ar", "ru", "ja", "ko", "hi", "tr", "pl"}
couverture = verifier_couverture()
assert couverture["langues_manquantes"] == [], couverture
assert len(couverture["langues_couvertes"]) == 15
assert all(n >= 5 for n in couverture["phrases_par_langue"].values())
assert couverture["total_phrases"] >= 75
assert controler_phrases() == [], controler_phrases()
for langue in VOIX_COUVERTES:
    phrases = phrases_pour(langue)
    assert len(phrases) == len(set(phrases)), langue  # aucun doublon
    assert all(p.strip() for p in phrases), langue
    assert any(any(c.isdigit() for c in p) for p in phrases), langue

# --- Contrôles d'écriture : la bonne écriture passe, la mauvaise casse ---
assert controler_phrases({"zh": ["您好，您的盒子订单500个已经准备好了。"] * 1
                          + phrases_pour("zh")[1:]}) != []  # doublon détecté
_mauvaises = dict(PHRASES_TEST)
_mauvaises["zh"] = ["Bonjour, votre commande de 500 boites est prete."] \
    + phrases_pour("zh")[1:]
assert any("zh" in p and "chinois" in p
           for p in controler_phrases(_mauvaises)), controler_phrases(_mauvaises)
for _langue in ("ar", "ru", "ja", "ko", "hi"):
    _copie = dict(PHRASES_TEST)
    _copie[_langue] = ["Hello, your order of 500 boxes is ready."] \
        + phrases_pour(_langue)[1:]
    assert any(_langue in p for p in controler_phrases(_copie)), _langue
# Phrase vide, trop courte, langue manquante : détectées aussi
assert controler_phrases({"fr": ["", "court"]}) != []

# --- Scoring : parfait, proche, mauvais, chinois caractère par caractère ---
assert scorer_transcription("fr", phrases_pour("fr")[0],
                            phrases_pour("fr")[0]) == 0.0
# Ponctuation et casse ne comptent pas
assert scorer_transcription("fr", "Bonjour Bernard, ça va ?",
                            "bonjour bernard ça va") == 0.0
_proche = scorer_transcription(
    "fr", "votre commande de boîtes est prête",
    "votre commande de boîtes est prête")
assert _proche == 0.0
_mauvais = scorer_transcription(
    "fr", "votre commande de cinq cents boîtes est prête",
    "le chat dort sur le canapé du salon")
assert _mauvais > 0.5, _mauvais
assert scorer_transcription("zh", phrases_pour("zh")[0],
                            phrases_pour("zh")[0]) == 0.0
_zh_proche = scorer_transcription("zh", "您的盒子订单已经准备好了",
                                  "您的盒子订单已经准备好啦")
assert 0 < _zh_proche < 0.2, _zh_proche
assert scorer_transcription("zh", "您的盒子订单已经准备好了",
                            "今天天气非常好我们去公园") > 0.5

# --- Verdict par langue : prêt sous le seuil, pas prêt au-dessus ---
_parfaites = evaluer_langue("fr", phrases_pour("fr"))
assert _parfaites["pret"] is True and _parfaites["taux_moyen"] == 0.0
assert _parfaites["verdict"] == "prêt"
_ratees = evaluer_langue("fr", ["bla bla bla"] * len(phrases_pour("fr")))
assert _ratees["pret"] is False and _ratees["verdict"] == "pas encore prêt"
_partiel = evaluer_langue("fr", phrases_pour("fr")[:2])
assert _partiel["pret"] is False and _partiel["verdict"] == "à compléter"
# Seuil configurable : une petite erreur passe avec un seuil large
_une_erreur = list(phrases_pour("fr"))
_une_erreur[0] = _une_erreur[0].replace("Bernard", "Bernardd")
assert evaluer_langue("fr", _une_erreur, seuil=0.5)["pret"] is True
assert evaluer_langue("fr", _une_erreur, seuil=0.0)["pret"] is False
# Forme dictionnaire acceptée, rapport lisible
_par_dico = evaluer_langue("zh", {p: p for p in phrases_pour("zh")})
assert _par_dico["pret"] is True
_toutes = evaluer_toutes({"fr": phrases_pour("fr")})
assert len(_toutes) == 15 and _toutes["fr"]["pret"] is True
assert _toutes["ja"]["verdict"] == "à compléter"
_rapport = rapport_evaluation(_toutes)
assert "français" in _rapport and "prêt" in _rapport
assert "locuteur natif" in _rapport

# --- Latence : percentiles connus ---
from latence import (configuration, mesurer, percentile, rapport_latence,
                     resumer)
assert percentile([], 50) is None
assert percentile([2.0], 95) == 2.0
assert percentile([1, 2, 3, 4], 50) == 2.5
assert percentile([1, 2, 3, 4], 95) == 3.85
assert percentile([4, 1, 3, 2], 50) == 2.5  # ordre indifférent
_resume = resumer([0.1, 0.2, 0.3], echecs=1)
assert _resume["p50_s"] == 0.2 and _resume["echecs"] == 1
assert resumer([])["p50_s"] is None

# --- Latence : simulation déterministe, sans réseau ---
_sim1 = mesurer(simulation=True, repetitions=5, budget_s=1.5)
_sim2 = mesurer(simulation=True, repetitions=5, budget_s=1.5)
assert _sim1 == _sim2  # déterministe
assert _sim1["mode"] == "simulation"
assert set(_sim1["composants"]) == {"oreilles", "cerveau", "voix", "serveur"}
assert all(r["nombre"] == 5 and r["echecs"] == 0
           for r in _sim1["composants"].values())
assert _sim1["premiere_reponse_p50_s"] is not None
assert _sim1["premiere_reponse_p95_s"] >= _sim1["premiere_reponse_p50_s"]
# Le serveur /etat ne compte pas dans la première réponse
_total = round(sum(_sim1["composants"][c]["p50_s"]
                   for c in ("oreilles", "cerveau", "voix")), 3)
assert _sim1["premiere_reponse_p50_s"] == _total

# --- Verdict budget : large = respecté, minuscule = dépassé ---
assert mesurer(simulation=True, budget_s=10.0)["budget_respecte"] is True
_depasse = mesurer(simulation=True, budget_s=0.01)
assert _depasse["budget_respecte"] is False
assert "budget dépassé" in _depasse["verdict"]
# Maillon manquant : verdict incomplet, pas de faux « prêt »
_partiel_lat = mesurer(composants=["cerveau"], simulation=True)
assert _partiel_lat["budget_respecte"] is False
assert "incomplet" in _partiel_lat["verdict"]
try:
    mesurer(composants=["inconnu"], simulation=True)
    raise AssertionError("composant inconnu accepté à tort")
except ValueError:
    pass

# --- Aucune clé affichée, même si l'environnement en contient ---
_ancien_jeton = os.environ.get("VOIX_JETON")
os.environ["VOIX_JETON"] = "jeton-secret-a-ne-jamais-afficher"
try:
    _rapport_lat = rapport_latence(mesurer(simulation=True))
    assert "jeton-secret" not in _rapport_lat
    assert "jeton-secret" not in str(configuration())
    assert "simulation" in _rapport_lat and "Verdict" in _rapport_lat
    assert "oreilles" in _rapport_lat and "p95" in _rapport_lat
finally:
    if _ancien_jeton is None:
        del os.environ["VOIX_JETON"]
    else:
        os.environ["VOIX_JETON"] = _ancien_jeton

print("Tous les tests latence et phrases passent "
      "(15 langues, simulation uniquement).")
