/**
 * Client micro Ollobu — capture navigateur, sans aucune dépendance.
 *
 * Usage en module ES (recommandé) :
 *   import { creerClientMicro } from "./client_micro.js";
 *   const micro = creerClientMicro({
 *     urlServeur: "https://voix.exemple.fr",   // fourni par l'application
 *     obtenirJeton: async () => jetonDuClient, // fourni par l'application
 *     demanderConsentement: async () => true,  // écran de consentement de l'app
 *     surTexte: (texte) => { ... },            // résultat d'une dictée
 *     surReponse: (reponse) => { ... },        // résultat d'un appel
 *     surErreur: (message) => { ... },         // message déjà en français
 *   });
 *
 * Usage en balise script (module) :
 *   <script type="module" src="./client_micro.js"></script>
 *   puis : window.OllobuMicro.creerClientMicro({ ... })
 *
 * Règles respectées ici :
 * - Aucune clé, aucun jeton en dur : tout vient de la configuration
 *   passée par l'application Ollobu.
 * - Indicateur d'écoute visible obligatoire dès que le micro est ouvert.
 *   Il ne peut pas être désactivé par la configuration.
 * - Consentement demandé avant la première écoute.
 * - HTTPS obligatoire (sauf localhost pour les tests de développement).
 * - Erreurs affichées en français simple.
 *
 * Contrat d'envoi (voir INTEGRATION_MICRO.md) :
 *   POST {urlServeur}/dictee  ou  POST {urlServeur}/appel
 *   En-têtes : Content-Type: application/json, X-Voix-Jeton: <jeton client>
 *   Corps JSON : { audio_base64, format_audio, langue, texte }
 *   Le champ "texte" reste vide quand l'audio est envoyé : c'est le
 *   serveur qui transcrit. Si l'application fournit déjà une
 *   transcription, elle peut la passer à envoyerTexte().
 */

const MESSAGES_ERREUR = {
  httpsRequis:
    "Le micro exige une page en HTTPS. Ouvrez Ollobu via son adresse sécurisée (https://), puis réessayez.",
  navigateurNonCompatible:
    "Ce navigateur ne permet pas d'utiliser le micro. Essayez un navigateur récent, à jour.",
  microRefuse:
    "L'accès au micro a été refusé. Autorisez le micro dans les réglages du navigateur, puis réessayez.",
  microIntrouvable:
    "Aucun micro n'a été trouvé sur cet appareil. Branchez un micro, puis réessayez.",
  microOccupe:
    "Le micro est déjà utilisé par une autre application. Fermez-la, puis réessayez.",
  consentementRefuse:
    "Sans votre accord, Ollobu ne peut pas écouter. Vous pouvez accepter quand vous voulez.",
  consentementManquant:
    "L'application doit d'abord demander votre accord avant d'ouvrir le micro.",
  serveurInjoignable:
    "Le serveur vocal Ollobu est injoignable. Vérifiez votre connexion, puis réessayez.",
  jetonRefuse:
    "Votre session vocale a expiré ou a été refusée. Reconnectez-vous à Ollobu, puis réessayez.",
  serveurErreur:
    "Le serveur vocal a rencontré un problème. Réessayez dans un instant.",
  delaiDepasse:
    "Le serveur vocal met trop de temps à répondre. Réessayez dans un instant.",
  configurationManquante:
    "La configuration vocale est incomplète : l'application doit fournir l'adresse du serveur et le jeton du client.",
};

const CONFIG_DEFAUT = {
  langue: "fr-FR",
  // Niveau sonore (0 à 1) au-dessus duquel on considère que l'on parle.
  seuilParole: 0.02,
  // Pendant la lecture d'une réponse, seuil plus haut pour ne pas
  // confondre la voix du haut-parleur avec celle de l'utilisateur.
  facteurSeuilInterruption: 2.5,
  // Silence, en millisecondes, qui marque la fin d'une phrase.
  silenceFinMs: 1200,
  // Durée maximale d'un enregistrement, protection anti-oubli.
  dureeMaxMs: 60000,
  delaiServeurMs: 30000,
  lireReponses: true, // lire la réponse de l'appel à voix haute
};

function estAdresseLocale(url) {
  try {
    const hote = new URL(url).hostname;
    return hote === "localhost" || hote === "127.0.0.1" || hote === "::1";
  } catch {
    return false;
  }
}

