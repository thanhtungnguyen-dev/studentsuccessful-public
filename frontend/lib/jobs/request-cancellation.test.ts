import { afterEach, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";

afterEach(() => vi.unstubAllGlobals());

it.each(["list", "detail"] as const)("cancels an obsolete %s read without retrying it", async (kind) => {
  const controller = new AbortController();
  const fetcher = vi.fn((_url: string, options: RequestInit) => new Promise<Response>((_resolve, reject) => {
    options.signal?.addEventListener("abort", () => reject(options.signal?.reason));
  }));
  vi.stubGlobal("fetch", fetcher);
  const client = new ApiClient();
  const pending = kind === "list"
    ? client.listJobs({ keyword: "software" }, controller.signal)
    : client.getJob("job-1", controller.signal);
  controller.abort();
  await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  expect(fetcher).toHaveBeenCalledOnce();
});

it("keeps a genuine network failure distinct from user cancellation", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network fixture")));
  await expect(new ApiClient().listJobs()).rejects.toMatchObject({
    status: 0,
    message: "Unable to reach StudentSuccessful. Please try again.",
  });
});
