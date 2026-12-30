import { cuesFor, shapeAt, phonesFor } from './companion.mjs';
export { companionOutput } from './companion.mjs';

const settings = o => Object.fromEntries(['lang','voice','speed','style','profile']
  .filter(k => o[k] !== undefined).map(k => [k, o[k]]));
const fault = (code, message) => Object.assign(new Error(message), { code });
const cancelled = () => fault('cancelled', 'Session annulée.');
const network = () => fault('network', 'Connexion au moteur vocal interrompue.');
const stop = stream => stream?.getTracks().forEach(track => track.stop());
const retryDelays = [500, 1000, 2000, 4000, 8000];
const pauseWindow = 30000;
const mobileScreen = () => /iPhone|iPad|iPod|Android/i.test(globalThis.navigator?.userAgent || '') ||
  (/Macintosh/i.test(globalThis.navigator?.userAgent || '') && navigator.maxTouchPoints > 1);
const unavailable = () => fault('suspended', 'Audio suspendu par le système. Touchez Démarrer pour reprendre.');
// Only the local graph and transport may emit SDK lifecycle or rendering evidence.
const serviceEvents = new Set(['control','error','notice','partial','final','draft','reply','vad',
  'audio','barge_in','capture_ready','listening','metrics','latency','configured','drained']);
const audioError = e => ({
  NotAllowedError: fault('permission', 'Accès au microphone refusé. Autorisez-le dans les réglages du site.'),
  NotFoundError: fault('device', 'Aucun microphone disponible.'),
  OverconstrainedError: fault('device', 'Le microphone sélectionné est introuvable.'),
  NotReadableError: fault('device', 'Ce microphone est occupé ou inaccessible.')
})[e?.name] ?? fault('microphone', 'Impossible d’ouvrir le microphone.');

/**
 * Web Audio endpoint for either the Ollobu cookie-authenticated call or the v1 bench.
 * Exactly one socket and one AudioContext per live client. The host owns the transcript.
 */
export class VoiceClient {
  #key;
  #getTicket;
  #pcId;
  #pcAudio;
  constructor({ botId, key, getTicket, consent, mode = 'call', inputId = '', outputId = '',
                native = false, autoReconnect = mode !== 'preview', echoGuard = true, localBargeIn = true,
                pauseWhenHidden = mobileScreen(), onEvent = () => {}, ...params }) {
    if (typeof botId !== 'string' || !/^[\w-]{1,80}$/.test(botId) || !['call','dictation','preview'].includes(mode)) {
      throw fault('config', 'Compagnon ou mode invalide.');
    }
    if (native && mode !== 'call') throw fault('mode', 'Ollobu réserve ce WebSocket aux appels.');
    this.botId = botId;
    if (getTicket != null && typeof getTicket !== 'function')
      throw fault('config', 'Fournisseur de ticket invalide.');
    this.#key = native || getTicket ? undefined : key;
    this.#getTicket = native ? undefined : getTicket;
    if (params.pcId !== undefined && (native || mode !== 'call' || params.direct ||
        typeof params.pcId!=='string' || !/^[a-f0-9]{32}$/.test(params.pcId)))
      throw fault('config', 'Association au PC invalide pour cette session.');
    if (params.pcAudio !== undefined && (typeof params.pcAudio !== 'boolean' || !params.pcId))
      throw fault('config', 'Le transfert audio exige un PC associé et une autorisation explicite.');
    this.#pcId = params.pcId;
    this.#pcAudio = params.pcAudio === true;
    this.consent = consent;
    this.mode = mode;
    this.direct = params.direct === true;
    if (this.direct && (mode !== 'call' || native || params.lang !== 'en'))
      throw fault('config', 'Le modèle audio direct exige un appel local en anglais.');
    this.inputId = inputId;
    this.outputId = outputId;
    this.native = native;
    this.echoGuard = echoGuard === true && !native && mode === 'call';
    this.localBargeIn = localBargeIn === true && !native && mode === 'call';
    this.autoReconnect = autoReconnect;
    this.pauseWhenHidden = pauseWhenHidden === true;
    this.blockers = new Set();
    this.onEvent = onEvent;
    this.options = settings(params);
    this.phase = 'idle';
    this.pending = new Map();
    this.acks = new Set();
    this.frames = this.playback = this.capture = this.attempts = this.nextAck = this.deviceRequest = 0;
    this.decoding = Promise.resolve();
    this.controller = new AbortController();
  }

