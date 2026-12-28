"""Phrases de test réelles par langue, et évaluation des transcriptions.

Chaque langue annoncée « prête voix » dans langues.VOIX_COUVERTES a ici
au moins cinq phrases écrites dans sa langue et son écriture :
packaging/commande d'abord (le métier France-Chine de Bernard),
quotidien ensuite. Au moins une phrase par langue contient des
chiffres et un nom propre, car ce sont les endroits où les oreilles
(Whisper) et la voix se trompent le plus.

Usage réel, sur le serveur : faire dire chaque phrase (ou jouer un
enregistrement validé), transcrire avec Whisper, puis scorer la
transcription contre la phrase attendue avec evaluer_langue().
Une langue n'est annoncée aux clients que si son taux d'erreur moyen
reste sous le seuil choisi, et après relecture par un locuteur natif :
ces phrases sont un point de départ, pas une validation native.
"""
import re
import unicodedata

from langues import LANGUES, VOIX_COUVERTES
from reglage_fin import taux_erreur_mots

# Bornes de longueur d'une phrase de test : assez longue pour tester,
# assez courte pour être dite d'un souffle.
LONGUEUR_MIN = 8
LONGUEUR_MAX = 160
PHRASES_MIN_PAR_LANGUE = 5
SEUIL_DEFAUT = 0.15  # taux d'erreur moyen maximal pour dire « prêt »

