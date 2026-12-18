/**
 * Web Audio Engine for the Web Voice Simulator:
 * - Captures microphone input and downsamples to 16kHz mono PCM16 (60ms = 960 samples = 1920 bytes)
 * - Explicitly unlocks AudioContext on user gesture (satisfies Chrome/Edge Autoplay Policy)
 * - Plays gentle local Chime SFX & "Test Loa" verification sound
 * - Streaming Sentence Audio Queue: plays Sentence 1 immediately on `tts: sentence_end`
 *   while Sentences 2..N download & decode seamlessly in sequence
 * - Instant `stopPlayback()` flushes queue & stops active audio on Barge-in (`abort`) / Instant Sleep
 */

export type AudioPlaybackState = "locked" | "ready" | "receiving" | "playing" | "blocked" | "error";

interface QueuedSentence {
  bytes: Uint8Array<ArrayBuffer>;
  format: string;
  volumePercent: number;
  generation: number;
}

export class SimulatorAudioEngine {
  private audioCtx: AudioContext | null = null;
  private mediaStream: MediaStream | null = null;
  private processor: ScriptProcessorNode | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private activePlaybackSource: AudioBufferSourceNode | null = null;
  private activeHtmlAudio: HTMLAudioElement | null = null;
  private activeBlobUrl: string | null = null;
  private pcmRemainder: number[] = [];

  private playbackGeneration = 0;
  private sentenceQueue: QueuedSentence[] = [];
  private isDrainingQueue = false;
  private onQueueDrained: (() => void) | null = null;
  private onPlaybackError: ((reason: string) => void) | null = null;

  private readonly targetSampleRate = 16000;
  private readonly samplesPerFrame = 960; // 60ms @ 16kHz

  private async ensureContext(): Promise<AudioContext> {
    if (!this.audioCtx || this.audioCtx.state === "closed") {
      this.audioCtx = new AudioContext();
    }
    if (this.audioCtx.state === "suspended") {
      try {
        await this.audioCtx.resume();
      } catch {
        // Browser autoplay policy may require a direct click gesture
      }
    }
    return this.audioCtx;
  }

  public getContextState(): AudioContextState | "uninitialized" {
    return this.audioCtx ? this.audioCtx.state : "uninitialized";
  }

  public isPlayingOrQueued(): boolean {
    return this.isDrainingQueue || this.sentenceQueue.length > 0;
  }

  public async unlockAudio(): Promise<boolean> {
    const ctx = await this.ensureContext();
    return ctx.state === "running";
  }

  public async playTestTone(volumePercent = 70): Promise<boolean> {
    const unlocked = await this.unlockAudio();
    if (!unlocked) return false;
    await this.playChime("star", volumePercent);
    return true;
  }

