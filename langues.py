"""Toutes les langues : registre, détection, routage des moteurs.

Objectif Ollobu : chaque client parle sa langue, le compagnon
comprend et répond dans la même langue, sans réglage manuel.

Oreilles : Whisper comprend une centaine de langues et détecte
automatiquement celle qui est parlée.
Voix : Voicebox couvre 23 langues avec ses 9 moteurs ; au-delà,
routage vers le moteur qui couvre la langue demandée, et repli
propre avec message clair si aucune voix n'existe encore.
"""

LANGUES = {
    "fr": ("français", "fr-FR"), "zh": ("chinois", "zh-CN"),
    "en": ("anglais", "en-US"), "es": ("espagnol", "es-ES"),
    "de": ("allemand", "de-DE"), "it": ("italien", "it-IT"),
    "pt": ("portugais", "pt-BR"), "nl": ("néerlandais", "nl-NL"),
    "ar": ("arabe", "ar-SA"), "ru": ("russe", "ru-RU"),
    "ja": ("japonais", "ja-JP"), "ko": ("coréen", "ko-KR"),
    "hi": ("hindi", "hi-IN"), "tr": ("turc", "tr-TR"),
    "pl": ("polonais", "pl-PL"), "sv": ("suédois", "sv-SE"),
    "da": ("danois", "da-DK"), "no": ("norvégien", "no-NO"),
    "fi": ("finnois", "fi-FI"), "cs": ("tchèque", "cs-CZ"),
    "el": ("grec", "el-GR"), "he": ("hébreu", "he-IL"),
    "id": ("indonésien", "id-ID"), "vi": ("vietnamien", "vi-VN"),
    "th": ("thaï", "th-TH"), "uk": ("ukrainien", "uk-UA"),
    "ro": ("roumain", "ro-RO"), "hu": ("hongrois", "hu-HU"),
}

# Langues couvertes par la voix Voicebox au départ, à étendre par test
VOIX_COUVERTES = {"fr", "zh", "en", "es", "de", "it", "pt", "nl",
                  "ar", "ru", "ja", "ko", "hi", "tr", "pl"}


def normaliser_langue(code):
    code = (code or "fr").lower().replace("_", "-").split("-")[0]
    return code if code in LANGUES else "fr"


def profil_langue(code):
    code = normaliser_langue(code)
    nom, locale = LANGUES[code]
    return {
        "code": code, "nom": nom, "locale": locale,
        "oreilles": "whisper auto",
        "voix": "voicebox" if code in VOIX_COUVERTES else "à brancher",
        "pret": code in VOIX_COUVERTES,
    }


def langues_pretes():
    return sorted(VOIX_COUVERTES)


def decrire_langues():
    pretes = ", ".join(LANGUES[c][0] for c in langues_pretes())
    return (f"Langues prêtes en voix et oreilles : {pretes}.\n"
            "Oreilles Whisper : détection automatique, une centaine de langues.\n"
            "Chaque nouvelle langue de voix se branche par moteur et se teste "
            "avec des phrases réelles avant d'être annoncée aux clients.")