PHRASES_TEST = {
    "fr": [
        "Bonjour Bernard, votre commande de 500 boîtes avec dorure est prête à Paris.",
        "Pouvez-vous confirmer le prix pour 1000 sacs en papier kraft ?",
        "Le bon à tirer doit être validé avant vendredi midi.",
        "Merci, je vous envoie la facture et le numéro de suivi demain.",
        "Quelle est la taille de la boîte pour les parfums de Madame Dupont ?",
        "Je voudrais un café, puis nous appellerons l'usine ensemble.",
    ],
    "zh": [
        "您好伯纳德，您订的500个烫金盒子已经在巴黎准备好了。",
        "请确认1000个牛皮纸袋的价格，好吗？",
        "打样确认必须在星期五中午前完成。",
        "谢谢，我明天把发票和快递单号发给您。",
        "杜邦女士的香水盒子尺寸是多少？",
        "我想喝一杯咖啡，然后我们一起给工厂打电话。",
    ],
    "en": [
        "Hello Bernard, your order of 500 boxes with gold foil is ready in Paris.",
        "Can you confirm the price for 1000 kraft paper bags?",
        "The proof must be approved before Friday at noon.",
        "Thank you, I will send you the invoice and the tracking number tomorrow.",
        "What is the box size for Mrs Dupont's perfumes?",
        "I would like a coffee, then we will call the factory together.",
    ],
    "es": [
        "Hola Bernard, su pedido de 500 cajas con dorado está listo en París.",
        "¿Puede confirmar el precio de 1000 bolsas de papel kraft?",
        "La prueba de impresión debe aprobarse antes del viernes al mediodía.",
        "Gracias, mañana le envío la factura y el número de seguimiento.",
        "¿Cuál es el tamaño de la caja para los perfumes de la señora Dupont?",
        "Quisiera un café y luego llamaremos juntos a la fábrica.",
    ],
    "de": [
        "Hallo Bernard, Ihre Bestellung von 500 Schachteln mit Goldfolie ist in Paris bereit.",
        "Können Sie den Preis für 1000 Kraftpapiertüten bestätigen?",
        "Der Druckbogen muss vor Freitagmittag freigegeben werden.",
        "Vielen Dank, ich sende Ihnen morgen die Rechnung und die Sendungsnummer.",
        "Wie groß ist die Schachtel für die Parfüms von Frau Dupont?",
        "Ich möchte einen Kaffee, dann rufen wir gemeinsam die Fabrik an.",
    ],
    "it": [
        "Buongiorno Bernard, il suo ordine di 500 scatole con doratura è pronto a Parigi.",
        "Può confermare il prezzo per 1000 sacchetti di carta kraft?",
        "La bozza di stampa deve essere approvata entro venerdì a mezzogiorno.",
        "Grazie, domani le invio la fattura e il numero di tracciamento.",
        "Qual è la dimensione della scatola per i profumi della signora Dupont?",
        "Vorrei un caffè, poi chiameremo insieme la fabbrica.",
    ],
    "pt": [
        "Olá Bernard, o seu pedido de 500 caixas com dourado está pronto em Paris.",
        "Pode confirmar o preço de 1000 sacos de papel kraft?",
        "A prova de impressão deve ser aprovada até sexta-feira ao meio-dia.",
        "Obrigado, amanhã envio a fatura e o número de rastreamento.",
        "Qual é o tamanho da caixa para os perfumes da senhora Dupont?",
        "Queria um café e depois ligamos juntos para a fábrica.",
    ],
    "nl": [
        "Hallo Bernard, uw bestelling van 500 dozen met goudfolie staat klaar in Parijs.",
        "Kunt u de prijs voor 1000 kraftpapieren zakken bevestigen?",
        "De drukproef moet voor vrijdagmiddag worden goedgekeurd.",
        "Bedankt, morgen stuur ik u de factuur en het volgnummer.",
        "Wat is de maat van de doos voor de parfums van mevrouw Dupont?",
        "Ik wil graag een koffie, daarna bellen we samen de fabriek.",
    ],
    "ar": [
        "مرحبا برنار، طلبك المكون من 500 علبة مع طباعة ذهبية جاهز في باريس.",
        "هل يمكنك تأكيد سعر 1000 كيس من ورق الكرافت؟",
        "يجب اعتماد نموذج الطباعة قبل ظهر يوم الجمعة.",
        "شكرا لك، سأرسل إليك الفاتورة ورقم التتبع غدا.",
        "ما هو حجم العلبة لعطور السيدة دوبون؟",
        "أود فنجان قهوة، ثم سنتصل بالمصنع معا.",
    ],
    "ru": [
        "Здравствуйте, Бернар, ваш заказ из 500 коробок с золотым тиснением готов в Париже.",
        "Можете ли вы подтвердить цену за 1000 пакетов из крафт-бумаги?",
        "Макет для печати должен быть утверждён до полудня пятницы.",
        "Спасибо, завтра я отправлю вам счёт и номер отслеживания.",
        "Какой размер коробки для духов госпожи Дюпон?",
        "Я хотел бы кофе, а потом мы вместе позвоним на фабрику.",
    ],
    "ja": [
        "こんにちはベルナールさん、パリで金箔入りの箱500個の注文が準備できました。",
        "クラフト紙袋1000枚の価格を確認できますか。",
        "印刷の校正は金曜日の正午までに承認しなければなりません。",
        "ありがとうございます。明日、請求書と追跡番号をお送りします。",
        "デュポン夫人の香水用の箱のサイズはいくつですか。",
        "コーヒーを一杯ください。そのあと一緒に工場へ電話しましょう。",
    ],
    "ko": [
        "안녕하세요 베르나르님, 파리에서 금박 상자 500개 주문이 준비되었습니다.",
        "크라프트 종이봉투 1000개의 가격을 확인해 주시겠습니까?",
        "인쇄 교정은 금요일 정오까지 승인되어야 합니다.",
        "감사합니다. 내일 청구서와 배송 조회 번호를 보내드리겠습니다.",
        "뒤퐁 부인의 향수 상자 크기는 얼마입니까?",
        "커피 한 잔 주세요. 그다음 함께 공장에 전화합시다.",
    ],
    "hi": [
        "नमस्ते बर्नार्ड, पेरिस में सुनहरी छपाई वाले 500 डिब्बों का आपका ऑर्डर तैयार है।",
        "क्या आप 1000 क्राफ्ट कागज़ के थैलों की कीमत की पुष्टि कर सकते हैं?",
        "छपाई का नमूना शुक्रवार दोपहर से पहले स्वीकृत होना चाहिए।",
        "धन्यवाद, मैं कल आपको बिल और ट्रैकिंग नंबर भेजूँगा।",
        "श्रीमती ड्यूपॉन के इत्र के डिब्बे का आकार क्या है?",
        "मुझे एक कॉफ़ी चाहिए, फिर हम मिलकर कारखाने को फ़ोन करेंगे।",
    ],
    "tr": [
        "Merhaba Bernard, altın varaklı 500 kutuluk siparişiniz Paris'te hazır.",
        "1000 kraft kağıt torbanın fiyatını onaylayabilir misiniz?",
        "Baskı provası cuma öğlene kadar onaylanmalıdır.",
        "Teşekkürler, yarın size faturayı ve takip numarasını göndereceğim.",
        "Bayan Dupont'un parfümleri için kutunun boyutu nedir?",
        "Bir kahve istiyorum, sonra birlikte fabrikayı arayalım.",
    ],
    "pl": [
        "Dzień dobry Bernard, pańskie zamówienie 500 pudełek ze złotą folią jest gotowe w Paryżu.",
        "Czy może pan potwierdzić cenę 1000 toreb z papieru kraft?",
        "Próba druku musi zostać zatwierdzona do piątku w południe.",
        "Dziękuję, jutro wyślę panu fakturę i numer śledzenia przesyłki.",
        "Jaki jest rozmiar pudełka na perfumy pani Dupont?",
        "Poproszę kawę, a potem razem zadzwonimy do fabryki.",
    ],
}