  public async playChime(
    kind: "listen_start" | "pat_giggle" | "applause" | "star" | "sleep" = "listen_start",
    volumePercent = 70
  ): Promise<void> {
    try {
      const ctx = await this.ensureContext();
      if (ctx.state !== "running") return;
      const now = ctx.currentTime;
      const gainLevel = 0.2 * (Math.max(10, Math.min(volumePercent, 75)) / 75);
      const notes =
        kind === "listen_start"
          ? [659.25, 880]
          : kind === "pat_giggle"
            ? [523.25, 659.25, 783.99]
            : kind === "sleep"
              ? [440, 329.63]
              : [523.25, 659.25, 783.99, 1046.5];

      notes.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + idx * 0.085);
        gain.gain.setValueAtTime(0.001, now + idx * 0.085);
        gain.gain.exponentialRampToValueAtTime(gainLevel, now + idx * 0.085 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.085 + 0.19);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * 0.085);
        osc.stop(now + idx * 0.085 + 0.21);
      });
    } catch {
      // Ignore autoplay errors prior to user gesture
    }
  }

  public async startCapture(onPcmFrame: (frame: ArrayBuffer) => void): Promise<void> {
    this.stopCapture();
    const ctx = await this.ensureContext();
    this.mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });

    this.sourceNode = ctx.createMediaStreamSource(this.mediaStream);
    this.processor = ctx.createScriptProcessor(4096, 1, 1);
    this.pcmRemainder = [];

    const inputRate = ctx.sampleRate;
    this.processor.onaudioprocess = (event) => {
      const input = event.inputBuffer.getChannelData(0);
      const downsampled = this.downsample(input, inputRate, this.targetSampleRate);
      for (let i = 0; i < downsampled.length; i += 1) {
        this.pcmRemainder.push(downsampled[i]);
      }

      while (this.pcmRemainder.length >= this.samplesPerFrame) {
        const chunk = this.pcmRemainder.splice(0, this.samplesPerFrame);
        const buf = new ArrayBuffer(this.samplesPerFrame * 2);
        const view = new DataView(buf);
        for (let i = 0; i < this.samplesPerFrame; i += 1) {
          const clamped = Math.max(-1, Math.min(1, chunk[i]));
          view.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
        }
        onPcmFrame(buf);
      }
    };

    this.sourceNode.connect(this.processor);
    this.processor.connect(ctx.destination);
  }

  public stopCapture(): void {
    if (this.processor) {
      this.processor.disconnect();
      this.processor.onaudioprocess = null;
      this.processor = null;
    }
    if (this.sourceNode) {
      this.sourceNode.disconnect();
      this.sourceNode = null;
    }
    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((t) => t.stop());
      this.mediaStream = null;
    }
    this.pcmRemainder = [];
  }

  /**
   * Immediately halts current playback and clears all pending queued sentences.
   * Ensures zero audio overlap on Barge-in (`abort`) or Instant Sleep.
   */
  public stopPlayback(): void {
    this.playbackGeneration += 1;
    this.sentenceQueue = [];
    this.isDrainingQueue = false;
    this.onQueueDrained = null;

    if (this.activePlaybackSource) {
      try {
        this.activePlaybackSource.onended = null;
        this.activePlaybackSource.stop();
        this.activePlaybackSource.disconnect();
      } catch {
        // already stopped
      }
      this.activePlaybackSource = null;
    }
    if (this.activeHtmlAudio) {
      try {
        this.activeHtmlAudio.onended = null;
        this.activeHtmlAudio.pause();
        this.activeHtmlAudio.src = "";
      } catch {
        // ignore
      }
      this.activeHtmlAudio = null;
    }
    if (this.activeBlobUrl) {
      URL.revokeObjectURL(this.activeBlobUrl);
      this.activeBlobUrl = null;
    }
  }

  /**
   * Enqueues a completed sentence's audio chunks for immediate sequential playback.
   * Sentence 1 starts playing right away without waiting for `tts: stop`.
   */
  public enqueueAudioSentence(
    chunks: Uint8Array[],
    format: string,
    volumePercent = 70,
    callbacks?: {
      onQueueDrained?: () => void;
      onError?: (reason: string) => void;
    }
  ): number {
    const totalLen = chunks.reduce((sum, c) => sum + c.byteLength, 0);
    if (totalLen === 0) return 0;

    const merged = new Uint8Array(new ArrayBuffer(totalLen));
    let offset = 0;
    for (const c of chunks) {
      merged.set(c, offset);
      offset += c.byteLength;
    }

    if (callbacks?.onQueueDrained) this.onQueueDrained = callbacks.onQueueDrained;
    if (callbacks?.onError) this.onPlaybackError = callbacks.onError;

    this.sentenceQueue.push({
      bytes: merged,
      format,
      volumePercent,
      generation: this.playbackGeneration,
    });

    if (!this.isDrainingQueue) {
      void this.drainQueue();
    }
    return totalLen;
  }

  private async drainQueue(): Promise<void> {
    if (this.isDrainingQueue) return;
    this.isDrainingQueue = true;

    try {
      while (this.sentenceQueue.length > 0) {
        const next = this.sentenceQueue.shift();
        if (!next || next.generation !== this.playbackGeneration) {
          break;
        }
        const res = await this.playSingleBuffer(next.bytes, next.format, next.volumePercent, next.generation);
        if (!res.ok && res.reason && res.reason !== "cancelled") {
          this.onPlaybackError?.(res.reason);
        }
        if (next.generation !== this.playbackGeneration) {
          break;
        }
      }
    } finally {
      this.isDrainingQueue = false;
      if (this.sentenceQueue.length === 0) {
        this.onQueueDrained?.();
      }
    }
  }

  private async playSingleBuffer(
    merged: Uint8Array<ArrayBuffer>,
    format: string,
    volumePercent: number,
    gen: number
  ): Promise<{ ok: boolean; reason?: string }> {
    const gainScalar = Math.max(0.05, Math.min(volumePercent, 75)) / 75;
    const ctx = await this.ensureContext();

    if (ctx.state === "running") {
      try {
        let audioBuffer: AudioBuffer;
        if (format === "mp3") {
          const copy = merged.buffer.slice(merged.byteOffset, merged.byteOffset + merged.byteLength);
          audioBuffer = await ctx.decodeAudioData(copy);
        } else {
          const sampleCount = Math.floor(merged.byteLength / 2);
          audioBuffer = ctx.createBuffer(1, sampleCount, this.targetSampleRate);
          const channel = audioBuffer.getChannelData(0);
          const view = new DataView(merged.buffer, merged.byteOffset, merged.byteLength);
          for (let i = 0; i < sampleCount; i += 1) {
            channel[i] = view.getInt16(i * 2, true) / 32768;
          }
        }

        if (gen !== this.playbackGeneration) {
          return { ok: false, reason: "cancelled" };
        }

        return await new Promise<{ ok: boolean; reason?: string }>((resolve) => {
          const source = ctx.createBufferSource();
          const gain = ctx.createGain();
          gain.gain.value = gainScalar;
          source.buffer = audioBuffer;
          source.connect(gain);
          gain.connect(ctx.destination);
          this.activePlaybackSource = source;
          source.onended = () => {
            if (this.activePlaybackSource === source) {
              this.activePlaybackSource = null;
            }
            resolve({ ok: true });
          };
          source.start(0);
        });
      } catch {
        // Fall through to HTMLAudioElement for MP3
      }
    }

    if (format === "mp3") {
      try {
        const blob = new Blob([merged], { type: "audio/mpeg" });
        const url = URL.createObjectURL(blob);
        this.activeBlobUrl = url;
        const el = new Audio(url);
        el.volume = gainScalar;
        this.activeHtmlAudio = el;

        return await new Promise<{ ok: boolean; reason?: string }>((resolve) => {
          const cleanup = () => {
            if (this.activeBlobUrl === url) {
              URL.revokeObjectURL(url);
              this.activeBlobUrl = null;
            }
            if (this.activeHtmlAudio === el) {
              this.activeHtmlAudio = null;
            }
          };
          el.onended = () => {
            cleanup();
            resolve({ ok: true });
          };
          el.onerror = () => {
            cleanup();
            resolve({ ok: false, reason: "decode_error" });
          };
          void el.play().catch(() => {
            cleanup();
            resolve({ ok: false, reason: "autoplay_blocked" });
          });
        });
      } catch {
        return { ok: false, reason: "autoplay_blocked" };
      }
    }

    return { ok: false, reason: "autoplay_blocked" };
  }

  private downsample(input: Float32Array, fromRate: number, toRate: number): number[] {
    if (fromRate === toRate) return Array.from(input);
    const ratio = fromRate / toRate;
    const newLen = Math.floor(input.length / ratio);
    const result: number[] = new Array(newLen);
    for (let i = 0; i < newLen; i += 1) {
      const start = Math.floor(i * ratio);
      const end = Math.min(input.length, Math.floor((i + 1) * ratio));
      let sum = 0;
      let count = 0;
      for (let j = start; j < end; j += 1) {
        sum += input[j];
        count += 1;
      }
      result[i] = count > 0 ? sum / count : 0;
    }
    return result;
  }

  public dispose(): void {
    this.stopCapture();
    this.stopPlayback();
    if (this.audioCtx && this.audioCtx.state !== "closed") {
      void this.audioCtx.close();
    }
    this.audioCtx = null;
  }
}
