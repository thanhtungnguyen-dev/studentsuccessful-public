/**
 * Groups queued applications by what the owner has to do next, most urgent first.
 * Every status lands in exactly one group, so nothing disappears from the page.
 */

export type QueueGroupKey = "approve" | "finish" | "apply" | "working" | "done";

export type QueueGroup<T> = { key: QueueGroupKey; title: string; hint: string; items: T[] };

const META: Record<QueueGroupKey, { title: string; hint: string }> = {
  approve: { title: "Ready for your approval", hint: "The form is filled. Check the answers, then approve to send." },
  finish: { title: "Finish in your browser", hint: "A CAPTCHA, sign-in or unanswered question needs you. Open the form, finish it and click Submit." },
  apply: { title: "Apply yourself", hint: "This site is not automated. Your tailored resume and cover letter are ready to download." },
  working: { title: "In progress", hint: "Your computer is filling these forms. Nothing is sent without you." },
  done: { title: "Done", hint: "Sent, confirmed or removed from the queue." },
};

export const GROUP_ORDER: QueueGroupKey[] = ["approve", "finish", "apply", "working", "done"];

export function groupFor(job: { status: string; mode: string }): QueueGroupKey {
  if (job.status === "AWAITING_APPROVAL") return "approve";
  if (["SUBMITTED_CONFIRMED", "SKIPPED"].includes(job.status)) return "done";
  if (job.mode === "PREPARE_ONLY") return "apply";
  if (["NEEDS_HUMAN", "SUBMISSION_UNVERIFIED", "FAILED"].includes(job.status)) return "finish";
  return "working";
}

export function groupQueue<T extends { status: string; mode: string }>(items: T[]): QueueGroup<T>[] {
  const buckets = new Map<QueueGroupKey, T[]>(GROUP_ORDER.map((key) => [key, []]));
  for (const item of items) buckets.get(groupFor(item))!.push(item);
  return GROUP_ORDER.map((key) => ({ key, ...META[key], items: buckets.get(key)! })).filter((group) => group.items.length);
}
