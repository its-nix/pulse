import { expect, test } from "vitest";
import { relativeTimeHe } from "./time";

const NOW = new Date("2026-07-10T12:00:00Z");

test("under a minute reads 'עכשיו'", () => {
  expect(relativeTimeHe("2026-07-10T11:59:30Z", NOW)).toBe("עכשיו");
});

test("minutes bucket", () => {
  expect(relativeTimeHe("2026-07-10T11:55:00Z", NOW)).toBe("לפני 5 דק׳");
});

test("hours bucket", () => {
  expect(relativeTimeHe("2026-07-10T09:00:00Z", NOW)).toBe("לפני 3 שע׳");
});

test("days bucket", () => {
  expect(relativeTimeHe("2026-07-08T12:00:00Z", NOW)).toBe("לפני 2 ימים");
});

test("a timestamp fractionally in the future (clock skew) clamps to 'עכשיו' instead of going negative", () => {
  expect(relativeTimeHe("2026-07-10T12:00:05Z", NOW)).toBe("עכשיו");
});
