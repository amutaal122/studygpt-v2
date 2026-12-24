import { beforeEach, describe, expect, it } from "vitest";
import { rememberAfterLogin, takeAfterLogin } from "./afterLogin";

describe("after-login redirect", () => {
  beforeEach(() => sessionStorage.clear());

  it("returns a remembered share page once", () => {
    rememberAfterLogin("/s/abc_DEF-123");
    expect(takeAfterLogin()).toBe("/s/abc_DEF-123");
    expect(takeAfterLogin()).toBe("/");
  });

  it("never redirects off-site or to other paths", () => {
    for (const p of ["//evil.example", "https://evil.example/s/x", "/settings", "/s/a/../../x", "/s/"]) {
      rememberAfterLogin(p);
      expect(takeAfterLogin()).toBe("/");
    }
    sessionStorage.setItem("studygpt.afterLogin", "//evil.example"); // tampered storage
    expect(takeAfterLogin()).toBe("/");
  });
});
