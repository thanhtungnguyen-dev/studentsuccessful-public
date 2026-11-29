import { afterEach, expect, it, vi } from "vitest";

import { jsonRequest } from "./request";
import { ApiError } from "./errors";

afterEach(() => vi.unstubAllGlobals());

it("cancels obsolete reads and never converts cancellation into a network error", async () => {
  const controller = new AbortController();
  const fetcher = vi.fn((_url, options) => new Promise((_, reject) => {
    options.signal.addEventListener("abort", () => reject(options.signal.reason));
  }));
  vi.stubGlobal("fetch", fetcher);
  const pending = jsonRequest("/api/v1/platform/readiness", { signal: controller.signal });
  controller.abort();
  await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  expect(fetcher).toHaveBeenCalledOnce();
});

it("preserves a version conflict without replaying a mutation", async () => {
  vi.stubGlobal("document", { cookie: "ss_csrf=fixture" });
  const fetcher = vi.fn().mockResolvedValue(new Response("{}", { status: 409 }));
  vi.stubGlobal("fetch", fetcher);
  await expect(jsonRequest("/api/v1/platform/settings", {
    method: "PATCH", payload: { expected_version: 2, paused: true },
  })).rejects.toMatchObject({ status: 409 });
  expect(fetcher).toHaveBeenCalledOnce();
  const options = fetcher.mock.calls[0][1];
  expect(options.headers["X-CSRF-Token"]).toBe("fixture");
  expect(JSON.parse(options.body).expected_version).toBe(2);
});

it("does not expose server exception text or send a mutation without CSRF", async () => {
  vi.stubGlobal("document", { cookie: "" });
  const fetcher = vi.fn().mockResolvedValue(new Response("private server detail", { status: 500 }));
  vi.stubGlobal("fetch", fetcher);
  await expect(jsonRequest("/api/v1/platform/settings", { method: "PATCH" })).rejects.toBeInstanceOf(ApiError);
  expect(fetcher).not.toHaveBeenCalled();
  await expect(jsonRequest("/api/v1/platform/readiness")).rejects.toMatchObject({ message: "This request could not be completed. Please try again." });
});
