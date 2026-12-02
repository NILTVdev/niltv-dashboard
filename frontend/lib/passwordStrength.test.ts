import { describe, it, expect } from "vitest";
import {
  MIN_PASSWORD,
  PASSWORD_REQUIREMENTS,
  STRENGTH_SEGMENTS,
  checkRequirements,
  passwordStrength,
} from "./passwordStrength";

describe("checkRequirements", () => {
  it("lists only the rule the backend enforces", () => {
    expect(MIN_PASSWORD).toBe(10);
    expect(PASSWORD_REQUIREMENTS.map((r) => r.label)).toEqual(["At least 10 characters"]);
  });

  it("marks the length rule met at exactly 10 characters", () => {
    expect(checkRequirements("")[0].met).toBe(false);
    expect(checkRequirements("a".repeat(9))[0].met).toBe(false);
    expect(checkRequirements("a".repeat(10))[0].met).toBe(true);
  });
});

describe("passwordStrength", () => {
  it("is Poor when empty or too short", () => {
    expect(passwordStrength("")).toBe("Poor");
    expect(passwordStrength("Ab1!Ab1!")).toBe("Poor");
    expect(passwordStrength("a".repeat(9))).toBe("Poor");
  });

  it("is Good when the rule is met with fewer than two extras", () => {
    expect(passwordStrength("abcdefghij")).toBe("Good");
    expect(passwordStrength("abcdefghijkl")).toBe("Good"); // 12+ only
    expect(passwordStrength("abcdefgh!j")).toBe("Good"); // symbol only
    expect(passwordStrength("Abcdefgh1j")).toBe("Good"); // mixed case + digit only
  });

  it("is Strong with two or more extras", () => {
    expect(passwordStrength("abcdefghijk!")).toBe("Strong"); // 12+ and symbol
    expect(passwordStrength("abcdefghijklmnop")).toBe("Strong"); // 12+ and 16+
    expect(passwordStrength("Abcdefgh1!")).toBe("Strong"); // symbol and mixed
  });

  it("maps each level to its segment count", () => {
    expect(STRENGTH_SEGMENTS).toEqual({ Poor: 1, Fair: 2, Good: 3, Strong: 4 });
  });
});
