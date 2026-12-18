import { useEffect, useState } from "react";

interface RobotFaceCanvasProps {
  emotion?: string;
  status?: string;
  size?: number;
  className?: string;
}

const BG_BY_EMOTION: Record<string, string> = {
  happy: "from-sky-400 to-indigo-500",
  curious: "from-violet-400 to-indigo-600",
  loving: "from-pink-400 to-rose-500",
  encouraging: "from-amber-400 to-orange-500",
  sleepy: "from-slate-600 to-slate-800",
  sad: "from-blue-400 to-slate-500",
  listening: "from-emerald-400 to-teal-500",
};

export function RobotFaceCanvas({
  emotion = "happy",
  status = "idle",
  size = 180,
  className = "",
}: RobotFaceCanvasProps) {
  const [blink, setBlink] = useState(false);
  const [talkPhase, setTalkPhase] = useState(0);

  const isSleeping = status === "sleeping" || emotion === "sleepy";
  const isSpeaking = status === "speaking";
  const isListening = status === "listening";
  const isThinking = status === "thinking";

  useEffect(() => {
    const id = window.setInterval(() => {
      setBlink(true);
      window.setTimeout(() => setBlink(false), 160);
    }, 3400);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (!isSpeaking) {
      setTalkPhase(0);
      return;
    }
    const id = window.setInterval(() => {
      setTalkPhase((p) => (p + 1) % 3);
    }, 150);
    return () => window.clearInterval(id);
  }, [isSpeaking]);

  const gradient =
    BG_BY_EMOTION[isSleeping ? "sleepy" : isListening ? "listening" : emotion] || BG_BY_EMOTION.happy;

  return (
    <div
      style={{ width: size, height: size }}
      className={`relative flex items-center justify-center rounded-3xl bg-gradient-to-br ${gradient} p-3 shadow-inner transition-all duration-500 ${className}`}
    >
      {/* Ambient pulsing ring when listening or speaking */}
      {(isListening || isSpeaking) && (
        <span className="pointer-events-none absolute inset-0 animate-ping rounded-3xl bg-white/15" />
      )}

      <svg viewBox="0 0 200 200" className="h-full w-full drop-shadow">
        {/* Screen bezel */}
        <rect x="14" y="14" width="172" height="172" rx="38" fill="#0F172A" fillOpacity="0.88" />

        {/* Blush cheeks */}
        <ellipse cx="52" cy="118" rx="14" ry="8" fill="#FB7185" fillOpacity={emotion === "loving" ? "0.65" : "0.35"} />
        <ellipse cx="148" cy="118" rx="14" ry="8" fill="#FB7185" fillOpacity={emotion === "loving" ? "0.65" : "0.35"} />

        {/* Eyes */}
        {isSleeping ? (
          <>
            <path d="M52 92 Q68 104 84 92" stroke="#94A3B8" strokeWidth="6" strokeLinecap="round" fill="none" />
            <path d="M116 92 Q132 104 148 92" stroke="#94A3B8" strokeWidth="6" strokeLinecap="round" fill="none" />
            <text x="146" y="58" fill="#CBD5E1" fontSize="18" fontWeight="bold">
              Zzz
            </text>
          </>
        ) : blink ? (
          <>
            <line x1="54" y1="90" x2="84" y2="90" stroke="#38BDF8" strokeWidth="6" strokeLinecap="round" />
            <line x1="116" y1="90" x2="146" y2="90" stroke="#38BDF8" strokeWidth="6" strokeLinecap="round" />
          </>
        ) : emotion === "loving" ? (
          <>
            <path d="M56 96 Q68 78 80 96" stroke="#F472B6" strokeWidth="7" strokeLinecap="round" fill="none" />
            <path d="M120 96 Q132 78 144 96" stroke="#F472B6" strokeWidth="7" strokeLinecap="round" fill="none" />
          </>
        ) : (
          <>
            <rect
              x="54"
              y={isThinking ? 76 : 74}
              width="28"
              height={isListening ? 36 : 32}
              rx="14"
              fill={isListening ? "#34D399" : "#38BDF8"}
            />
            <circle cx="64" cy="84" r="5" fill="#FFFFFF" />
            <rect
              x="118"
              y={isThinking ? 72 : 74}
              width="28"
              height={isListening ? 36 : 32}
              rx="14"
              fill={isListening ? "#34D399" : "#38BDF8"}
            />
            <circle cx="128" cy="84" r="5" fill="#FFFFFF" />
          </>
        )}

        {/* Mouth */}
        {isSleeping ? (
          <circle cx="100" cy="132" r="6" fill="#94A3B8" />
        ) : isSpeaking ? (
          <ellipse
            cx="100"
            cy="134"
            rx={talkPhase === 1 ? 18 : 13}
            ry={talkPhase === 2 ? 13 : talkPhase === 1 ? 9 : 6}
            fill="#38BDF8"
          />
        ) : isListening ? (
          <ellipse cx="100" cy="134" rx="10" ry="10" fill="#34D399" />
        ) : emotion === "sad" ? (
          <path d="M80 142 Q100 128 120 142" stroke="#93C5FD" strokeWidth="6" strokeLinecap="round" fill="none" />
        ) : (
          <path d="M76 128 Q100 150 124 128" stroke="#38BDF8" strokeWidth="6" strokeLinecap="round" fill="none" />
        )}
      </svg>
    </div>
  );
}
