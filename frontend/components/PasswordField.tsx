"use client";

import { useId, useState, type InputHTMLAttributes } from "react";
import { cn } from "@/lib/utils";
import {
  STRENGTH_COLORS,
  STRENGTH_SEGMENTS,
  checkRequirements,
  passwordStrength,
} from "@/lib/passwordStrength";

const MET = "#30A46C";
const UNMET = "#E5484D";

type Tone = "light" | "dark";

interface PasswordFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "value" | "onChange" | "className"> {
  value: string;
  onChange: (value: string) => void;
  /** Classes for the input itself (border, height, colours). */
  inputClassName?: string;
  /** Classes for the outer wrapper (width, grid placement). */
  className?: string;
  /** New-password fields show the strength meter and requirement checklist. */
  showStrength?: boolean;
  tone?: Tone;
  /** Smaller button text for compact inputs. */
  compact?: boolean;
}

/** Password input with a Show/Hide toggle and, for new passwords, a strength meter and checklist. */
export function PasswordField({
  value,
  onChange,
  inputClassName,
  className,
  showStrength = false,
  tone = "light",
  compact = false,
  id,
  ...rest
}: PasswordFieldProps) {
  const [visible, setVisible] = useState(false);
  const autoId = useId();
  const inputId = id ?? `pw-${autoId}`;
  const helpId = `${inputId}-help`;

  return (
    <div className={className}>
      <div className="relative">
        <input
          {...rest}
          id={inputId}
          type={visible ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-describedby={showStrength ? helpId : rest["aria-describedby"]}
          className={cn(inputClassName, "w-full", compact ? "pr-12" : "pr-16")}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          // Mouse clicks keep focus (and the caret) in the input.
          onMouseDown={(e) => e.preventDefault()}
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
          aria-controls={inputId}
          className={cn(
            "absolute right-1.5 top-1/2 -translate-y-1/2 rounded px-1.5 py-0.5 font-semibold focus:outline-none focus-visible:ring-2",
            compact ? "text-[11px]" : "text-xs",
            tone === "dark"
              ? "text-white/60 hover:text-white focus-visible:ring-[var(--brand-light)]"
              : "text-gray-500 hover:text-gray-800 focus-visible:ring-[var(--brand)]",
          )}
        >
          {visible ? "Hide" : "Show"}
        </button>
      </div>
      {showStrength && <PasswordStrength id={helpId} password={value} tone={tone} />}
    </div>
  );
}

function CheckBoxIcon({ met, color }: { met: boolean; color: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" width="14" height="14" className="shrink-0">
      <rect x="1.5" y="1.5" width="13" height="13" rx="2.5" fill="none" stroke={color} strokeWidth="1.5" />
      {met && (
        <path d="M4.5 8.2l2.3 2.3 4.7-4.9" fill="none" stroke={color} strokeWidth="1.8"
              strokeLinecap="round" strokeLinejoin="round" />
      )}
    </svg>
  );
}

/** Four-segment strength meter followed by the requirement checklist. */
export function PasswordStrength({ password, id, tone = "light" }: { password: string; id?: string; tone?: Tone }) {
  const level = passwordStrength(password);
  const filled = STRENGTH_SEGMENTS[level];
  const color = STRENGTH_COLORS[level];
  const requirements = checkRequirements(password);
  const empty = tone === "dark" ? "rgba(255,255,255,0.15)" : "#E5E7EB";

  return (
    <div id={id} className="mt-2 space-y-1.5 text-left">
      <div className="flex gap-1" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <span key={i} className="h-1 flex-1 rounded-full"
                style={{ backgroundColor: i < filled ? color : empty }} />
        ))}
      </div>
      <p aria-live="polite" className={cn("text-xs", tone === "dark" ? "text-white/70" : "text-gray-600")}>
        Password strength: <span className="font-semibold">{level}</span>
      </p>
      <ul role="list" className="space-y-1">
        {requirements.map((r) => {
          const c = r.met ? MET : UNMET;
          return (
            <li role="listitem" key={r.id} className="flex items-center gap-1.5 text-xs" style={{ color: c }}>
              <CheckBoxIcon met={r.met} color={c} />
              <span>{r.label}</span>
              <span className="sr-only">{r.met ? "(met)" : "(not met)"}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Green/red row under a repeat-password field once something is typed. */
export function PasswordMatch({ password, repeat }: { password: string; repeat: string }) {
  if (!repeat) return null;
  const match = password === repeat;
  const c = match ? MET : UNMET;
  return (
    <p aria-live="polite" className="mt-1.5 flex items-center gap-1.5 text-xs" style={{ color: c }}>
      <CheckBoxIcon met={match} color={c} />
      {match ? "Passwords match" : "Passwords do not match"}
    </p>
  );
}