function blobVersBase64(blob) {
  return new Promise((resoudre, rejeter) => {
    const lecteur = new FileReader();
    lecteur.onload = () => {
      const resultat = String(lecteur.result || "");
      resoudre(resultat.includes(",") ? resultat.split(",")[1] : resultat);
    };
    lecteur.onerror = () => rejeter(new Error("lecture audio impossible"));
    lecteur.readAsDataURL(blob);
  });
}

function choisirFormatAudio() {
  if (typeof MediaRecorder === "undefined") return "";
  const candidats = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
    "audio/ogg;codecs=opus",
  ];
  return candidats.find((f) => MediaRecorder.isTypeSupported(f)) || "";
}

class ClientMicroOllobu {
  constructor(configuration = {}) {
    this.config = { ...CONFIG_DEFAUT, ...configuration };
    this.flux = null; // flux micro (MediaStream)
    this.contexteAudio = null;
    this.analyseur = null;
    this.enregistreur = null;
    this.morceaux = [];
    this.mode = null; // "push-to-talk" ou "mains-libres"
    this.route = "/appel"; // "/appel" ou "/dictee"
    this.ecouteActive = false;
    this.paroleEnCours = false;
    this.dernierSonFort = 0;
    this.debutParole = 0;
    this.boucleNiveau = null;
    this.minuteurMax = null;
    this.audioEnLecture = null;
    this.lectureEnCours = false;
    this.consentementObtenu = configuration.consentementDonne === true;
    this.indicateur = null;
  }

  // ---------- Erreurs et état ----------

  signalerErreur(message) {
    if (typeof this.config.surErreur === "function") {
      this.config.surErreur(message);
    }
  }

  signalerEtat(etat) {
    if (typeof this.config.surEtat === "function") {
      this.config.surEtat(etat); // "ecoute", "parole", "envoi", "lecture", "arrete"
    }
  }

  // ---------- Indicateur d'écoute visible, obligatoire ----------

  afficherIndicateur() {
    if (typeof document === "undefined") return;
    if (!this.indicateur) {
      // L'application peut fournir son propre élément ; sinon on en crée un.
      // Dans les deux cas le texte reste visible : pas d'écoute cachée.
      this.indicateur =
        this.config.elementIndicateur || document.createElement("div");
      if (!this.config.elementIndicateur) {
        this.indicateur.style.cssText = [
          "position:fixed", "left:50%", "bottom:16px",
          "transform:translateX(-50%)", "z-index:99999",
          "display:flex", "align-items:center", "gap:8px",
          "padding:8px 14px", "border-radius:999px",
          "background:#1a1a1a", "color:#fff",
          "font:14px system-ui, sans-serif",
          "box-shadow:0 2px 10px rgba(0,0,0,.35)",
        ].join(";");
        document.body.appendChild(this.indicateur);
      }
      this.indicateur.setAttribute("role", "status");
      this.indicateur.setAttribute("aria-live", "polite");
    }
    this.indicateur.innerHTML =
      '<span aria-hidden="true" style="width:10px;height:10px;border-radius:50%;' +
      'background:#e53935;display:inline-block"></span>' +
      "<span>Micro en écoute — Ollobu vous entend</span>";
    this.indicateur.style.display = "flex";
    this.indicateur.hidden = false;
  }

  masquerIndicateur() {
    if (this.indicateur) {
      this.indicateur.style.display = "none";
      this.indicateur.hidden = true;
    }
  }

  // ---------- Ouverture du micro ----------

  async verifierAvantEcoute() {
    if (!this.config.urlServeur ||
        (typeof this.config.obtenirJeton !== "function" && !this.config.jeton)) {
      throw new Error(MESSAGES_ERREUR.configurationManquante);
    }
    const pageSecurisee =
      typeof window !== "undefined" &&
      (window.isSecureContext || estAdresseLocale(window.location.href));
    if (!pageSecurisee || (!this.config.urlServeur.startsWith("https://") &&
        !estAdresseLocale(this.config.urlServeur))) {
      throw new Error(MESSAGES_ERREUR.httpsRequis);
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia ||
        typeof MediaRecorder === "undefined") {
      throw new Error(MESSAGES_ERREUR.navigateurNonCompatible);
    }
    // Consentement avant la première écoute, jamais d'écoute surprise.
    if (!this.consentementObtenu) {
      if (typeof this.config.demanderConsentement !== "function") {
        throw new Error(MESSAGES_ERREUR.consentementManquant);
      }
      const accepte = await this.config.demanderConsentement();
      if (!accepte) throw new Error(MESSAGES_ERREUR.consentementRefuse);
      this.consentementObtenu = true;
    }
  }

