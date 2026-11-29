import { describe, expect, it } from "vitest";
import { groupFor, groupQueue } from "./groups";

describe("automation queue groups", () => {
  it("puts each status where the owner acts on it", () => {
    expect(groupFor({ status: "AWAITING_APPROVAL", mode: "DRY_RUN" })).toBe("approve");
    expect(groupFor({ status: "NEEDS_HUMAN", mode: "ASSISTED" })).toBe("finish"); // CAPTCHA
    expect(groupFor({ status: "NEEDS_HUMAN", mode: "PREPARE_ONLY" })).toBe("apply"); // not allowlisted
    expect(groupFor({ status: "READY_TO_APPLY", mode: "DRY_RUN" })).toBe("working");
    expect(groupFor({ status: "SUBMITTED_CONFIRMED", mode: "AUTO_SUBMIT_APPROVED" })).toBe("done");
    expect(groupFor({ status: "SUBMISSION_UNVERIFIED", mode: "AUTO_SUBMIT_APPROVED" })).toBe("finish");
  });

  it("keeps every item, most urgent group first, and hides empty groups", () => {
    const items = [
      { id: 1, status: "READY_TO_APPLY", mode: "DRY_RUN" },
      { id: 2, status: "AWAITING_APPROVAL", mode: "DRY_RUN" },
      { id: 3, status: "NEEDS_HUMAN", mode: "PREPARE_ONLY" },
    ];
    const groups = groupQueue(items);
    expect(groups.map((g) => g.key)).toEqual(["approve", "apply", "working"]);
    expect(groups.flatMap((g) => g.items).length).toBe(items.length);
  });
});
