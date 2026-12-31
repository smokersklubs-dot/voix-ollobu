"""Harnais de latence Ollobu : mesurer avant d'annoncer.

Mesure séparée, sur le serveur CPU de Bernard, des quatre maillons :
    oreilles  Whisper        (audio -> texte)
    cerveau   Ollama / Qwen  (texte -> réponse courte)
    voix      Voicebox/Piper (texte -> audio)
    serveur   serveur vocal  (GET /etat, le coût du serveur lui-même)

Adresses par variables d'environnement, hors du code, comme le reste
du projet. Aucune clé ni aucun jeton n'est jamais affiché.
    WHISPER_URL        ex http://localhost:9000
                       (POST /v1/audio/transcriptions, API compatible OpenAI)
    MODELE_LOCAL_URL   ex http://localhost:11434   (Ollama, déjà utilisé)
    MODELE_LOCAL_NOM   ex qwen3:8b                 (déjà utilisé)
    VOICEBOX_URL       ex http://localhost:17493   (déjà utilisé)
    PIPER_URL          ex http://localhost:5000    (si défini, remplace
                       Voicebox pour la voix : POST {"text": ...})
    SERVEUR_VOCAL_URL  ex http://localhost:8770
    VOIX_JETON         jeton du serveur vocal, envoyé en en-tête,
                       jamais affiché (déjà utilisé par serveur_vocal.py)
    LATENCE_TIMEOUT_S  délai maximal par mesure, en secondes (défaut 30)

Lancement :
    python3 latence.py --simulation   fausses mesures déterministes,
                                      aucun réseau, pour tester le harnais
    python3 latence.py --reel         vraies mesures sur le serveur
    python3 latence.py --reel --repetitions 10 --budget 1.5
    python3 latence.py --simulation --composants cerveau,voix

Budget cible par défaut : première réponse (oreilles + cerveau + voix,
somme des p95 séparés) sous 1,5 seconde. Ce n'est pas un p95 de bout
en bout ; celui-ci doit être mesuré séparément. Le serveur /etat est mesuré à part,
il ne compte pas dans le budget de la première réponse.
"""
import argparse
import io
import json
import math
import os
import struct
import time
import urllib.parse
import urllib.request
import wave

COMPOSANTS = ("oreilles", "cerveau", "voix", "serveur")
BUDGET_DEFAUT_S = 1.5
REPETITIONS_DEFAUT = 5

# Fausses mesures de simulation, en secondes : une base par maillon et
# une petite variation déterministe selon le numéro de répétition.
# Aucun hasard, aucun réseau, aucun sommeil : mêmes chiffres à chaque fois.
_SIMULATION_BASE = {"oreilles": 0.35, "cerveau": 0.55,
                    "voix": 0.30, "serveur": 0.02}


def _url_env(nom, defaut):
    return os.environ.get(nom, defaut).rstrip("/")


def configuration():
    """Adresses des maillons, lues dans l'environnement. Le jeton n'y
    figure pas : il est lu au moment de l'appel, jamais rapporté."""
    return {
        "oreilles": _url_env("WHISPER_URL", "http://localhost:9000"),
        "cerveau": _url_env("MODELE_LOCAL_URL", "http://localhost:11434"),
        "voix": (_url_env("PIPER_URL", "") or
                 _url_env("VOICEBOX_URL", "http://localhost:17493")),
        "serveur": _url_env("SERVEUR_VOCAL_URL", "http://localhost:8770"),
        "modele": os.environ.get("MODELE_LOCAL_NOM", "qwen3:8b"),
        "voix_moteur": "piper" if os.environ.get("PIPER_URL") else "voicebox",
        "timeout_s": float(os.environ.get("LATENCE_TIMEOUT_S", "30")),
    }


def _url_sans_secret(url):
    """URL affichable : identifiant et mot de passe éventuels retirés."""
    parties = urllib.parse.urlsplit(url)
    hote = parties.hostname or ""
    if parties.port:
        hote = f"{hote}:{parties.port}"
    return urllib.parse.urlunsplit(
        (parties.scheme, hote, parties.path, "", ""))


def percentile(valeurs, rang):
    """Percentile par interpolation linéaire (méthode habituelle).
    percentile([1, 2, 3, 4], 50) == 2.5 ; liste vide -> None."""
    if not valeurs:
        return None
    triees = sorted(valeurs)
    if len(triees) == 1:
        return round(triees[0], 3)
    position = (len(triees) - 1) * (rang / 100)
    bas, haut = math.floor(position), math.ceil(position)
    if bas == haut:
        return round(triees[int(position)], 3)
    part = position - bas
    return round(triees[bas] * (1 - part) + triees[haut] * part, 3)