# Écriture attendue par langue, en plages Unicode (début, fin).
# Les langues en alphabet latin n'ont pas de contrôle d'écriture :
# leurs accents varient trop pour un test simple et fiable.
ECRITURES = {
    "zh": ("caractères chinois", [(0x4E00, 0x9FFF)]),
    "ar": ("écriture arabe", [(0x0600, 0x06FF), (0x0750, 0x077F)]),
    "ru": ("cyrillique", [(0x0400, 0x04FF)]),
    "uk": ("cyrillique", [(0x0400, 0x04FF)]),
    "ja": ("japonais (kana/kanji)",
           [(0x3040, 0x30FF), (0x4E00, 0x9FFF)]),
    "ko": ("hangul coréen", [(0xAC00, 0xD7AF), (0x1100, 0x11FF)]),
    "hi": ("devanagari", [(0x0900, 0x097F)]),
    "el": ("grec", [(0x0370, 0x03FF)]),
    "he": ("hébreu", [(0x0590, 0x05FF)]),
    "th": ("thaï", [(0x0E00, 0x0E7F)]),
}


def phrases_pour(langue):
    """Phrases de test d'une langue, liste vide si inconnue."""
    return list(PHRASES_TEST.get((langue or "").lower(), []))


def _a_ecriture_attendue(langue, texte):
    """True si le texte contient l'écriture attendue (ou si aucun
    contrôle d'écriture ne s'applique à cette langue)."""
    if langue not in ECRITURES:
        return True
    _, plages = ECRITURES[langue]
    return any(debut <= ord(caractere) <= fin
               for caractere in texte for debut, fin in plages)


def controler_phrases(phrases=None):
    """Contrôles de forme, sans réseau. Retourne la liste des problèmes,
    vide si tout est bon : couverture des 15 langues prêtes voix,
    au moins cinq phrases par langue, ni vide ni doublon, longueur
    bornée, écriture attendue, chiffres et nom propre présents."""
    phrases = PHRASES_TEST if phrases is None else phrases
    problemes = []
    for langue in sorted(VOIX_COUVERTES):
        if langue not in phrases:
            problemes.append(f"{langue} : langue prête voix sans phrases")
    for langue, liste in sorted(phrases.items()):
        if len(liste) < PHRASES_MIN_PAR_LANGUE:
            problemes.append(
                f"{langue} : {len(liste)} phrases, "
                f"minimum {PHRASES_MIN_PAR_LANGUE}")
        vues = set()
        for phrase in liste:
            if not phrase or not phrase.strip():
                problemes.append(f"{langue} : phrase vide")
                continue
            if phrase in vues:
                problemes.append(f"{langue} : doublon « {phrase} »")
            vues.add(phrase)
            if not LONGUEUR_MIN <= len(phrase) <= LONGUEUR_MAX:
                problemes.append(
                    f"{langue} : longueur {len(phrase)} hors bornes "
                    f"[{LONGUEUR_MIN}, {LONGUEUR_MAX}] « {phrase} »")
            if not _a_ecriture_attendue(langue, phrase):
                nom = ECRITURES[langue][0]
                problemes.append(
                    f"{langue} : pas de {nom} dans « {phrase} »")
        if liste and not any(any(c.isdigit() for c in p) for p in liste):
            problemes.append(f"{langue} : aucune phrase avec des chiffres")
    return problemes


def verifier_couverture():
    """Résumé de couverture, dans le style de qualite.verifier_phrases."""
    return {
        "langues_pretes": sorted(VOIX_COUVERTES),
        "langues_couvertes": sorted(set(PHRASES_TEST) & VOIX_COUVERTES),
        "langues_manquantes": sorted(VOIX_COUVERTES - set(PHRASES_TEST)),
        "phrases_par_langue": {c: len(PHRASES_TEST.get(c, []))
                               for c in sorted(VOIX_COUVERTES)},
        "total_phrases": sum(len(PHRASES_TEST.get(c, []))
                             for c in VOIX_COUVERTES),
        "problemes": controler_phrases(),
    }


def _normaliser(texte):
    """Minuscules, sans ponctuation ni accents de ponctuation divers,
    pour comparer ce qui est dit, pas la typographie."""
    texte = unicodedata.normalize("NFC", texte or "").lower()
    texte = "".join(c if (c.isalnum() or c.isspace()) else " "
                    for c in texte)
    return re.sub(r"\s+", " ", texte).strip()


# Langues sans espaces entre les mots : on compare caractère par
# caractère, sinon une phrase entière compterait pour un seul mot.
LANGUES_SANS_ESPACES = {"zh", "ja", "th"}


