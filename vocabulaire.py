"""Vocabulaire packaging France-Chine, branché aux oreilles et à la voix.

Niveau 2 de l'apprentissage :
- aux oreilles : le vocabulaire part en consigne à Whisper avant la
  transcription, pour entendre dorure, pelliculage, grammage du
  premier coup, en français comme en chinois
- à la voix : les prononciations partent à Voicebox, pour dire les
  mots métier et les noms propres correctement
"""

VOCABULAIRE_PACKAGING = {
    "fr": ["boîte rigide", "carton", "dorure", "pelliculage mat",
           "pelliculage brillant", "grammage", "contrecollage",
           "échantillon", "maquette", "devis", "contrôle qualité",
           "expédition", "douane", "délai de production", "finition",
           "impression", "découpe", "rainage", "collage", "vernis"],
    "zh": ["盒子", "纸板", "烫金", "哑膜", "亮膜", "克重", "裱糊",
           "样品", "效果图", "报价", "质量检查", "发货", "海关",
           "生产周期", "工艺", "印刷", "模切", "压痕", "粘合", "光油"],
}

PRONONCIATIONS = {
    "fr": {"Dupont": "du-pon", "Ollobu": "o-lo-bu",
           "pelliculage": "pé-li-cu-lage", "grammage": "gra-mage"},
    "zh": {"烫金": "tàng jīn", "样品": "yàng pǐn", "报价": "bào jià"},
}


def consigne_oreilles(langue="fr", vocabulaire_client=None):
    """Consigne envoyée à Whisper avant transcription."""
    mots = list(VOCABULAIRE_PACKAGING.get(langue, []))
    if vocabulaire_client:
        mots += [m for m in vocabulaire_client if m not in mots]
    if langue == "zh":
        return "包装行业词汇：" + "、".join(mots) + "。"
    return "Vocabulaire packaging : " + ", ".join(mots) + "."


def prononciations_voix(langue="fr", prononciations_client=None):
    """Prononciations envoyées à la voix Voicebox."""
    prononciations = dict(PRONONCIATIONS.get(langue, {}))
    if prononciations_client:
        prononciations.update(prononciations_client)
    return prononciations


def preparer_texte_voix(texte, langue="fr"):
    """Remplacer les mots difficiles par leur prononciation guidée."""
    for mot, prononciation in prononciations_voix(langue).items():
        if mot in texte and langue == "fr" and mot == "Ollobu":
            texte = texte.replace(mot, prononciation)
    return texte


def decrire_vocabulaire():
    lignes = []
    for langue, mots in VOCABULAIRE_PACKAGING.items():
        lignes.append(f"{langue} : {len(mots)} mots packaging, "
                      f"{len(PRONONCIATIONS.get(langue, {}))} prononciations")
    return "\n".join(lignes)