def resumer(mesures, echecs=0, erreurs=None):
    """Résumé d'un maillon : nombre, moyenne, p50, p95, échecs."""
    return {
        "mesures_s": [round(m, 3) for m in mesures],
        "nombre": len(mesures),
        "echecs": echecs,
        "erreurs": list(erreurs or []),
        "moyenne_s": round(sum(mesures) / len(mesures), 3) if mesures else None,
        "p50_s": percentile(mesures, 50),
        "p95_s": percentile(mesures, 95),
        "min_s": round(min(mesures), 3) if mesures else None,
        "max_s": round(max(mesures), 3) if mesures else None,
    }


def _mesure_simulee(composant, repetition):
    base = _SIMULATION_BASE[composant]
    variation = ((repetition * 37) % 11 - 5) / 100  # -0,05 .. +0,05
    return round(base * (1 + variation), 3)


def _wav_silence(duree_s=1.0, frequence=16000):
    """Petit WAV de silence en mémoire, pour sonder les oreilles."""
    tampon = io.BytesIO()
    with wave.open(tampon, "wb") as fichier:
        fichier.setnchannels(1)
        fichier.setsampwidth(2)
        fichier.setframerate(frequence)
        fichier.writeframes(struct.pack(
            f"<{int(duree_s * frequence)}h",
            *([0] * int(duree_s * frequence))))
    return tampon.getvalue()


