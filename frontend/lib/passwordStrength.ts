// Password rule and strength scoring for new-password fields.
// The checklist lists only what the backend enforces (backend/accounts.py MIN_PASSWORD).

export const MIN_PASSWORD = 10;

export interface PasswordRequirement {
  id: string;
  label: string;
  test: (pw: string) => boolean;
}

export const PASSWORD_REQUIREMENTS: PasswordRequirement[] = [
  { id: "length", label: `At least ${MIN_PASSWORD} characters`, test: (pw) => pw.length >= MIN_PASSWORD },
];

export type StrengthLevel = "Poor" | "Fair" | "Good" | "Strong";

export const STRENGTH_COLORS: Record<StrengthLevel, string> = {
  Poor: "#E5484D",
  Fair: "#F2994A",
  Good: "#E2C044",
  Strong: "#30A46C",
};

export const STRENGTH_SEGMENTS: Record<StrengthLevel, number> = { Poor: 1, Fair: 2, Good: 3, Strong: 4 };

export interface RequirementResult {
  id: string;
  label: string;
  met: boolean;
}

export function checkRequirements(pw: string): RequirementResult[] {
  return PASSWORD_REQUIREMENTS.map((r) => ({ id: r.id, label: r.label, met: r.test(pw) }));
}

export function passwordStrength(pw: string): StrengthLevel {
  if (!pw) return "Poor";
  const results = checkRequirements(pw);
  const met = results.filter((r) => r.met).length;
  if (met <= results.length / 2) return "Poor";
  if (met < results.length) return "Fair";
  const extras =
    Number(pw.length >= 12) +
    Number(/[^A-Za-z0-9]/.test(pw)) +
    Number(pw.length >= 16) +
    Number(/[A-Z]/.test(pw) && /[a-z]/.test(pw) && /[0-9]/.test(pw));
  return extras >= 2 ? "Strong" : "Good";
}