  _event(e) {
    // A view which unmounts or throws must not hold an open capture device.
    try { this.onEvent({ ...e, ...(Number.isFinite(e.atMs) ? {serverAtMs:e.atMs} : {}),
      atMs: performance.now() }); }
    catch (error) {
      this.onEvent = () => {};
      this.close();
      globalThis.reportError?.(error);
    }
  }
  _status(state, reason) {
    this.phase = state;
    this._event({ type:'status', state, ...(reason ? {reason} : {}) });
  }
  _check() { if (this.phase === 'closed') throw cancelled(); }
  _assertReady() {
    if (this.phase !== 'ready' || this.ws?.readyState !== 1) throw fault('offline', 'Session non connectée.');
  }
  _fail(e) {
    if (this.phase === 'closed') return;
    this._event({type:'error', code:e.code, message:e.message});
    this.close();
  }
  async start() {
    if (this.phase !== 'idle') throw fault('active', 'Créez une nouvelle session.');
    this._status('connecting');
    try {
      this._check();
      if (this.consent !== true) throw fault('consent', 'Autorisation explicite requise.');
      if (!this.native && !this.#getTicket && (typeof this.#key !== 'string' || !this.#key.trim()))
        throw fault('auth', 'Accès vocal non configuré.');
      if (!globalThis.isSecureContext || !globalThis.AudioContext || !globalThis.AudioWorkletNode) {
        throw fault('unsupported', 'AudioWorklet nécessite un navigateur compatible sur HTTPS ou localhost.');
      }
      const ctx = this.ctx = new AudioContext({ latencyHint: 'interactive' });
      this._watchDevices();
      await this._resume();
      if (this.outputId) await this.setOutput(this.outputId);
      this._check();
      await ctx.audioWorklet.addModule(new URL('./audio-worklet.mjs', import.meta.url));
      this._check();
      const node = this.node = new AudioWorkletNode(ctx, 'ollobu-duplex', {
        channelCount: 1, channelCountMode: 'explicit', numberOfInputs: 1,
        numberOfOutputs: 1, outputChannelCount: [1]
      });
      node.port.onmessage = ({ data }) => this._worklet(data);
      node.onprocessorerror = () => this._fail(fault('audio', 'Traitement audio interrompu.'));
      node.connect(ctx.destination);
      if (this.mode !== 'preview') await this.setInput(this.inputId);
      this._check();
      if (ctx.state !== 'running') await this._resume();
      this._check();
      ctx.onstatechange = () => {
        if (this.phase === 'closed') return;
        if (ctx.state === 'closed') return this._fail(unavailable());
        this._block('context', ctx.state !== 'running');
        if (ctx.state === 'suspended') this._tryResume();
      };
      ctx.onstatechange();
      this._check();
      const ready = await this._connect();
      this._check();
      return ready;
    } catch (e) {
      const error = this.phase === 'closed' ? cancelled() :
        (typeof e?.code === 'string' ? e : fault('audio', 'Impossible de démarrer le moteur audio.'));
      this._fail(error);
      throw error;
    }
  }

  async _resume() {
    let timer;
    try {
      await Promise.race([this.ctx.resume(), new Promise((_, reject) => {
        timer = setTimeout(() => reject(fault('gesture', 'Touchez Démarrer pour activer le son.')), 4000);
      })]);
      this._check();
    } finally { clearTimeout(timer); }
  }
  _watchDevices() {
    const options = {signal:this.controller.signal};
    globalThis.addEventListener?.('pagehide', () => this.close(), options);
    globalThis.addEventListener?.('offline', () => this._block('network', true), options);
    globalThis.addEventListener?.('online', () => this._block('network', false), options);
    if (this.pauseWhenHidden && globalThis.document) {
      const visibility = () => {
        const hidden = document.visibilityState === 'hidden';
        this._block('background', hidden);
        if (!hidden && this.phase !== 'closed') {
          this._tryResume();
          this._verifyRoute();
        }
      };
      document.addEventListener('visibilitychange', visibility, options);
      if (document.visibilityState === 'hidden') throw unavailable();
    }
    navigator.mediaDevices?.addEventListener?.('devicechange', () => {
      this._route('devices');
      this._verifyRoute();
    }, options);
    this.ctx.addEventListener?.('sinkchange', () => {
      this._route('sink');
      if (this.outputId && !this.switchingOutput && this.ctx.sinkId !== this.outputId)
        this._fail(fault('output', 'Sortie audio déconnectée. Vérifiez le casque avant de reprendre.'));
    }, options);
  }
  _route(source) {
    if (this.phase === 'closed') return;
    this.node?.port.postMessage({op:'route'});
    this._event({type:'route',source});
  }
  async _verifyRoute() {
    const {inputId, outputId, stream} = this;
    if ((!inputId && !outputId) || !navigator.mediaDevices?.enumerateDevices ||
        globalThis.document?.visibilityState === 'hidden') return;
    const request = this.routeRequest = {};
    let devices;
    try { devices = await navigator.mediaDevices.enumerateDevices(); }
    catch { return; } // Enumeration can be unavailable with restrictive site permissions.
    if (this.phase === 'closed' || this.routeRequest !== request ||
        globalThis.document?.visibilityState === 'hidden') return;
    const missing = (kind,id) => id && !devices.some(d => d.kind === kind && d.deviceId === id);
    if (stream && this.stream === stream && missing('audioinput',inputId))
      this._fail(fault('device', 'Microphone sélectionné déconnecté.'));
    else if (!this.switchingOutput && outputId === this.outputId && missing('audiooutput',outputId))
      this._fail(fault('output', 'Sortie audio déconnectée. Vérifiez le casque avant de reprendre.'));
  }
  _tryResume() {
    if (this.phase === 'closed' || this.resuming || this.ctx.state !== 'suspended' ||
        this.blockers.has('background')) return;
    this.resuming = true;
    this._resume().then(() => {
      if (this.ctx.state === 'running') this._block('context', false);
    }).catch(e => {
      if (!this.blockers.has('background')) this._fail(e);
    }).finally(() => { this.resuming = false; });
  }
  // A phone call, an unavailable microphone and a hidden tab can overlap.
  // Drop the transport once, then require *all* sources to recover. Never
  // resume buffered audio or interpret a track's unmute as server evidence.
  _block(source, on) {
    if (this.phase === 'closed' || this.blockers.has(source) === on) return;
    if (on) {
      this.listening = false;
      this.blockers.add(source);
    }
    else this.blockers.delete(source);
    if (source !== 'network') this._event({type:on ? 'suspended' : 'restored',source});
    if (this.phase === 'closed') return;
    if (this.phase === 'connecting' || !this.autoReconnect)
      return this._fail(source === 'network' ? network() : unavailable());
    if (on) {
      if (!this.pauseTimer) {
        this.deadline = Date.now() + pauseWindow;
        this.pauseTimer = setTimeout(() => this._fail(this.blockers.has('network') ? network() : unavailable()),pauseWindow);
      }
      if (this.phase === 'ready') {
        const old = this.ws;
        this.ws = null;
        old?.close(1000, 'paused');
        this._retry(network());
      }
      return;
    }
    if (this.blockers.size) return;
    clearTimeout(this.pauseTimer);
    this.pauseTimer = null;
    if (Date.now() >= this.deadline) return this._fail(source === 'network' ? network() : unavailable());
    if (this.retryWaiting) this._scheduleRetry(0);
  }
  async setOutput(id) {
    this._check();
    if (!this.ctx?.setSinkId) throw fault('output', 'Sélectionnez la sortie audio dans les réglages du système.');
    if (this.switchingOutput) throw fault('output', 'Changement de sortie en cours.');
    this.switchingOutput = true;
    try { await this.ctx.setSinkId(id); }
    catch { throw fault('output', 'La sortie demandée est indisponible ou non autorisée.'); }
    finally { this.switchingOutput = false; }
    this._check();
    this.outputId = id;
    this._route('output');
  }
  async setInput(id) {
    this._check();
    if (!this.node || this.mode === 'preview') throw fault('mode', 'Aucun microphone pour cette session.');
    const request = ++this.deviceRequest;
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: {
        channelCount: 1, echoCancellation: true, noiseSuppression: true,
        autoGainControl: true, ...(id ? {deviceId: {exact:id}} : {})
      }, video: false });
    } catch (e) {
      // Some platforms surface a generic capture failure even when the browser
      // already reports that the origin cannot use its microphone.
      if (e?.name !== 'NotAllowedError' && navigator.permissions?.query) {
        let permission;
        try { permission = await navigator.permissions.query({name:'microphone'}); }
        catch { /* Older WebKit does not accept microphone permissions queries. */ }
        if (permission?.state === 'denied') throw audioError({name:'NotAllowedError'});
      }
      throw audioError(e);
    }
    if (this.phase === 'closed' || this.deviceRequest !== request) { stop(stream); throw cancelled(); }
    const track = stream.getAudioTracks()[0];
    if (!track || track.readyState !== 'live') { stop(stream); throw audioError(); }
    track.onended = () => {
      if (this.stream === stream) this._fail(fault('device', 'Microphone déconnecté.'));
    };
    const changed = () => {
      if (this.stream === stream) this._block('track', track.muted === true && !this.muted);
    };
    track.onmute = track.onunmute = changed;
    track.enabled = !this.muted && this.phase !== 'reconnecting';
    let source;
    try { source = this.ctx.createMediaStreamSource(stream); source.connect(this.node); }
    catch { stop(stream); throw audioError(); }
    const switching = !!this.source && this.phase === 'ready' && !this.muted;
    const previous = this.stream;
    this.source?.disconnect();
    this.source = source;
    this.stream = stream;
    stop(previous);
    this.inputId = id;
    if (previous) this._route('input');
    changed();
    this._check();
    // Re-arm the server receipt and discard input queued by the previous source.
    if (switching && this.phase === 'ready') { this.mute(true); this.mute(false); }
    else this._capture();
  }

  async _ticket() {
    this._check();
    if (this.native) return {};
    if (this.consent !== true) throw fault('consent', 'Autorisation explicite requise.');
    const body = {botId:this.botId, consent:true, mode:this.mode, ...(this.direct ? {direct:true} : {})};
    if(this.#pcId) body.pcId=this.#pcId;
    if(this.#pcAudio) body.pcAudio=true;
    const abort = new AbortController();
    const relay = () => abort.abort();
    this.controller.signal.addEventListener('abort', relay, {once:true});
    const timeout = setTimeout(relay, 8000);
    // A provider can ignore AbortSignal or settle late. Neither case may
    // hold the microphone open forever or start a transport after close().
    let expire;
    const deadline = new Promise((_,reject) => {
      expire = () => reject(network());
      abort.signal.addEventListener('abort', expire, {once:true});
    });
    try {
      const result = await Promise.race([this.#exchange(body, abort.signal), deadline]);
      if (abort.signal.aborted) throw network();
      if (typeof result.ticket !== 'string' || !result.ticket.trim() || result.ticket.length > 512)
        throw fault('auth', 'Ticket de session manquant.');
      return result;
    } catch (e) {
      this._check();
      // Messages returned by an application or a gateway may contain secrets.
      if (e?.code === 'quota' || e?.status === 429)
        throw fault('quota', 'Quota vocal atteint. Réessayez plus tard.');
      if (e?.code === 'auth' || [401,403].includes(e?.status))
        throw fault('auth', 'Accès refusé. Vérifiez la session et le compagnon.');
      throw network();
    } finally {
      clearTimeout(timeout);
      abort.signal.removeEventListener('abort', expire);
      this.controller.signal.removeEventListener('abort', relay);
    }
  }
  async #exchange(body, signal) {
    if (this.#getTicket) return {ticket:await this.#getTicket(body, signal)};
    const response = await fetch('/v1/tickets', {
      method:'POST', credentials:'omit', cache:'no-store', redirect:'error', signal,
      headers: {'Content-Type':'application/json', Authorization:'Bearer ' + this.#key},
      body: JSON.stringify(body)
    });
    if (response.status === 429) throw fault('quota', 'Quota vocal atteint.');
    if (response.status >= 500) throw network();
    if (!response.ok) throw fault('auth', 'Accès refusé.');
    const {ticket, account} = await response.json();
    return {ticket, account:typeof account==='string' && account ? account : undefined};
  }
  async _connect() {
    const {ticket, account} = await this._ticket();
    this._check();
    if (this.blockers.size) throw network();
    const url = new URL((this.native ? '/api' : '/v1') + '/voice/' + this.botId, location.origin);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = this.ws = new WebSocket(url);
    ws.binaryType = 'arraybuffer';
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        if (this.ws === ws) { this.ws = null; ws.close(); reject(network()); }
      }, 10000);
      this.rejectConnect = err => { clearTimeout(timer); reject(err); };
      ws.onopen = () => {
        if (this.ws !== ws) return;
        const params = this.native ? {lang:this.options.lang} : { ...this.options, mode:this.mode, ticket, ...(this.direct ? {direct:true} : {}) };
        this._send({type:'hello',sampleRate:16000,...params});
      };
      ws.onmessage = ({data}) => {
        if (this.ws !== ws) return;
        try {
          if (data instanceof ArrayBuffer) return this._binary(data);
          const m = JSON.parse(data);
          if (!m || typeof m.type !== 'string') throw Error();
          if (m.type === 'ready' && this.phase !== 'ready') {
            if (this.blockers.size) {
              this.ws = null;
              ws.close(1000, 'paused');
              return this.rejectConnect(network());
            }
            if (m.mode !== undefined && m.mode !== this.mode) throw Error();
            clearTimeout(timer);
            this.phase = 'ready';
            this.manualAck = m.manualAck === true;
            this.attempts = 0;
            // The Ollobu patch advertises captureAck. Older v1 also used this
            // flag for untagged receipts, so v1 explicitly advertises epoch 0.
            this.epochAck = this.native ? m.captureAck === true : m.captureEpoch === 0;
            this.captureEpoch = 0;
            for (const track of this.stream?.getAudioTracks() || []) track.enabled = !this.muted;
            if (this.muted) this._sendCapture({type:'mute',on:true});
            this._capture();
            // Bind the account to the authenticated ticket, never to a message on the socket.
            // Legacy Ollobu only supports calls and omits mode. Keep the SDK's
            // transport, bot and mode authoritative for local event consumers.
            const ready = {...m,account,botId:this.botId,mode:this.mode,native:this.native};
            // Keep close() able to reject the handshake while the host
            // handles ready. A view can unmount or throw synchronously.
            this._event(ready);
            this.rejectConnect = null;
            if (this.phase !== 'closed') resolve(ready);
          } else if (this.phase === 'ready') this._message(m);
          else if (m.type === 'error') this._fail(fault(m.code || 'auth', m.message || 'Accès refusé.'));
        } catch { this._fail(fault('protocol', 'Flux vocal invalide.')); }
      };
      ws.onclose = ({ code }) => {
        if (this.ws !== ws) return;
        this.ws = null;
        const temporary = [1001,1005,1006,1011,1012,1013].includes(code);
        const err = temporary ? network() : fault(String(code), ({
          4401:'Session expirée.',4403:'Accès révoqué.',4409:'Moteur vocal indisponible.',
          4429:'Quota vocal atteint.'
        })[code] || 'Session fermée par le serveur.');
        if (this.phase !== 'ready') return this.rejectConnect(err);
        if (code === 1000) return this.close();
        this._retry(err);
      };
    });
  }
  _retry(e) {
    if (this.phase === 'closed') return;
    if (!this.autoReconnect || e.code !== 'network' || this.attempts >= retryDelays.length) {
      return this._fail(e);
    }
    this.listening = false;
    this._status('reconnecting', this.blockers.values().next().value || 'network');
    if (this.phase === 'closed') return;
    for (const track of this.stream?.getAudioTracks() || []) track.enabled = false;
    this._flush();
    this._capture();
    this.acks.clear();
    clearTimeout(this.ackTimer);
    this.lastTurn = this.cancelledThrough = undefined;
    this.signalOrigin = this.origin = null;
    this._scheduleRetry(this.blockers.size ? 0 : retryDelays[this.attempts]);
  }
  _scheduleRetry(delay) {
    if (this.phase !== 'reconnecting') return;
    this.retryWaiting = !!this.blockers.size;
    if (this.retryWaiting) return;
    this.retry = setTimeout(() => {
      if (this.phase !== 'reconnecting') return;
      if (this.blockers.size) { this.retryWaiting = true; return; }
      this.attempts++;
      this._connect().catch(err => this._retry(err));
    }, delay);
  }
  _send(m) {
    if (this.ws?.readyState === 1) this.ws.send(JSON.stringify(m));
  }
  _sendCapture(m) {
    // Wire epochs are per socket. The worklet generation also advances locally
    // while capture is disabled, so it cannot serve as a wire sequence number.
    if (this.epochAck && (!this.native || m.type === 'mute'))
      m = {...m, captureEpoch:++this.captureEpoch};
    this._send(m);
  }
  _capture() {
    this.frames = 0;
    this.listening = false;
    this.capture++;
    const active = this.phase === 'ready' && !this.blockers.size && !this.muted && this.mode !== 'preview' && !this.acks.size;
    this.node?.port.postMessage({op:'record', capture:active ? this.capture : 0,
      echoGuard:this.echoGuard, localBargeIn:this.localBargeIn});
  }
  _flush() {
    // A v1 provider error may cancel the current epoch without incrementing
    // it. Remember the cancelled generation even after the queue is empty.
    if (!this.native && Number.isSafeInteger(this.lastTurn)) this.cancelledThrough = this.lastTurn;
    this.hold = null;
    this.header = null;
    this.signalOrigin = null;
    this.pending.clear();
    this.decoding = Promise.resolve();
    this.node?.port.postMessage({op:'flush', playback:++this.playback});
    this._event({type:'silence'});
  }
  _message(m) {
    if (!serviceEvents.has(m.type)) return;
    const receipt = m.type === 'listening' || m.type === 'capture_ready';
    if (receipt) {
      // Check stale receipts before allowing their turn number to affect playback.
      if (!this.frames || this.listening || this.muted || this.acks.size) return;
      if (this.native && !this.epochAck) return;
      if (this.epochAck && (m.type !== 'capture_ready' || m.captureEpoch !== this.captureEpoch)) return;
    }
    if (Number.isSafeInteger(m.turn)) {
      if (m.turn < this.lastTurn) return;
      if (m.turn <= this.cancelledThrough &&
          ['partial','final','draft','reply','audio','drained','metrics','latency'].includes(m.type)) return;
    }
    if (m.type === 'error') return this._event(m);
    if (m.type === 'barge_in') {
      if (this.acks.size) {
        const id = this.manualAck ? m.ack : this.acks.values().next().value;
        if (this.acks.delete(id) && !this.acks.size) {
          clearTimeout(this.ackTimer);
          // Ollobu re-arms capture on mute, not on interrupt itself.
          if (this.native && this.epochAck && !this.muted)
            this._sendCapture({type:'mute', on:false});
          this._capture();
        }
      }
      this._flush();
      if (Number.isSafeInteger(m.turn)) this.lastTurn = m.turn;
      this.origin = null;
      this._event(m);
      return;
    }
    if (this.acks.size || (this.muted && !(this.native && m.type === 'audio'))) return;
    if (Number.isSafeInteger(m.turn)) {
      if (!this.native && m.turn > this.lastTurn && m.type === 'vad' && m.speaking &&
          (this.pending.size || this.header)) this._flush();
      this.lastTurn = m.turn;
    }
    if (this.hold && m.turn === this.hold.turn &&
        ['partial','final','reply','drained'].includes(m.type)) {
      // Defer only text that could belong to an interrupted answer. The audio
      // protocol and microphone keep flowing while the local cursor is frozen.
      if (this.hold.deferred.length >= 24) throw Error();
      this.hold.deferred.push(m);
      return;
    }
    if (m.type === 'audio') {
      if (this.mode === 'dictation' || this.header || !Number.isSafeInteger(m.id) || m.mime !== 'audio/wav') throw Error();
      this.header = m;
      // Revoke local idle evidence before the binary arrives or decoding starts.
      if (this.native) this._event({type:'outputPending', id:m.id});
      return;
    }
    if (receipt) {
      this.listening = true;
      this._event({ ...m, type:'listening' });
      return;
    }
    // Older Ollobu releases lack capture_ready. A VAD start after transmitted
    // frames is the first positive evidence that their server received input.
    if (this.native && !this.epochAck && m.type === 'vad' && m.speaking === true && !this.listening && this.frames) {
      this.listening = true;
      this._event({type:'listening', evidence:'vad'});
    }
    if (this.mode === 'dictation' && ['final','reply'].includes(m.type)) return;
    if (m.type === 'vad') this.signalOrigin = this.origin = m.speaking ? null : performance.now();
    this._event(m);
  }
  _binary(data) {
    const h = this.header;
    this.header = null;
    if (!h || this.acks.size) return;
    if (!data.byteLength || data.byteLength > 8 * 1024 * 1024 || this.pending.size >= 24 || this.pending.has(h.id)) throw Error();
    const playback = this.playback;
    this.pending.set(h.id, h);
    // Browser decoding can finish out of order. Preserve stream order and invalidate
    // pending promises synchronously on stop, reconnect or interruption.
    this.decoding = this.decoding.then(async () => {
      if (playback !== this.playback) return;
      const decoded = await this.ctx.decodeAudioData(data);
      if (playback !== this.playback) return;
      if (!decoded.length || decoded.duration > 180 || decoded.numberOfChannels !== 1) throw Error();
      h.cues = cuesFor(h.visemes, decoded.duration * 1000);
      h.phones = phonesFor(h.phonemes, decoded.duration * 1000);
      h.phoneIndex = 0;
      const samples = decoded.getChannelData(0).slice();
      this.node.port.postMessage({op:'queue', id:h.id, samples, playback}, [samples.buffer]);
    }).catch(() => {
      if (playback === this.playback) this._fail(fault('decode', 'Décodage de la voix impossible.'));
    });
  }
  _worklet(m) {
    if (this.phase !== 'ready' || this.ws?.readyState !== 1) return;
    if (m.type === 'pcm') {
      if (m.capture !== this.capture || this.muted || this.acks.size || this.mode === 'preview') return;
      if (this.ws.bufferedAmount > 32000) {
        // Never replay a second of stale speech after a broken uplink.
        const old = this.ws;
        this.ws = null;
        old.close(4008, 'slow uplink');
        return this._retry(network());
      }
      this.ws.send(m.pcm);
      this.frames++;
      this._event({type:'level', source:'input', level:m.level,
        echoDelayMs: this.echoGuard && Number.isFinite(m.echoDelayMs) ? m.echoDelayMs : null});
      return;
    }
    const h = this.pending.get(m.id);
    if (m.playback !== this.playback || !h) return;
    const ref = {id:m.id, turn:h.turn, contextTime:m.contextTime};
    if (m.type === 'hold' && this.localBargeIn && m.capture === this.capture) {
      if (m.paused === !!this.hold) return;
      const deferred = this.hold?.deferred;
      this.hold = m.paused ? {turn:h.turn, deferred:[]} : null;
      this._event({type:m.paused ? 'playbackPaused' : 'playbackResumed',
        ...ref, positionMs:m.positionMs, reason:'overlap'});
      for (const msg of deferred || []) {
        if (m.playback !== this.playback) break;
        this._message(msg);
      }
      return;
    }
    if (m.type !== 'render' || this.hold) return;
    if (m.start) {
      const latencyMs = this.origin == null ? null : performance.now() - this.origin;
      this.origin = null;
      if (!this.native) this._send({type:'rendered',id:m.id});
      this._event({ type:'rendered', ...ref, latencyMs, text:h.text });
    }
    if (m.playback !== this.playback) return;
    if (Number.isSafeInteger(m.signalFrame) && this.signalOrigin != null) {
      const latencyMs = performance.now() - this.signalOrigin;
      this.signalOrigin = null;
      this._event({type:'signal', ...ref, latencyMs, contextTime:m.signalFrame / this.ctx.sampleRate});
      if (m.playback !== this.playback) return;
    }
    const endMs = m.positionMs + (m.endTime - m.contextTime) * 1000;
    while (h.phoneIndex < h.phones.length && h.phones[h.phoneIndex].startMs < endMs) {
      const {phoneme, startMs, predicted, endMs:stop} = h.phones[h.phoneIndex++];
      this._event({type:'phoneme', ...ref, phoneme, positionMs:startMs,
        ...(predicted ? {predicted:true, endMs:stop} : {}),
        contextTime:m.contextTime + (startMs - m.positionMs) / 1000});
      if (m.playback !== this.playback) return;
    }
    // Select a prediction only at a rendered sample. The worklet can pause and
    // resume in the middle of a phone, so elapsed wall time is unsuitable.
    const marker=h.phones[h.phoneIndex-1];
    const predicted=marker?.predicted && marker.startMs<endMs && marker.endMs>m.positionMs;
    this._event({type:'level', source:'output', ...ref, level:m.level,
      ...(predicted ? {predictedPhone:marker.phoneme} : {}),
      contextEndTime:m.endTime, positionMs:m.positionMs,
      renderAgeMs:Number.isFinite(this.ctx.currentTime) ? Math.max(0,(this.ctx.currentTime-m.endTime)*1000) : null,
      viseme:shapeAt(h.cues, m.positionMs)});
    if (m.end && m.playback === this.playback) {
      this.pending.delete(m.id);
      this._send({type:'played',id:m.id});
      const empty = !this.pending.size && !this.header;
      // A local queue can empty between clauses. Never fabricate a server
      // drained event or a claim that the assistant finished speaking.
      this._event({type:'played', ...ref, contextTime:m.endTime,
        ...(this.native ? {queueEmpty:empty && !this.muted && !this.acks.size} : {})});
      if (empty && m.playback === this.playback) this._event({type:'silence'});
    }
  }
  _cut(message) {
    const ack = ++this.nextAck;
    this.acks.add(ack);
    this.origin = null;
    this._flush();
    this._capture();
    this._sendCapture({...message, ...(this.manualAck ? {ack} : {})});
    clearTimeout(this.ackTimer);
    this.ackTimer = setTimeout(() => this._fail(fault('ack','Interruption non confirmée.')), 5000);
    this._event({type:'interrupted',reason:message.type,ack:this.manualAck ? ack : null});
  }
  interrupt() {
    if (this.phase === 'ready') this._cut({type:'interrupt'});
  }
  mute(on) {
    this._check();
    if (this.mode === 'preview' || this.muted === !!on) return;
    this.muted = !!on;
    for (const track of this.stream?.getAudioTracks() || []) {
      track.enabled = !on && this.phase !== 'reconnecting';
      this._block('track', track.muted === true && !on);
    }
    if (on && this.phase === 'ready' && !this.native) this._cut({type:'mute',on:true});
    else {
      if (this.phase === 'ready') this._sendCapture({type:'mute',on:!!on});
      this._capture();
    }
    this._event({type:'muted', on:!!on});
  }
  configure(options) {
    this._assertReady();
    if (this.direct) throw fault('mode', 'Voix directe fixe pendant cet appel.');
    if (this.native) throw fault('mode', 'Utilisez les réglages de voix Ollobu.');
    Object.assign(this.options, settings(options));
    this._send({type:'configure', ...this.options});
  }
  preview(text) {
    this._assertReady();
    if (this.mode !== 'preview') throw fault('mode', 'Préécoute réservée au mode dédié.');
    this.signalOrigin = this.origin = performance.now();
    this._send({type:'preview',text});
  }
  close() {
    if (this.phase === 'closed') return;
    this.phase = 'closed';
    this.#key = undefined;
    this.#getTicket = undefined;
    this.controller.abort();
    this.rejectConnect?.(cancelled());
    clearTimeout(this.retry);
    clearTimeout(this.pauseTimer);
    clearTimeout(this.ackTimer);
    this._send({type:'bye'});
    const ws = this.ws;
    this.ws = null;
    ws?.close(1000, 'bye');
    this._flush();
    this._capture();
    stop(this.stream);
    this.source?.disconnect();
    this.node?.disconnect();
    this.node?.port.close();
    if (this.ctx && this.ctx.state !== 'closed') void this.ctx.close().catch(() => {});
    this._status('closed');
  }
}
