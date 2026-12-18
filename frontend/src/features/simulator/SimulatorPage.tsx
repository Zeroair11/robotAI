import { useEffect, useRef, useState, type FormEvent } from "react";
import { Bot, CreditCard, Hand, Mic, MicOff, Power, Send, Sparkles, Square, Terminal, Volume2, VolumeX } from "lucide-react";
import { buildWsUrl } from "@/config/app.config";
import { apiClient } from "@/middleware/apiClient";
import { RobotFaceCanvas } from "@/shared/components/RobotFaceCanvas";
import { useConfigStore } from "@/shared/stores/useConfigStore";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { ChildProfile, NfcCardItem, SimulatorDeviceResponse } from "@/shared/types/api";
import { SimulatorAudioEngine, type AudioPlaybackState } from "@/shared/utils/audioEngine";

interface ProtocolLogEntry {
  id: string;
  dir: "TX" | "RX" | "SYS";
  summary: string;
  payload?: string;
  time: string;
}

export function SimulatorPage() {
  const publicCfg = useConfigStore((s) => s.config);
  const pushToast = useToastStore((s) => s.push);

  const [children, setChildren] = useState<ChildProfile[]>([]);
  const [selectedChildId, setSelectedChildId] = useState("");
  const [simInfo, setSimInfo] = useState<SimulatorDeviceResponse | null>(null);
  const [connected, setConnected] = useState(false);
  const [isRecording, setIsRecording] = useState(false);

  const [status, setStatus] = useState("offline");
  const [emotion, setEmotion] = useState("happy");
  const [subtitle, setSubtitle] = useState(
    "Nhấn 'Tạo nhanh & Bật Robot Giả lập' để trải nghiệm End-to-End không cần ESP32!"
  );
  const [lastTranscript, setLastTranscript] = useState("");
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);
  const [lastTtfaMs, setLastTtfaMs] = useState<number | null>(null);
  const [volume, setVolume] = useState(65);
  const [textInput, setTextInput] = useState("");
  const [logs, setLogs] = useState<ProtocolLogEntry[]>([]);
  const [nfcCards, setNfcCards] = useState<NfcCardItem[]>([]);
  const [seedingNfc, setSeedingNfc] = useState(false);

  // Live Audio Telemetry & Streaming Sentence Queue Status
  const [audioState, setAudioState] = useState<AudioPlaybackState>("locked");
  const [receivedAudioBytes, setReceivedAudioBytes] = useState(0);
  const [lastAudioFormat, setLastAudioFormat] = useState("mp3");

  const wsRef = useRef<WebSocket | null>(null);
  const audioEngineRef = useRef<SimulatorAudioEngine | null>(null);
  const currentSentenceChunksRef = useRef<Uint8Array[]>([]);
  const ttsFormatRef = useRef<string>("mp3");
  const ttsStreamDoneRef = useRef<boolean>(true);
  const volumeRef = useRef(volume);
  volumeRef.current = volume;

  const pushLog = (dir: "TX" | "RX" | "SYS", summary: string, payload?: unknown) => {
    setLogs((prev) => [
      ...prev.slice(-100),
      {
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        dir,
        summary,
        payload: payload ? JSON.stringify(payload) : undefined,
        time: new Date().toLocaleTimeString("vi-VN"),
      },
    ]);
  };

  useEffect(() => {
    audioEngineRef.current = new SimulatorAudioEngine();
    const loadChildren = async () => {
      try {
        const [chRes, nfcRes] = await Promise.all([
          apiClient.get<ChildProfile[]>("/children"),
          apiClient.get<NfcCardItem[]>("/nfc-cards"),
        ]);
        setChildren(chRes.data);
        if (chRes.data[0]) setSelectedChildId(chRes.data[0].id);
        setNfcCards(nfcRes.data);
      } catch {
        // handled
      }
    };
    void loadChildren();

    return () => {
      wsRef.current?.close();
      audioEngineRef.current?.dispose();
    };
  }, []);

  const ensureAudioUnlocked = async () => {
    const ok = await audioEngineRef.current?.unlockAudio();
    if (ok) {
      setAudioState((prev) => (prev === "locked" || prev === "blocked" ? "ready" : prev));
    }
    return Boolean(ok);
  };

  const handleTestSpeaker = async () => {
    const ok = await audioEngineRef.current?.playTestTone(volumeRef.current);
    if (ok) {
      setAudioState("ready");
      pushLog("SYS", "Test Loa OK — AudioContext đang hoạt động (running)");
      pushToast("success", "Loa trình duyệt đã mở tiếng! Bạn có nghe thấy tiếng chuông tinh-tinh không?");
    } else {
      setAudioState("blocked");
      pushToast(
        "warning",
        "Trình duyệt vẫn đang chặn âm thanh. Hãy kiểm tra loa máy tính / quyền phát âm thanh của tab."
      );
    }
  };

  const enqueueCurrentSentence = (label: string) => {
    const chunks = currentSentenceChunksRef.current;
    currentSentenceChunksRef.current = [];
    if (chunks.length === 0) return;

    const queuedBytes = audioEngineRef.current?.enqueueAudioSentence(
      chunks,
      ttsFormatRef.current,
      volumeRef.current,
      {
        onQueueDrained: () => {
          if (ttsStreamDoneRef.current) {
            setAudioState("ready");
            setStatus("idle");
          }
        },
        onError: (reason) => {
          if (reason === "autoplay_blocked") {
            setAudioState("blocked");
            pushToast(
              "warning",
              "Trình duyệt đang chặn tự phát tiếng. Hãy bấm nút 'Test Loa' để mở khóa âm thanh!"
            );
          } else {
            setAudioState("error");
            pushLog("SYS", `Lỗi giải mã/phát âm thanh: ${reason}`);
          }
        },
      }
    );

    if (queuedBytes && queuedBytes > 0) {
      setAudioState("playing");
      pushLog("SYS", `Phát ngay ${label} (${(queuedBytes / 1024).toFixed(1)} KB ${ttsFormatRef.current.toUpperCase()})`);
    }
  };

  const connectSimulator = async () => {
    await ensureAudioUnlocked();
    try {
      const res = await apiClient.post<SimulatorDeviceResponse>("/devices/simulator", {
        name: "EduBot Web Simulator",
        child_id: selectedChildId || null,
      });
      setSimInfo(res.data);
      setVolume(res.data.device.volume_percent);

      wsRef.current?.close();
      const wsUrl = buildWsUrl(publicCfg.protocol.ws_device_path || "/ws/device", res.data.device_token);
      const ws = new WebSocket(wsUrl);
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        setConnected(true);
        setStatus("idle");
        const hello = {
          type: "hello",
          version: 1,
          transport: "websocket",
          client_type: "web_simulator",
          features: { mcp: true, chime: true, barge_in: true },
          audio_params: {
            format: "pcm",
            sample_rate: 16000,
            channels: 1,
            frame_duration: 60,
          },
        };
        ws.send(JSON.stringify(hello));
        pushLog("TX", "hello (pcm16 16kHz mono 60ms)", hello);
      };

      ws.onclose = () => {
        setConnected(false);
        setIsRecording(false);
        setStatus("offline");
        audioEngineRef.current?.stopCapture();
        pushLog("SYS", "WebSocket đã ngắt kết nối");
      };

      ws.onmessage = async (event) => {
        if (event.data instanceof ArrayBuffer) {
          const chunk = new Uint8Array(event.data);
          currentSentenceChunksRef.current.push(chunk);
          setReceivedAudioBytes((prev) => prev + chunk.byteLength);
          setAudioState((prev) => (prev === "playing" ? "playing" : "receiving"));
          return;
        }
        try {
          const data = JSON.parse(String(event.data)) as Record<string, unknown>;
          const type = String(data.type || "");
          pushLog("RX", `${type}${data.state ? `:${String(data.state)}` : ""}`, data);

          if (type === "hello") {
            const profile = (data.child_profile as Record<string, unknown>) || {};
            setSubtitle(`Xin chào ${String(profile.name || "bé")}! Bạn robot sẵn sàng chơi cùng bé rồi nè!`);
            if (data.ai_ready === false) {
              pushToast(
                "warning",
                "Chưa có GEMINI_API_KEY. Bạn vẫn có thể test Chime, Xoa đầu, Guardrails & Parent Broadcast, hoặc nhập API Key ở mục Thiết bị -> Cấu hình Cloud AI."
              );
            }
          } else if (type === "chime") {
            const sound = String(data.sound || "listen_start") as "listen_start" | "pat_giggle";
            void audioEngineRef.current?.playChime(sound, volumeRef.current);
          } else if (type === "nfc_ack") {
            setSubtitle(`Đã nhận thẻ NFC: ${String(data.title || data.uid)}!`);
            setStatus("thinking");
          } else if (type === "stt") {
            setLastTranscript(String(data.text || ""));
            setStatus("thinking");
          } else if (type === "llm") {
            setSubtitle(String(data.text || ""));
            if (data.emotion) setEmotion(String(data.emotion));
            if (typeof data.latency_ms === "number") setLastLatencyMs(data.latency_ms);
          } else if (type === "system_notice") {
            setSubtitle(String(data.message || ""));
            if (data.code === "QUOTA_EXCEEDED" || data.code === "QUIET_HOURS") {
              setStatus("sleeping");
              setEmotion("sleepy");
            }
          } else if (type === "tts") {
            const state = String(data.state || "");
            if (state === "start") {
              audioEngineRef.current?.stopPlayback();
              currentSentenceChunksRef.current = [];
              ttsStreamDoneRef.current = false;
              setReceivedAudioBytes(0);
              const fmt = String(data.audio_format || "mp3");
              ttsFormatRef.current = fmt;
              setLastAudioFormat(fmt);
              if (typeof data.ttfa_ms === "number") setLastTtfaMs(data.ttfa_ms);
              setAudioState("receiving");
              setStatus("speaking");
            } else if (state === "sentence_start") {
              currentSentenceChunksRef.current = [];
              if (data.audio_format) {
                const fmt = String(data.audio_format);
                ttsFormatRef.current = fmt;
                setLastAudioFormat(fmt);
              }
            } else if (state === "sentence_end") {
              // Play Sentence 1 IMMEDIATELY without waiting for `tts: stop`!
              const idx = typeof data.sentence_index === "number" ? data.sentence_index + 1 : 1;
              enqueueCurrentSentence(`câu ${idx}`);
            } else if (state === "stop") {
              ttsStreamDoneRef.current = true;
              if (data.reason) {
                // Preempted by Barge-in / Instant Sleep / Broadcast
                audioEngineRef.current?.stopPlayback();
                currentSentenceChunksRef.current = [];
                setAudioState("ready");
                setStatus("idle");
              } else {
                // Flush any trailing chunks (backward compatibility)
                if (currentSentenceChunksRef.current.length > 0) {
                  enqueueCurrentSentence("đoạn cuối");
                }
                if (!audioEngineRef.current?.isPlayingOrQueued()) {
                  setAudioState("ready");
                  setStatus("idle");
                }
              }
            }
          } else if (type === "mcp") {
            const params = (data.payload as { params?: { name?: string; arguments?: Record<string, unknown> } })
              ?.params;
            if (params?.name === "self.set_emotion" && params.arguments?.emotion) {
              setEmotion(String(params.arguments.emotion));
            } else if (params?.name === "self.set_volume" && typeof params.arguments?.volume === "number") {
              setVolume(params.arguments.volume);
            } else if (params?.name === "self.play_sfx") {
              const sfx = String(params.arguments?.name || "star") as "applause" | "giggle" | "star";
              void audioEngineRef.current?.playChime(sfx === "giggle" ? "pat_giggle" : sfx, volumeRef.current);
            } else if (params?.name === "self.sleep") {
              audioEngineRef.current?.stopPlayback();
              ttsStreamDoneRef.current = true;
              setStatus("sleeping");
              setEmotion("sleepy");
              setAudioState("ready");
              void audioEngineRef.current?.playChime("sleep", volumeRef.current);
            }
          }
        } catch {
          // ignore malformed JSON
        }
      };
    } catch {
      // handled by apiClient
    }
  };

  const disconnectSimulator = () => {
    wsRef.current?.close();
    audioEngineRef.current?.stopCapture();
    audioEngineRef.current?.stopPlayback();
  };

  const toggleMicrophone = async () => {
    await ensureAudioUnlocked();
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      pushToast("warning", "Hãy kết nối Robot Giả lập trước khi bấm nói.");
      return;
    }

    if (isRecording) {
      audioEngineRef.current?.stopCapture();
      setIsRecording(false);
      const stopMsg = { type: "listen", state: "stop" };
      ws.send(JSON.stringify(stopMsg));
      pushLog("TX", "listen:stop", stopMsg);
      setStatus("thinking");
      return;
    }

    try {
      audioEngineRef.current?.stopPlayback();
      const startMsg = { type: "listen", state: "start", mode: "manual" };
      ws.send(JSON.stringify(startMsg));
      pushLog("TX", "listen:start (PCM16 16kHz)", startMsg);
      setStatus("listening");

      await audioEngineRef.current?.startCapture((pcmFrame) => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(pcmFrame);
        }
      });
      setIsRecording(true);
    } catch {
      pushToast("error", "Không thể truy cập Microphone. Bạn vẫn có thể gõ câu thoại ở ô bên dưới để test!");
      setStatus("idle");
    }
  };

  const handleBargeIn = () => {
    const ws = wsRef.current;
    audioEngineRef.current?.stopPlayback();
    ttsStreamDoneRef.current = true;
    currentSentenceChunksRef.current = [];
    setAudioState("ready");
    if (ws && ws.readyState === WebSocket.OPEN) {
      const abortMsg = { type: "abort", reason: "ptt_pressed" };
      ws.send(JSON.stringify(abortMsg));
      pushLog("TX", "abort (Barge-in)", abortMsg);
      setStatus("idle");
    }
  };

  const handleHeadPat = async () => {
    await ensureAudioUnlocked();
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      const msg = { type: "touch", gesture: "pat" };
      ws.send(JSON.stringify(msg));
      pushLog("TX", "touch:pat (TTP223)", msg);
    }
  };

  const handleSendText = async (e: FormEvent) => {
    e.preventDefault();
    await ensureAudioUnlocked();
    const ws = wsRef.current;
    if (!textInput.trim() || !ws || ws.readyState !== WebSocket.OPEN) return;
    const msg = { type: "text_input", text: textInput.trim() };
    ws.send(JSON.stringify(msg));
    pushLog("TX", "text_input", msg);
    setTextInput("");
  };

  const handleSeedSampleNfc = async () => {
    setSeedingNfc(true);
    try {
      const res = await apiClient.post<NfcCardItem[]>("/nfc-cards/seed-samples");
      setNfcCards(res.data);
      pushToast("success", "Đã tạo 4 thẻ học NFC mẫu (Con Voi, Chữ A, Quả Táo, Đi Ngủ)!");
    } finally {
      setSeedingNfc(false);
    }
  };

  const handleSwipeNfcCard = async (card: NfcCardItem) => {
    await ensureAudioUnlocked();
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      pushToast("warning", "Hãy bấm 'Tạo nhanh & Bật Robot Giả lập' trước khi quẹt thẻ NFC!");
      return;
    }
    const msg = { type: "nfc", uid: card.uid };
    ws.send(JSON.stringify(msg));
    pushLog("TX", `nfc:swipe (${card.title} — ${card.uid})`, msg);
  };

  const audioBadge = (() => {
    const kb = (receivedAudioBytes / 1024).toFixed(1);
    if (audioState === "playing") {
      return {
        cls: "bg-emerald-100 text-emerald-800",
        label: `Đang phát giọng nói (${kb} KB ${lastAudioFormat.toUpperCase()})`,
      };
    }
    if (audioState === "receiving") {
      return {
        cls: "bg-sky-100 text-sky-800",
        label: `Đang nhận âm thanh (${kb} KB)...`,
      };
    }
    if (audioState === "blocked") {
      return {
        cls: "bg-rose-100 text-rose-800",
        label: "Trình duyệt chặn tiếng — bấm Test Loa để mở!",
      };
    }
    if (audioState === "error") {
      return {
        cls: "bg-amber-100 text-amber-900",
        label: "Không nhận được dữ liệu âm thanh",
      };
    }
    if (audioState === "ready") {
      return {
        cls: "bg-indigo-50 text-indigo-700",
        label: receivedAudioBytes > 0 ? `Loa sẵn sàng (vừa phát ${kb} KB)` : "Loa sẵn sàng",
      };
    }
    return {
      cls: "bg-slate-100 text-slate-600",
      label: "Bấm Test Loa hoặc Bật Robot để mở âm thanh",
    };
  })();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-slate-900">
            <Bot className="h-6 w-6 text-indigo-600" />
            Web Voice Simulator (Test End-to-End không cần ESP32)
          </h1>
          <p className="text-sm text-slate-500">
            Kết nối trực tiếp <code>/ws/device</code> bằng PCM16 16kHz mono 60ms — phát ngay từng câu (Sentence Streaming Queue).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedChildId}
            onChange={(e) => setSelectedChildId(e.target.value)}
            disabled={connected}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">Không gán bé cụ thể</option>
            {children.map((c) => (
              <option key={c.id} value={c.id}>
                Bé {c.name} ({c.age} tuổi)
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => void handleTestSpeaker()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2 text-sm font-semibold text-emerald-800 hover:bg-emerald-100"
          >
            <Volume2 className="h-4 w-4" />
            Test Loa
          </button>

          {!connected ? (
            <button
              type="button"
              onClick={() => void connectSimulator()}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
            >
              <Power className="h-4 w-4" />
              {simInfo ? "Kết nối lại Simulator" : "Tạo nhanh & Bật Robot Giả lập"}
            </button>
          ) : (
            <button
              type="button"
              onClick={disconnectSimulator}
              className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700"
            >
              <Power className="h-4 w-4" />
              Tắt Robot
            </button>
          )}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Virtual Robot Stage */}
        <div className="flex flex-col items-center rounded-3xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-2 flex w-full flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
            <span className="font-semibold uppercase">
              Trạng thái: <span className="text-indigo-600">{status}</span> • Cảm xúc: <strong>{emotion}</strong>
            </span>
            <span className="flex items-center gap-1.5">
              <Volume2 className="h-3.5 w-3.5" /> {volume}%
              {lastLatencyMs !== null && (
                <span className="rounded bg-indigo-100 px-1.5 py-0.5 font-mono text-indigo-700" title="LLM Latency">
                  LLM {lastLatencyMs}ms
                </span>
              )}
              {lastTtfaMs !== null && (
                <span className="rounded bg-emerald-100 px-1.5 py-0.5 font-mono text-emerald-700" title="Time To First Audio">
                  TTFA {lastTtfaMs}ms
                </span>
              )}
            </span>
          </div>

          {/* Live Audio Telemetry Pill */}
          <div className="mb-3 flex w-full items-center justify-center">
            <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${audioBadge.cls}`}>
              {audioState === "blocked" ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
              {audioBadge.label}
            </span>
          </div>

          <RobotFaceCanvas emotion={emotion} status={status} size={210} className="my-2" />

          {/* Subtitles */}
          <div className="mt-3 w-full rounded-2xl bg-slate-50 p-4 text-center">
            {lastTranscript && (
              <p className="mb-1 text-xs text-slate-500">
                Bé vừa nói: <em>“{lastTranscript}”</em>
              </p>
            )}
            <p className="text-sm font-medium text-slate-800">{subtitle}</p>
          </div>

          {/* Hardware-like buttons */}
          <div className="mt-5 flex flex-wrap justify-center gap-3">
            <button
              type="button"
              disabled={!connected}
              onClick={() => void toggleMicrophone()}
              className={`inline-flex items-center gap-2 rounded-2xl px-6 py-3 text-sm font-bold text-white shadow-sm transition disabled:opacity-50 ${
                isRecording ? "animate-pulse bg-rose-600 hover:bg-rose-700" : "bg-emerald-600 hover:bg-emerald-700"
              }`}
            >
              {isRecording ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              {isRecording ? "Dừng nói & Gửi" : "Nhấn để Nói (PTT)"}
            </button>

            <button
              type="button"
              disabled={!connected}
              onClick={handleBargeIn}
              className="inline-flex items-center gap-1.5 rounded-2xl bg-amber-500 px-4 py-3 text-sm font-semibold text-white hover:bg-amber-600 disabled:opacity-50"
            >
              <Square className="h-4 w-4" />
              Ngắt lời (Abort)
            </button>

            <button
              type="button"
              disabled={!connected}
              onClick={() => void handleHeadPat()}
              className="inline-flex items-center gap-1.5 rounded-2xl bg-pink-500 px-4 py-3 text-sm font-semibold text-white hover:bg-pink-600 disabled:opacity-50"
            >
              <Hand className="h-4 w-4" />
              Xoa đầu (TTP223)
            </button>
          </div>

          {/* Quick Text Input (test without microphone) */}
          <form onSubmit={(e) => void handleSendText(e)} className="mt-4 flex w-full gap-2">
            <input
              type="text"
              disabled={!connected}
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder="Hoặc gõ câu bé hỏi tại đây để test nhanh không cần mic..."
              className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2 text-sm disabled:bg-slate-100"
            />
            <button
              type="submit"
              disabled={!connected || !textInput.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              Gửi
            </button>
          </form>

          {/* Interactive NFC Card Swipe Bar */}
          <div className="mt-4 w-full rounded-2xl border border-indigo-100 bg-indigo-50/60 p-3.5">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 text-xs font-bold text-indigo-950">
                <CreditCard className="h-4 w-4 text-indigo-600" />
                Quẹt thẻ học NFC giả lập (PN532 I2C)
              </span>
              {nfcCards.length < 4 && (
                <button
                  type="button"
                  disabled={seedingNfc}
                  onClick={() => void handleSeedSampleNfc()}
                  className="inline-flex items-center gap-1 rounded-lg bg-white px-2.5 py-1 text-[11px] font-semibold text-indigo-700 shadow-sm hover:bg-indigo-100 disabled:opacity-50"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {seedingNfc ? "Đang tạo..." : "Tạo 4 thẻ mẫu"}
                </button>
              )}
            </div>
            {nfcCards.length === 0 ? (
              <p className="text-xs text-slate-600">
                Bấm <strong>“Tạo 4 thẻ mẫu”</strong> (Con Voi, Chữ A, Quả Táo, Đi Ngủ) để thử quẹt thẻ tương tác ngay!
              </p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {nfcCards.map((card) => (
                  <button
                    key={card.id}
                    type="button"
                    disabled={!connected}
                    onClick={() => void handleSwipeNfcCard(card)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 shadow-sm transition hover:border-indigo-400 hover:bg-indigo-600 hover:text-white disabled:opacity-50"
                    title={`UID: ${card.uid} — ${card.prompt_hint}`}
                  >
                    <CreditCard className="h-3.5 w-3.5" />
                    {card.title}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Protocol JSON / MCP & Latency Inspector */}
        <div className="flex flex-col rounded-3xl border border-slate-800 bg-slate-950 p-5 text-slate-100 shadow-sm">
          <div className="mb-3 flex items-center justify-between border-b border-slate-800 pb-2 text-xs">
            <span className="flex items-center gap-2 font-mono font-bold text-sky-400">
              <Terminal className="h-4 w-4" />
              Protocol v1 JSON / MCP Inspector
            </span>
            <button
              type="button"
              onClick={() => setLogs([])}
              className="rounded bg-slate-800 px-2 py-0.5 text-slate-300 hover:bg-slate-700"
            >
              Xóa log
            </button>
          </div>

          <div className="h-[440px] flex-1 space-y-2 overflow-y-auto font-mono text-xs">
            {logs.length === 0 ? (
              <p className="py-12 text-center text-slate-500">Chưa có gói tin WebSocket nào.</p>
            ) : (
              logs.map((item) => (
                <div key={item.id} className="rounded-lg bg-slate-900/90 p-2.5">
                  <div className="flex items-center justify-between">
                    <span
                      className={`font-bold ${
                        item.dir === "TX"
                          ? "text-emerald-400"
                          : item.dir === "RX"
                            ? "text-sky-400"
                            : "text-amber-400"
                      }`}
                    >
                      [{item.dir}] {item.summary}
                    </span>
                    <span className="text-[10px] text-slate-500">{item.time}</span>
                  </div>
                  {item.payload && (
                    <p className="mt-1 break-all text-[11px] text-slate-400">{item.payload}</p>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