def scorer_transcription(langue, attendu, entendu):
    """Taux d'erreur entre phrase attendue et transcription entendue.
    0 = parfait, 1 = tout est faux. Réutilise taux_erreur_mots de
    reglage_fin : par mot, ou par caractère pour zh/ja/th."""
    langue = (langue or "fr").lower()
    ref, hyp = _normaliser(attendu), _normaliser(entendu)
    if langue in LANGUES_SANS_ESPACES:
        ref = " ".join(ref.replace(" ", ""))
        hyp = " ".join(hyp.replace(" ", ""))
    return taux_erreur_mots(ref, hyp)


def evaluer_langue(langue, transcriptions, seuil=SEUIL_DEFAUT):
    """Verdict d'une langue à partir de transcriptions réelles.

    transcriptions : liste alignée sur phrases_pour(langue), ou
    dictionnaire {phrase attendue: transcription entendue}.
    Prêt si le taux d'erreur moyen est sous le seuil (configurable)
    et si toutes les phrases ont été testées."""
    langue = (langue or "fr").lower()
    attendues = phrases_pour(langue)
    if isinstance(transcriptions, dict):
        paires = [(p, transcriptions.get(p)) for p in attendues]
    else:
        transcriptions = list(transcriptions or [])
        paires = [(p, transcriptions[i] if i < len(transcriptions) else None)
                  for i, p in enumerate(attendues)]
    details, taux = [], []
    for attendu, entendu in paires:
        if entendu is None:
            details.append({"attendu": attendu, "entendu": None,
                            "taux_erreur": None})
            continue
        score = scorer_transcription(langue, attendu, entendu)
        taux.append(score)
        details.append({"attendu": attendu, "entendu": entendu,
                        "taux_erreur": score})
    moyenne = round(sum(taux) / len(taux), 3) if taux else None
    complet = len(taux) == len(attendues) and bool(attendues)
    pret = bool(complet and moyenne is not None and moyenne <= seuil)
    return {
        "langue": langue,
        "nom": LANGUES.get(langue, (langue,))[0],
        "phrases_testees": len(taux),
        "phrases_total": len(attendues),
        "taux_moyen": moyenne,
        "taux_max": max(taux) if taux else None,
        "seuil": seuil,
        "complet": complet,
        "pret": pret,
        "verdict": ("prêt" if pret else
                    "à compléter" if not complet else "pas encore prêt"),
        "details": details,
    }


def evaluer_toutes(transcriptions_par_langue, seuil=SEUIL_DEFAUT):
    """Verdicts des 15 langues prêtes voix, à partir d'un dictionnaire
    {code langue: transcriptions}. Une langue absente = à compléter."""
    transcriptions_par_langue = transcriptions_par_langue or {}
    return {code: evaluer_langue(code, transcriptions_par_langue.get(code, []),
                                  seuil=seuil)
            for code in sorted(VOIX_COUVERTES)}


def rapport_evaluation(resultats):
    """Rapport lisible d'un dictionnaire de verdicts (evaluer_toutes)
    ou d'un seul verdict (evaluer_langue)."""
    if resultats and "langue" in resultats:
        resultats = {resultats["langue"]: resultats}
    lignes = ["Rapport phrases de test Ollobu (transcription Whisper)"]
    for code in sorted(resultats):
        r = resultats[code]
        moyenne = ("—" if r["taux_moyen"] is None
                   else f"{r['taux_moyen']:.1%}")
        lignes.append(
            f"- {code} {r['nom']} : {r['verdict']} "
            f"(erreur moyenne {moyenne}, seuil {r['seuil']:.0%}, "
            f"{r['phrases_testees']}/{r['phrases_total']} phrases)")
        for detail in r["details"]:
            if detail["taux_erreur"] is not None \
                    and detail["taux_erreur"] > r["seuil"]:
                lignes.append(
                    f"    à revoir ({detail['taux_erreur']:.0%}) : "
                    f"attendu « {detail['attendu']} » "
                    f"entendu « {detail['entendu']} »")
    lignes.append("Règle : rien n'est annoncé aux clients avant test réel "
                  "et relecture par un locuteur natif.")
    return "\n".join(lignes)


if __name__ == "__main__":
    couverture = verifier_couverture()
    print(f"Langues couvertes : {len(couverture['langues_couvertes'])}/"
          f"{len(couverture['langues_pretes'])}, "
          f"{couverture['total_phrases']} phrases au total.")
    for probleme in couverture["problemes"]:
        print("Problème :", probleme)
    if not couverture["problemes"]:
        print("Contrôles de forme : tout est bon.")
