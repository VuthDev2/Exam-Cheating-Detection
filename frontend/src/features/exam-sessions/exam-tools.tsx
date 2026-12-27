"use client";

import { useEffect, useRef, useState } from "react";
import { Calculator, Clock3, Eraser, PenLine, RotateCcw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Live countdown timer computed against the server-enforced deadline.
 */
export function ExamCountdownTimer({ deadline }: { deadline: string }) {
  const targetMs = new Date(deadline).getTime();
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (Number.isNaN(targetMs)) return;
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, [targetMs]);

  if (Number.isNaN(targetMs)) return null;

  const remainingSec = Math.max(0, Math.floor((targetMs - nowMs) / 1000));
  const hours = Math.floor(remainingSec / 3600);
  const minutes = Math.floor((remainingSec % 3600) / 60);
  const seconds = remainingSec % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  const formatted =
    hours > 0
      ? `${pad(hours)}:${pad(minutes)}:${pad(seconds)}`
      : `${pad(minutes)}:${pad(seconds)}`;

  const urgent = remainingSec <= 60;
  const warning = !urgent && remainingSec <= 300;

  return (
    <div
      role="timer"
      aria-live="off"
      className={cn(
        "inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm font-semibold tabular-nums",
        urgent
          ? "border-danger/40 bg-danger/10 text-danger"
          : warning
            ? "border-warning/40 bg-warning/10 text-warning"
            : "border-border bg-background text-foreground"
      )}
    >
      <Clock3 className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{remainingSec === 0 ? "Time expired" : `${formatted} left`}</span>
    </div>
  );
}

/**
 * Safe recursive-descent arithmetic evaluator for the built-in calculator.
 * Supports +, -, *, /, parentheses, decimals, and unary minus without eval().
 */
function evaluateMathExpression(expr: string): number {
  const tokens: string[] = [];
  let i = 0;
  const clean = expr.replace(/\s+/g, "");
  while (i < clean.length) {
    const ch = clean[i];
    if ("+-*/()".includes(ch)) {
      tokens.push(ch);
      i += 1;
    } else if (/[0-9.]/.test(ch)) {
      let num = "";
      while (i < clean.length && /[0-9.]/.test(clean[i])) {
        num += clean[i];
        i += 1;
      }
      tokens.push(num);
    } else {
      throw new Error("Invalid character");
    }
  }

  let pos = 0;
  function parseExpr(): number {
    let val = parseTerm();
    while (pos < tokens.length && (tokens[pos] === "+" || tokens[pos] === "-")) {
      const op = tokens[pos++];
      const right = parseTerm();
      val = op === "+" ? val + right : val - right;
    }
    return val;
  }

  function parseTerm(): number {
    let val = parseFactor();
    while (pos < tokens.length && (tokens[pos] === "*" || tokens[pos] === "/")) {
      const op = tokens[pos++];
      const right = parseFactor();
      if (op === "/") {
        if (right === 0) throw new Error("Division by zero");
        val /= right;
      } else {
        val *= right;
      }
    }
    return val;
  }

  function parseFactor(): number {
    if (tokens[pos] === "-") {
      pos += 1;
      return -parseFactor();
    }
    if (tokens[pos] === "(") {
      pos += 1;
      const val = parseExpr();
      if (tokens[pos] !== ")") throw new Error("Unmatched parenthesis");
      pos += 1;
      return val;
    }
    const tok = tokens[pos++];
    if (!tok) throw new Error("Unexpected end");
    const num = Number(tok);
    if (!Number.isFinite(num)) throw new Error("Invalid number");
    return num;
  }

  const result = parseExpr();
  if (pos !== tokens.length || !Number.isFinite(result)) {
    throw new Error("Invalid expression");
  }
  return Math.round(result * 1e10) / 1e10;
}

