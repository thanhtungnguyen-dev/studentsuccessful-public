import { describe, expect, it } from "vitest";
import { contentSecurityPolicy, localBackendOrigin } from "./next.config";

describe("Content-Security-Policy", () => {
  it("permits eval required by Next.js development tooling only in development", () => {
    expect(contentSecurityPolicy("development")).toContain("script-src 'self' 'unsafe-inline' 'unsafe-eval'");
  });

  it("does not permit eval in production", () => {
    const policy = contentSecurityPolicy("production");

    expect(policy).toContain("script-src 'self' 'unsafe-inline'");
    expect(policy).not.toContain("'unsafe-eval'");
  });
});


describe("Public portfolio backend isolation", () => {
  it("allows a loopback HTTP origin only", () => {
    expect(localBackendOrigin("http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000");
    expect(localBackendOrigin("http://localhost:8000/")).toBe("http://localhost:8000");
    expect(localBackendOrigin("http://[::1]:8000")).toBe("http://[::1]:8000");
  });
  it.each(["https://example.invalid", "http://example.invalid", "http://127.0.0.1@evil.example", "http://localhost:8000/api", "http://localhost:8000/?x=1", "http://user:pass@localhost:8000"])("rejects %s", (url) => {
    expect(() => localBackendOrigin(url)).toThrow();
  });
});