def _appel_reel(composant, config):
    """Un appel réel à un maillon. Lève une exception si ça échoue.
    Jamais appelé par les tests ni par le mode simulation."""
    timeout = config["timeout_s"]
    if composant == "serveur":
        entetes = {}
        jeton = os.environ.get("VOIX_JETON", "")
        if jeton:
            entetes["X-Voix-Jeton"] = jeton
        requete = urllib.request.Request(
            config["serveur"] + "/etat", headers=entetes, method="GET")
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            reponse.read()
    elif composant == "cerveau":
        corps = json.dumps({
            "model": config["modele"],
            "messages": [{"role": "user",
                          "content": "Réponds en une phrase courte : "
                                     "la commande de 500 boîtes est-elle prête ?"}],
            "stream": False, "max_tokens": 40,
        }).encode()
        requete = urllib.request.Request(
            config["cerveau"] + "/v1/chat/completions", data=corps,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            reponse.read()
    elif composant == "voix" and config["voix_moteur"] == "piper":
        corps = json.dumps(
            {"text": "Bonjour Bernard, votre commande est prête."}).encode()
        requete = urllib.request.Request(
            config["voix"] + "/", data=corps,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            reponse.read()
    elif composant == "voix":
        corps = json.dumps({
            "model": "voicebox",
            "voice": os.environ.get("VOICEBOX_VOIX", "default"),
            "input": "Bonjour Bernard, votre commande est prête.",
            "response_format": "mp3",
        }).encode()
        requete = urllib.request.Request(
            config["voix"] + "/v1/audio/speech", data=corps,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            reponse.read()
    elif composant == "oreilles":
        frontiere = "----ollobu-latence"
        audio = _wav_silence()
        corps = b"".join([
            f"--{frontiere}\r\n".encode(),
            b'Content-Disposition: form-data; name="file"; '
            b'filename="test.wav"\r\nContent-Type: audio/wav\r\n\r\n',
            audio, b"\r\n",
            f"--{frontiere}\r\n".encode(),
            b'Content-Disposition: form-data; name="model"\r\n\r\n',
            os.environ.get("WHISPER_MODELE", "whisper-1").encode(), b"\r\n",
            f"--{frontiere}--\r\n".encode(),
        ])
        requete = urllib.request.Request(
            config["oreilles"] + "/v1/audio/transcriptions", data=corps,
            headers={"Content-Type":
                     f"multipart/form-data; boundary={frontiere}"},
            method="POST")
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            reponse.read()
    else:
        raise ValueError(f"Composant inconnu : {composant}")


def mesurer(composants=None, repetitions=REPETITIONS_DEFAUT,
            budget_s=BUDGET_DEFAUT_S, simulation=True, config=None):
    """Mesure chaque maillon demandé, repetitions fois.

    simulation=True (défaut, sûr) : fausses mesures déterministes,
    aucun appel réseau. simulation=False : vrais appels, à lancer
    uniquement sur le serveur, jamais depuis les tests.
    Un maillon injoignable compte des échecs, il ne plante pas tout."""
    composants = list(composants or COMPOSANTS)
    inconnus = [c for c in composants if c not in COMPOSANTS]
    if inconnus:
        raise ValueError(f"Composants inconnus : {', '.join(inconnus)} "
                         f"(connus : {', '.join(COMPOSANTS)})")
    if type(repetitions) is not int or repetitions < 1:
        raise ValueError("Il faut au moins une répétition entière.")
    if type(budget_s) not in (int, float) or not math.isfinite(budget_s) or budget_s <= 0:
        raise ValueError("Le budget doit être un nombre positif fini.")
    if len(set(composants)) != len(composants):
        raise ValueError("Composants dupliqués.")
    config = config or configuration()
    resultats = {}
    for composant in composants:
        mesures, erreurs = [], []
        for repetition in range(repetitions):
            if simulation:
                mesures.append(_mesure_simulee(composant, repetition))
                continue
            debut = time.perf_counter()
            try:
                _appel_reel(composant, config)
                mesures.append(time.perf_counter() - debut)
            except Exception as erreur:  # maillon éteint, timeout, etc.
                erreurs.append(f"{type(erreur).__name__} : {erreur}")
        resultats[composant] = resumer(mesures, echecs=len(erreurs),
                                       erreurs=erreurs[:3])
    return {
        "mode": "simulation" if simulation else "réel",
        "repetitions": repetitions,
        "budget_s": budget_s,
        "adresses": {c: _url_sans_secret(config[c]) for c in composants},
        "composants": resultats,
        "qualification_conversation": False,
        "nature_mesure": "estimation_maillons_separes",
        **_verdict(resultats, budget_s),
    }


def _verdict(resultats, budget_s):
    """Première réponse estimée = oreilles + cerveau + voix.
    Le serveur /etat est un coût à part, hors budget."""
    maillons = [c for c in ("oreilles", "cerveau", "voix") if c in resultats]
    complet = len(maillons) == 3 and all(
        resultats[c]["p50_s"] is not None and resultats[c]["echecs"] == 0
        for c in maillons)
    if not complet:
        return {"premiere_reponse_p50_s": None,
                "premiere_reponse_p95_s": None,
                "budget_respecte": False,
                "verdict": "incomplet : il manque un maillon "
                           "(oreilles, cerveau, voix) ou il a échoué"}
    p50 = round(sum(resultats[c]["p50_s"] for c in maillons), 3)
    p95 = round(sum(resultats[c]["p95_s"] for c in maillons), 3)
    respecte = p95 <= budget_s
    verdict = (f"budget respecté : somme des p95 séparés {p95} s "
               f"sous {budget_s} s (somme des p50 {p50} s)" if respecte else
               f"budget dépassé : somme des p95 séparés {p95} s "
               f"au-dessus de {budget_s} s (somme des p50 {p50} s), "
               "regarder le maillon le plus lent")
    return {"premiere_reponse_p50_s": p50,
            "premiere_reponse_p95_s": p95,
            "budget_respecte": respecte,
            "verdict": verdict}


def rapport_latence(resultat):
    """Rapport lisible, sans aucune clé ni jeton."""
    lignes = [
        f"Latence Ollobu, mode {resultat['mode']}, "
        f"{resultat['repetitions']} répétitions par maillon",
    ]
    for composant in COMPOSANTS:
        if composant not in resultat["composants"]:
            continue
        r = resultat["composants"][composant]
        adresse = resultat["adresses"].get(composant, "")
        if r["nombre"] == 0:
            lignes.append(f"- {composant} ({adresse}) : aucun succès, "
                          f"{r['echecs']} échecs")
        else:
            lignes.append(
                f"- {composant} ({adresse}) : p50 {r['p50_s']} s, "
                f"p95 {r['p95_s']} s, moyenne {r['moyenne_s']} s, "
                f"{r['nombre']} mesures, {r['echecs']} échecs")
        for erreur in r["erreurs"]:
            lignes.append(f"    échec : {erreur}")
    lignes.append(f"Verdict : {resultat['verdict']}.")
    lignes.append("Estimation par maillons séparés : ne qualifie pas une réponse audible utile de bout en bout.")
    if resultat["mode"] == "simulation":
        lignes.append("Simulation : chiffres inventés et déterministes, "
                      "la latence réelle se mesure avec --reel sur le serveur.")
    return "\n".join(lignes)


def main(argv=None):
    analyseur = argparse.ArgumentParser(
        description="Mesurer la latence Ollobu, maillon par maillon.")
    mode = analyseur.add_mutually_exclusive_group()
    mode.add_argument("--simulation", action="store_true",
                      help="fausses mesures déterministes, aucun réseau "
                           "(mode par défaut)")
    mode.add_argument("--reel", action="store_true",
                      help="vraies mesures sur le serveur CPU "
                           "(Whisper, Ollama, Voicebox/Piper, /etat)")
    analyseur.add_argument("--repetitions", type=int,
                           default=REPETITIONS_DEFAUT,
                           help="mesures par maillon (défaut 5)")
    analyseur.add_argument("--budget", type=float, default=BUDGET_DEFAUT_S,
                           help="budget première réponse en secondes "
                                "(défaut 1.5)")
    analyseur.add_argument("--composants", default=",".join(COMPOSANTS),
                           help="maillons à mesurer, séparés par des "
                                "virgules : oreilles,cerveau,voix,serveur")
    arguments = analyseur.parse_args(argv)
    composants = [c.strip() for c in arguments.composants.split(",")
                  if c.strip()]
    resultat = mesurer(composants=composants,
                       repetitions=arguments.repetitions,
                       budget_s=arguments.budget,
                       simulation=not arguments.reel)
    print(rapport_latence(resultat))
    return 0 if resultat["budget_respecte"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
