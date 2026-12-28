// One realtime clock for capture and playback. No microphone signal reaches the output.
const OUT_HZ = 16000, TAPS = 64, PHASES = 64, BLOCK = 320;

// Fractional-delay low-pass filter, phase table computed once per AudioContext.
const kernels = Array.from({length: PHASES + 1}, (_, phase) => {
  const values = new Float32Array(TAPS);
  const cutoff = 2 * Math.min(7000 / sampleRate, .47);
  let norm = 0;
  for (let k = 0; k < TAPS; ++k) {
    const t = Math.PI * (k - (TAPS / 2 - 1) - phase / PHASES);
    const window = .5 - .5 * Math.cos(2 * Math.PI * k / (TAPS - 1));
    norm += (values[k] = window * (t === 0 ? cutoff : Math.sin(t * cutoff) / t));
  }
  return values.map(x => x / norm);
});

function resample(history, w, phase, x) {
  if (sampleRate === OUT_HZ) return x;
  const kernel = kernels[Math.round(phase * PHASES / OUT_HZ)];
  let value = 0;
  for (let k = 0; k < TAPS; ++k) value += history[(w - 1 - k) & (TAPS - 1)] * kernel[k];
  return value;
}

// Secondary local safeguard for a delayed, scaled copy of the rendered waveform.
// The browser's own acoustic echo cancellation remains enabled. No gating of
// microphone frames, no reference prediction from text or from unplayed WAVs.
const DELAY_MIN = 128, DELAY_MAX = 3520, MASK = 4095; // 8–220 ms at 16 kHz.
// RMS in signed PCM units. Slightly more conservative than the endpoint's
// 470 floor. An unconfirmed onset may pause playback but cannot cancel a turn.
const OVERLAP_FLOOR = 590, SHORT_HOLD = 4, LONG_HOLD = 24;
// Evaluate speech on the same quantized, DC-free PCM the endpoint receives.
// A biased microphone can have high RMS even in a quiet room.
function acLevel(pcm) {
  let sum = 0, power = 0;
  for (let i = 0; i < BLOCK; i++) {
    const x = pcm.getInt16(i * 2, true);
    sum += x;
    power += x * x;
  }
  return Math.sqrt(Math.max(0, power / BLOCK - (sum / BLOCK) ** 2));
}

const probes = new Int16Array([5, 23, 39, 67, 82, 105, 121, 142, 175, 193, 214, 232, 241, 268, 291, 313]);

class EchoReference {
  constructor() {
    this.ring = new Float32Array(MASK + 1);
    this.filter = new Float32Array(TAPS);
    this.mic = new Float32Array(BLOCK);
    this.clear();
  }
  clear(phase = 0, partial = 0) {
    this.ring.fill(0);
    this.filter.fill(0);
    this.mic.fill(0);
    this.phase = phase;
    this.w = this.written = this.lag = 0;
    this.blockStart = -partial;
    this.lastSignal = -Infinity;
    this.hadOutput = false;
  }
  remember(out, playing) {
    // Keep the near and far 16 kHz clocks aligned, including gaps in playout.
    // One extra render quantum drains the FIR when the playback queue empties.
    const active = playing || this.hadOutput;
    this.hadOutput = playing;
    for (let i = 0; i < out.length; i++) {
      if (active) {
        this.filter[this.w] = out[i];
        this.w = (this.w + 1) & (TAPS - 1);
      }
      this.phase += OUT_HZ;
      while (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        const x = active ? resample(this.filter, this.w, this.phase, out[i]) : 0;
        if (x > .003 || x < -.003) this.lastSignal = this.written;
        this.ring[this.written++ & MASK] = x;
      }
    }
  }
  candidate(start, lo, hi) {
    // Sparse search proposes a lag only. Acceptance always checks all 320 samples.
    const x = this.mic, ring = this.ring;
    let best = 0, lag = 0;
    for (let d = lo; d <= hi; d++) {
      let dot = 0, power = 0;
      const base = start - d;
      for (let j = 0; j < probes.length; j++) {
        const k = probes[j], y = ring[(base + k) & MASK];
        dot += x[k] * y;
        power += y * y;
      }
      if (power > .0001 && dot * dot > best * power) {
        best = dot * dot / power;
        lag = d;
      }
    }
    return lag;
  }
  reduce(pcm, energy) {
    const start = this.blockStart;
    this.blockStart += BLOCK;
    if (start < 0 || energy < BLOCK * .002 ** 2 || start - DELAY_MAX > this.lastSignal) return null;
    // The current quantum is not yet rendered. Never read beyond the last write.
    const lo = Math.max(DELAY_MIN, start + BLOCK - this.written);
    const hi = Math.min(DELAY_MAX, start + MASK + 1 - this.written);
    if (lo > hi) return null;
    if (this.lag >= lo && this.lag <= hi) {
      const result = this.subtract(pcm, energy, start, this.lag);
      if (result !== null) return result;
    }
    const lag = this.candidate(start, lo, hi);
    if (!lag || lag === this.lag) return null;
    return this.subtract(pcm, energy, start, lag);
  }
  subtract(pcm, energy, start, lag) {
    const base = start - lag, ring = this.ring, x = this.mic;
    let dot = 0, power = 0, sum = 0, near = 0;
    for (let i = 0; i < BLOCK; i++) {
      const y = ring[(base + i) & MASK];
      dot += x[i] * y;
      power += y * y;
      sum += y;
      near += x[i];
    }
    // Reject DC, weak references, implausible gain and ambiguous mixtures.
    const variance = power - sum * sum / BLOCK;
    const nearPower = energy - near * near / BLOCK;
    const covariance = dot - near * sum / BLOCK;
    if (variance < BLOCK * .004 ** 2 || nearPower < BLOCK * .002 ** 2 ||
        covariance * covariance < .975 * nearPower * variance) return null;
    const gain = covariance / variance;
    if (Math.abs(gain) < .015 || Math.abs(gain) > 1.35 ||
        energy + gain * (gain * power - 2 * dot) > BLOCK * .010 ** 2) return null;
    // Remove only the matched component. A short overlapping consonant survives
    // even if its contribution was too small to reject the whole-frame match.
    let residual = 0;
    for (let i = 0; i < BLOCK; i++) {
      const y = ring[(base + i) & MASK];
      const level = Math.max(-1, Math.min(1, x[i] - gain * y));
      residual += level * level;
      pcm.setInt16(i * 2, Math.round(level * (level < 0 ? 32768 : 32767)), true);
    }
    this.lag = lag;
    return residual;
  }
}

class VoiceProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.queue = [];
    this.playback = 0;
    this.history = new Float32Array(TAPS);
    this.pcm = new DataView(new ArrayBuffer(BLOCK * 2));
    this.reference = new EchoReference();
    this.resetCapture(0);
    this.port.onmessage = ({ data: m }) => {
      if (m.op === 'record') this.resetCapture(m.capture, m.echoGuard, m.localBargeIn);
      if (m.op === 'route') this.reference.clear(this.phase, this.bytes / 2);
      if (m.op === 'flush') {
        this.queue.length = 0;
        this.playback = m.playback;
        this.changed = false;
        this.hold = this.loud = this.quiet = this.lastOutput = 0;
        this.gain = this.target = 1;
        this.reference.clear(this.phase, this.bytes / 2);
      }
      if (m.op === 'queue' && m.playback === this.playback) {
        this.queue.push({ id: m.id, samples: m.samples, cursor: 0, power: 0, count: 0 });
        // A delayed WAV can arrive between microphone blocks, after onset.
        if (this.localBargeIn) this.checkHold();
      }
    };
  }
  resetCapture(id, echoGuard, localBargeIn) {
    this.capture = id;
    this.echoGuard = !!id && echoGuard === true;
    this.localBargeIn = !!id && localBargeIn === true;
    this.noise = 80;
    this.changed = false;
    this.hold = this.lastOutput = 0;
    this.resetInputClock();
    this.gain = this.target = 1;
  }
  resetInputClock() {
    this.reference.clear();
    new Uint8Array(this.pcm.buffer).fill(0);
    this.history.fill(0);
    this.phase = this.w = this.bytes = this.energy = 0;
    this.loud = this.quiet = 0;
  }
  detectOverlap() {
    // Without a server decision this is only a reversible pause. Do not send
    // interrupt, reset capture, advance the WAV or acknowledge any buffered end.
    const rms = acLevel(this.pcm);
    const active = rms > Math.max(OVERLAP_FLOOR, this.noise * 3.2);
    if (!active) this.noise = .96 * this.noise + .04 * Math.min(500, rms);
    this.loud = active ? this.loud + 1 : 0;
    this.quiet = active ? 0 : this.quiet + 1;
    this.checkHold();
  }
  checkHold() {
    if (!this.queue.length) return;
    if (!this.hold && this.loud >= 3) {
      this.hold = SHORT_HOLD;
      this.changed = true;
    }
    // A three-frame click gets only 80 ms to resolve. A longer correction
    // gives the server a further 480 ms of quiet to invalidate the whole turn.
    if (this.loud >= 4) this.hold = LONG_HOLD;
    if (this.hold && this.quiet >= this.hold) {
      this.hold = 0;
      this.gain = 0;
      this.changed = true;
    }
  }
  captureBlock(input) {
    for (let i = 0; i < input.length; ++i) {
      this.history[this.w] = input[i];
      this.w = (this.w + 1) & (TAPS - 1);
      this.phase += OUT_HZ;
      while (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        let x = resample(this.history, this.w, this.phase, input[i]);
        x = Math.max(-1, Math.min(1, x));
        if (this.echoGuard) this.reference.mic[this.bytes / 2] = x;
        this.energy += x * x;
        this.pcm.setInt16(this.bytes, Math.round(x * (x < 0 ? 32768 : 32767)), true);
        this.bytes += 2;
        if (this.bytes < BLOCK * 2) continue;
        const pcm = this.pcm.buffer;
        const reduced = this.echoGuard ? this.reference.reduce(this.pcm, this.energy) : null;
        const level = Math.sqrt((reduced ?? this.energy) / BLOCK);
        if (this.localBargeIn) this.detectOverlap();
        else {
          this.loud = level > .04 ? this.loud + 1 : 0;
          this.quiet = level <= .04 ? this.quiet + 1 : 0;
          if (this.queue.length && this.loud >= 3) this.target = .08;
          if (this.quiet >= 12) this.target = 1;
        }
        const echoDelayMs = reduced === null ? null : this.reference.lag * 1000 / OUT_HZ;
        this.port.postMessage({ type: 'pcm', capture: this.capture, pcm, level, echoDelayMs }, [pcm]);
        this.pcm = new DataView(new ArrayBuffer(BLOCK * 2));
        this.energy = this.bytes = 0;
      }
    }
  }
  process(inputs, outputs) {
    const input = inputs[0]?.[0];
    if (this.capture && input) this.captureBlock(input);
    else if (this.reference.written || this.bytes || this.loud || this.quiet) {
      // Discard partial input on a gap without unpausing old output.
      this.resetInputClock();
    }
    const out = outputs[0][0];
    const playing = this.queue.length > 0;
    out.fill(0);
    let at = 0;
    if (this.changed && playing) {
      const buf = this.queue[0];
      // One millisecond de-click ramp. No new sample from the queue is read.
      if (this.hold && this.lastOutput) {
        const n = Math.min(out.length, Math.ceil(sampleRate / 1000));
        for (; at < n; at++) out[at] = this.lastOutput * (1 - (at + 1) / n);
      }
      this.port.postMessage({type:'hold', paused:!!this.hold, capture:this.capture,
        playback:this.playback, id:buf.id, contextTime:(currentFrame + at) / sampleRate,
        positionMs:buf.cursor * 1000 / sampleRate});
      this.changed = false;
      buf.count = buf.power = 0;
    }
    if (this.hold) {
      if (this.echoGuard && input) this.reference.remember(out, at > 0);
      this.lastOutput = 0;
      return true;
    }
    while (this.queue.length && at < out.length) {
      const buf = this.queue[0];
      const start = buf.cursor === 0;
      const frame = currentFrame + at;
      const n = Math.min(out.length - at, buf.samples.length - buf.cursor);
      let signalFrame;
      for (let i = 0; i < n; ++i) {
        this.gain += (this.target - this.gain) * .01;
        const x = Math.max(-1, Math.min(1, buf.samples[buf.cursor++] * this.gain));
        out[at++] = x;
        if (!buf.signal && Math.abs(x) >= 1 / 32768) {
          buf.signal = true;
          signalFrame = frame + i;
        }
        buf.power += x * x;
      }
      buf.count += n;
      const end = buf.cursor === buf.samples.length;
      if (signalFrame !== undefined || start || end || buf.count >= sampleRate / 60) {
        this.port.postMessage({
          type: 'render', id: buf.id, playback: this.playback, start, end,
          signalFrame, contextTime: frame / sampleRate, positionMs: (buf.cursor - n) * 1000 / sampleRate,
          endTime: (frame + n) / sampleRate, level: Math.sqrt(buf.power / buf.count)
        });
        buf.count = buf.power = 0;
      }
      if (end) this.queue.shift();
    }
    this.lastOutput = out[out.length - 1];
    if (this.echoGuard && input) this.reference.remember(out, playing);
    return true;
  }
}

registerProcessor('ollobu-duplex', VoiceProcessor);
