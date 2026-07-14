import { expect, test } from "vitest";
import { defaultScopeFor } from "./scope";

test("national_manager defaults to national", () => {
  expect(defaultScopeFor({ role: "national_manager", region: null })).toBe("national");
});

test("executive defaults to national", () => {
  expect(defaultScopeFor({ role: "executive", region: null })).toBe("national");
});

test("regional_manager defaults to region:<their region>", () => {
  expect(defaultScopeFor({ role: "regional_manager", region: "צפון" })).toBe("region:צפון");
});

test("regional_manager with a null region falls back to national", () => {
  expect(defaultScopeFor({ role: "regional_manager", region: null })).toBe("national");
});

test("technician defaults to mywork", () => {
  expect(defaultScopeFor({ role: "technician", region: null })).toBe("mywork");
});