export function ExamCalculatorPanel({ onClose }: { onClose: () => void }) {
  const [display, setDisplay] = useState("0");
  const [error, setError] = useState<string | null>(null);

  const append = (val: string) => {
    setError(null);
    setDisplay((prev) => (prev === "0" && !".+-*/)".includes(val) ? val : prev + val));
  };

  const applyUnary = (fn: (n: number) => number) => {
    setError(null);
    try {
      const current = evaluateMathExpression(display);
      const next = fn(current);
      if (!Number.isFinite(next)) throw new Error("Math error");
      setDisplay(String(Math.round(next * 1e10) / 1e10));
    } catch {
      setError("Error");
    }
  };

  const calculate = () => {
    setError(null);
    try {
      const result = evaluateMathExpression(display);
      setDisplay(String(result));
    } catch {
      setError("Invalid expression");
    }
  };

  const keys = [
    ["(", ")", "C", "⌫"],
    ["7", "8", "9", "/"],
    ["4", "5", "6", "*"],
    ["1", "2", "3", "-"],
    ["0", ".", "=", "+"],
  ];

  return (
    <div
      role="region"
      aria-label="Exam calculator"
      className="w-full max-w-xs rounded-xl border border-border bg-surface p-4 shadow-pop"
    >
      <div className="flex items-center justify-between gap-2 pb-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Calculator className="h-4 w-4 text-primary" aria-hidden="true" />
          Calculator
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close calculator"
          className="rounded-md p-1 text-secondary hover:bg-accent hover:text-foreground"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      <div className="mb-3 rounded-lg border border-border bg-background px-3 py-2 text-right">
        <p className="truncate font-mono text-lg font-semibold text-foreground">
          {display}
        </p>
        {error && <p className="text-[11px] text-danger">{error}</p>}
      </div>
      <div className="mb-2 grid grid-cols-4 gap-1.5">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => applyUnary((n) => Math.sqrt(n))}
        >
          √x
        </Button>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => applyUnary((n) => n * n)}
        >
          x²
        </Button>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => applyUnary((n) => n / 100)}
        >
          %
        </Button>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => append(String(Math.round(Math.PI * 1e6) / 1e6))}
        >
          π
        </Button>
      </div>
      <div className="grid grid-cols-4 gap-1.5">
        {keys.flat().map((key) => {
          if (key === "C") {
            return (
              <Button
                key={key}
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setError(null);
                  setDisplay("0");
                }}
              >
                C
              </Button>
            );
          }
          if (key === "⌫") {
            return (
              <Button
                key={key}
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setError(null);
                  setDisplay((prev) => (prev.length <= 1 ? "0" : prev.slice(0, -1)));
                }}
              >
                ⌫
              </Button>
            );
          }
          if (key === "=") {
            return (
              <Button
                key={key}
                type="button"
                variant="primary"
                size="sm"
                onClick={calculate}
              >
                =
              </Button>
            );
          }
          return (
            <Button
              key={key}
              type="button"
              variant={"+-*/".includes(key) ? "secondary" : "ghost"}
              size="sm"
              className="border border-border/60 font-mono"
              onClick={() => append(key)}
            >
              {key}
            </Button>
          );
        })}
      </div>
    </div>
  );
}

export function ExamScratchpadPanel({
  storageKey,
  onClose,
}: {
  storageKey: string;
  onClose: () => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drawingRef = useRef(false);
  const [eraser, setEraser] = useState(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    try {
      const saved = window.localStorage.getItem(storageKey);
      if (saved) {
        const img = new Image();
        img.onload = () => {
          ctx.drawImage(img, 0, 0);
        };
        img.src = saved;
      }
    } catch {
      // Ignore storage errors.
    }
  }, [storageKey]);

  const persistCanvas = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    try {
      window.localStorage.setItem(storageKey, canvas.toDataURL("image/png"));
    } catch {
      // Ignore storage quota errors.
    }
  };

  const getPoint = (event: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current!;
    const rect = canvas.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) / rect.width) * canvas.width,
      y: ((event.clientY - rect.top) / rect.height) * canvas.height,
    };
  };

  const handlePointerDown = (event: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    drawingRef.current = true;
    const { x, y } = getPoint(event);
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = eraser ? "#ffffff" : "#0f172a";
    ctx.lineWidth = eraser ? 16 : 2.5;
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawingRef.current) return;
    const ctx = canvasRef.current?.getContext("2d");
    if (!ctx) return;
    const { x, y } = getPoint(event);
    ctx.lineTo(x, y);
    ctx.stroke();
  };

  const handlePointerUp = () => {
    if (!drawingRef.current) return;
    drawingRef.current = false;
    persistCanvas();
  };

  const clearCanvas = () => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    try {
      window.localStorage.removeItem(storageKey);
    } catch {
      // Ignore.
    }
  };

  return (
    <div
      role="region"
      aria-label="Exam scratchpad"
      className="w-full rounded-xl border border-border bg-surface p-4 shadow-pop"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <PenLine className="h-4 w-4 text-primary" aria-hidden="true" />
          Scratchpad
          <span className="text-xs font-normal text-secondary">
            (Saved locally for your rough work)
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            variant={!eraser ? "primary" : "secondary"}
            size="sm"
            onClick={() => setEraser(false)}
          >
            <PenLine className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            Draw
          </Button>
          <Button
            type="button"
            variant={eraser ? "primary" : "secondary"}
            size="sm"
            onClick={() => setEraser(true)}
          >
            <Eraser className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            Erase
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={clearCanvas}>
            <RotateCcw className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            Clear
          </Button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close scratchpad"
            className="rounded-md p-1 text-secondary hover:bg-accent hover:text-foreground"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>
      <canvas
        ref={canvasRef}
        width={720}
        height={260}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={handlePointerUp}
        className="h-52 w-full touch-none rounded-lg border border-border bg-white cursor-crosshair"
      />
    </div>
  );
}