  async ouvrirMicro() {
    if (this.flux) return;
    await this.verifierAvantEcoute();
    try {
      this.flux = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (erreur) {
      const nom = erreur && erreur.name;
      if (nom === "NotAllowedError" || nom === "SecurityError") {
        throw new Error(MESSAGES_ERREUR.microRefuse);
      }
      if (nom === "NotFoundError" || nom === "OverconstrainedError") {
        throw new Error(MESSAGES_ERREUR.microIntrouvable);
      }
      if (nom === "NotReadableError" || nom === "AbortError") {
        throw new Error(MESSAGES_ERREUR.microOccupe);
      }
      throw new Error(MESSAGES_ERREUR.microRefuse);
    }
    // Analyse du niveau sonore pour détecter la parole et les silences.
    const Contexte = window.AudioContext || window.webkitAudioContext;
    if (Contexte) {
      this.contexteAudio = new Contexte();
      const source = this.contexteAudio.createMediaStreamSource(this.flux);
      this.analyseur = this.contexteAudio.createAnalyser();
      this.analyseur.fftSize = 2048;
      source.connect(this.analyseur);
    }
    this.afficherIndicateur();
    this.signalerEtat("ecoute");
  }

  niveauSonore() {
    if (!this.analyseur) return 0;
    const donnees = new Float32Array(this.analyseur.fftSize);
    this.analyseur.getFloatTimeDomainData(donnees);
    let somme = 0;
    for (let i = 0; i < donnees.length; i++) somme += donnees[i] * donnees[i];
    return Math.sqrt(somme / donnees.length); // niveau RMS, entre 0 et 1
  }

  // ---------- Enregistrement d'un segment de parole ----------

  demarrerSegment() {
    if (!this.flux || (this.enregistreur &&
        this.enregistreur.state === "recording")) return;
    this.morceaux = [];
    const format = choisirFormatAudio();
    this.enregistreur = new MediaRecorder(
      this.flux, format ? { mimeType: format } : undefined);
    this.enregistreur.ondataavailable = (evenement) => {
      if (evenement.data && evenement.data.size > 0) {
        this.morceaux.push(evenement.data);
      }
    };
    this.enregistreur.onstop = () => this.segmentTermine();
    this.enregistreur.start(250);
    this.paroleEnCours = true;
    this.debutParole = Date.now();
    this.dernierSonFort = Date.now();
    this.signalerEtat("parole");
    clearTimeout(this.minuteurMax);
    this.minuteurMax = setTimeout(
      () => this.arreterSegment(), this.config.dureeMaxMs);
  }

  arreterSegment() {
    clearTimeout(this.minuteurMax);
    if (this.enregistreur && this.enregistreur.state === "recording") {
      this.enregistreur.stop(); // déclenche segmentTermine()
    }
    this.paroleEnCours = false;
  }

  async segmentTermine() {
    const format = (this.enregistreur && this.enregistreur.mimeType) ||
      "audio/webm";
    const blob = new Blob(this.morceaux, { type: format });
    this.morceaux = [];
    if (blob.size === 0) return;
    try {
      const reponse = await this.envoyerAudio(blob, format);
      this.traiterReponse(reponse);
    } catch (erreur) {
      this.signalerErreur(erreur.message || MESSAGES_ERREUR.serveurErreur);
    }
    if (this.ecouteActive) this.signalerEtat("ecoute");
  }

  // ---------- Envoi au serveur vocal ----------

  async jetonClient() {
    if (typeof this.config.obtenirJeton === "function") {
      return await this.config.obtenirJeton();
    }
    return this.config.jeton; // fourni par l'application, jamais en dur ici
  }

  async envoyerAuServeur(corps) {
    const jeton = await this.jetonClient();
    if (!jeton) throw new Error(MESSAGES_ERREUR.jetonRefuse);
    const controleur = new AbortController();
    const minuteur = setTimeout(
      () => controleur.abort(), this.config.delaiServeurMs);
    this.signalerEtat("envoi");
    let reponseHttp;
    try {
      reponseHttp = await fetch(
        this.config.urlServeur.replace(/\/$/, "") + this.route,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Voix-Jeton": jeton,
            ...(this.config.identifiantClient
              ? { "X-Ollobu-Client": this.config.identifiantClient }
              : {}),
          },
          body: JSON.stringify(corps),
          signal: controleur.signal,
        });
    } catch (erreur) {
      if (erreur && erreur.name === "AbortError") {
        throw new Error(MESSAGES_ERREUR.delaiDepasse);
      }
      throw new Error(MESSAGES_ERREUR.serveurInjoignable);
    } finally {
      clearTimeout(minuteur);
    }
    if (reponseHttp.status === 401 || reponseHttp.status === 403) {
      throw new Error(MESSAGES_ERREUR.jetonRefuse);
    }
    if (!reponseHttp.ok) throw new Error(MESSAGES_ERREUR.serveurErreur);
    return reponseHttp.json().catch(() => ({}));
  }

  async envoyerAudio(blob, format) {
    const audioBase64 = await blobVersBase64(blob);
    return this.envoyerAuServeur({
      audio_base64: audioBase64,
      format_audio: format,
      langue: this.config.langue,
      texte: "",
    });
  }

  // Si l'application a déjà une transcription (autre moteur, clavier…),
  // elle peut l'envoyer directement sur la même route.
  async envoyerTexte(texte, route) {
    if (route) this.route = route;
    const reponse = await this.envoyerAuServeur({
      texte: String(texte || ""),
      langue: this.config.langue,
    });
    this.traiterReponse(reponse);
    return reponse;
  }

  // ---------- Réponse : texte affiché et lecture à voix haute ----------

  traiterReponse(reponse) {
    if (!reponse || typeof reponse !== "object") return;
    if (this.route === "/dictee") {
      const texte = reponse.texte || reponse.note || "";
      if (typeof this.config.surTexte === "function") {
        this.config.surTexte(texte, reponse);
      }
      return;
    }
    if (typeof this.config.surReponse === "function") {
      this.config.surReponse(reponse);
    }
    if (this.config.lireReponses) this.lireReponse(reponse);
  }

  lireReponse(reponse) {
    this.interrompreLecture();
    // 1) Audio fourni par le serveur, si présent.
    const sourceAudio = reponse.audio_url ||
      (reponse.audio_base64
        ? "data:" + (reponse.format_audio || "audio/mpeg") +
          ";base64," + reponse.audio_base64
        : null);
    if (sourceAudio) {
      this.audioEnLecture = new Audio(sourceAudio);
      this.lectureEnCours = true;
      this.signalerEtat("lecture");
      this.audioEnLecture.onended = () => {
        this.lectureEnCours = false;
        if (this.ecouteActive) this.signalerEtat("ecoute");
      };
      this.audioEnLecture.play().catch(() => {
        this.lectureEnCours = false;
      });
      return;
    }
    // 2) Sinon, voix du navigateur, phrase par phrase si le serveur
    //    a découpé sa réponse (phrases_a_dire), sinon le texte entier.
    const phrases = Array.isArray(reponse.phrases_a_dire) &&
      reponse.phrases_a_dire.length
      ? reponse.phrases_a_dire
      : [reponse.reponse || reponse.texte || ""].filter(Boolean);
    if (!phrases.length || typeof speechSynthesis === "undefined") return;
    this.lectureEnCours = true;
    this.signalerEtat("lecture");
    phrases.forEach((phrase, index) => {
      const enonce = new SpeechSynthesisUtterance(String(phrase));
      enonce.lang = this.config.langue;
      if (index === phrases.length - 1) {
        enonce.onend = () => {
          this.lectureEnCours = false;
          if (this.ecouteActive) this.signalerEtat("ecoute");
        };
      }
      speechSynthesis.speak(enonce);
    });
  }

  interrompreLecture() {
    if (this.audioEnLecture) {
      this.audioEnLecture.pause();
      this.audioEnLecture = null;
    }
    if (typeof speechSynthesis !== "undefined") speechSynthesis.cancel();
    if (this.lectureEnCours) {
      this.lectureEnCours = false;
      if (typeof this.config.surInterruption === "function") {
        this.config.surInterruption();
      }
    }
  }

  // ---------- Surveillance du niveau : parole, silence, interruption ----------

  surveillerNiveau() {
    clearInterval(this.boucleNiveau);
    this.boucleNiveau = setInterval(() => {
      if (!this.ecouteActive) return;
      const niveau = this.niveauSonore();
      const maintenant = Date.now();

      // L'utilisateur reparle pendant la lecture : on coupe la voix.
      if (this.lectureEnCours) {
        const seuil = this.config.seuilParole *
          this.config.facteurSeuilInterruption;
        if (niveau > seuil) this.interrompreLecture();
        return; // ne pas enregistrer la voix du haut-parleur
      }

      if (this.mode !== "mains-libres") return;
      if (niveau > this.config.seuilParole) {
        this.dernierSonFort = maintenant;
        if (!this.paroleEnCours) this.demarrerSegment();
      } else if (this.paroleEnCours &&
          maintenant - this.dernierSonFort >= this.config.silenceFinMs) {
        // Silence assez long : fin de phrase, on envoie le segment.
        // En mains-libres, l'écoute continue pour la phrase suivante.
        this.arreterSegment();
      }
    }, 50);
  }

  // ---------- Modes d'écoute ----------

  // Push-to-talk : on appuie, on parle, on relâche, ça part.
  async demarrerPushToTalk(route = "/appel") {
    try {
      this.route = route;
      this.mode = "push-to-talk";
      this.interrompreLecture();
      await this.ouvrirMicro();
      this.ecouteActive = true;
      this.surveillerNiveau();
      this.demarrerSegment();
    } catch (erreur) {
      this.signalerErreur(erreur.message);
      this.arreterTout();
      throw erreur;
    }
  }

  arreterPushToTalk() {
    this.arreterSegment(); // envoie ce qui vient d'être dit
    this.ecouteActive = false;
    clearInterval(this.boucleNiveau);
    this.fermerMicro();
  }

  // Branche un bouton en push-to-talk (souris et tactile).
  brancherBouton(element, route = "/appel") {
    if (!element) return;
    element.addEventListener("pointerdown", (evenement) => {
      evenement.preventDefault();
      this.demarrerPushToTalk(route).catch(() => {});
    });
    const relacher = () => {
      if (this.mode === "push-to-talk" && this.ecouteActive) {
        this.arreterPushToTalk();
      }
    };
    element.addEventListener("pointerup", relacher);
    element.addEventListener("pointerleave", relacher);
    element.addEventListener("pointercancel", relacher);
  }

  // Mains-libres : écoute continue, chaque phrase part après le silence.
  async demarrerMainsLibres(route = "/appel") {
    try {
      this.route = route;
      this.mode = "mains-libres";
      await this.ouvrirMicro();
      this.ecouteActive = true;
      this.surveillerNiveau();
    } catch (erreur) {
      this.signalerErreur(erreur.message);
      this.arreterTout();
      throw erreur;
    }
  }

  arreterMainsLibres() {
    this.ecouteActive = false;
    clearInterval(this.boucleNiveau);
    if (this.paroleEnCours) this.arreterSegment();
    this.fermerMicro();
  }

  fermerMicro() {
    if (this.flux) {
      this.flux.getTracks().forEach((piste) => piste.stop());
      this.flux = null;
    }
    if (this.contexteAudio) {
      this.contexteAudio.close().catch(() => {});
      this.contexteAudio = null;
      this.analyseur = null;
    }
    this.masquerIndicateur();
  }

  // Arrêt complet : micro coupé, lecture coupée, indicateur masqué.
  arreterTout() {
    this.ecouteActive = false;
    clearInterval(this.boucleNiveau);
    clearTimeout(this.minuteurMax);
    if (this.enregistreur && this.enregistreur.state === "recording") {
      this.enregistreur.onstop = null; // ne rien envoyer après un arrêt net
      this.enregistreur.stop();
    }
    this.paroleEnCours = false;
    this.interrompreLecture();
    this.fermerMicro();
    this.mode = null;
    this.signalerEtat("arrete");
  }
}

function creerClientMicro(configuration) {
  return new ClientMicroOllobu(configuration);
}

// Usage balise script : window.OllobuMicro.creerClientMicro(...)
if (typeof window !== "undefined") {
  window.OllobuMicro = { creerClientMicro, ClientMicroOllobu, MESSAGES_ERREUR };
}

export { creerClientMicro, ClientMicroOllobu, MESSAGES_ERREUR };
export default creerClientMicro;
