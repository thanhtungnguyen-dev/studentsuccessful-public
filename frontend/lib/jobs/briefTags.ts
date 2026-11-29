/**
 * Short, scannable facts for a job card: pay, term, duration, hours, type and mode.
 * Pay, term and duration are read from the posting text only when written there;
 * nothing is guessed.
 */

export type BriefTag = { kind: "pay" | "term" | "duration" | "hours" | "type" | "mode" | "role"; label: string };

const NUM = String.raw`\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?`;
const PAY_RE = new RegExp(
  String.raw`\$\s?(${NUM})\s*(k)?(?:\s*(?:-|–|—|to)\s*\$?\s?(${NUM})\s*(k)?)?\s*(?:CAD|USD)?\s*` +
  String.raw`(\/\s*(?:hr|hour)|per\s+hour|an\s+hour|hourly|\/\s*(?:yr|year)|per\s+year|a\s+year|annual(?:ly)?|yearly)?`,
  "i",
);
const TERM_RE = /\b(Winter|Spring|Summer|Fall|Autumn|January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})\b/i;
const DURATION_RE = /\b(\d{1,2})(?:\s*(?:-|–|to|or)\s*(\d{1,2}))?[\s-]*months?\b/i;

function money(value: string, k?: string): number {
  const n = Number(value.replace(/,/g, ""));
  return k ? n * 1000 : n;
}

function formatMoney(n: number): string {
  return n >= 1000 ? `$${Math.round(n / 1000)}k` : `$${Number.isInteger(n) ? n : n.toFixed(2)}`;
}

const PAY_CONTEXT_RE = /(salary|pay|wage|compensation|hourly|stipend|rate|range)/i;

export function payTag(text: string): string | null {
  const re = new RegExp(PAY_RE.source, "gi");
  for (let m = re.exec(text); m; m = re.exec(text)) {
    const low = money(m[1], m[2]);
    const high = m[3] ? money(m[3], m[4] ?? m[2]) : null;
    if (!Number.isFinite(low) || low <= 0) continue;
    const unit = m[5] ?? "";
    const before = text.slice(Math.max(0, m.index - 60), m.index);
    // Without a unit after the amount, the words just before it must say it is pay.
    if (!unit && !PAY_CONTEXT_RE.test(before)) continue;
    const hourly = /h(?:ou)?r/i.test(unit) || (!unit && (/hour/i.test(before) || low < 200));
    const yearly = /y(?:ea)?r|annual/i.test(unit) || (!unit && (/annual|year/i.test(before) || low >= 10000));
    if (!hourly && !yearly) continue; // an amount that is neither hourly nor yearly is not pay
    const range = high && high > low ? `${formatMoney(low)}–${formatMoney(high)}` : formatMoney(low);
    return `${range}${hourly ? "/hr" : "/yr"}`;
  }
  return null;
}

export function termTag(...texts: Array<string | null | undefined>): string | null {
  for (const text of texts) {
    const m = text ? TERM_RE.exec(text) : null;
    if (m) return `${m[1][0].toUpperCase()}${m[1].slice(1).toLowerCase()} ${m[2]}`;
  }
  return null;
}

export function durationTag(text: string): string | null {
  const m = DURATION_RE.exec(text);
  if (!m) return null;
  const a = Number(m[1]);
  const b = m[2] ? Number(m[2]) : null;
  if (a < 1 || a > 24 || (b !== null && (b < 1 || b > 24))) return null;
  return b && b !== a ? `${a}–${b} mo` : `${a} mo`;
}

function choice(value: string | null | undefined): string | null {
  if (!value) return null;
  const map: Record<string, string> = {
    INTERNSHIP: "Internship", CO_OP: "Co-op", NEW_GRAD: "New grad", FULL_TIME: "Full-time",
    PART_TIME: "Part-time", CONTRACT: "Contract", REMOTE: "Remote", HYBRID: "Hybrid", ON_SITE: "On-site", ONSITE: "On-site",
  };
  return map[value.toUpperCase()] ?? null;
}

export function briefTags(job: {
  title: string;
  description?: string | null;
  employment_type?: string | null;
  hours_type?: string | null;
  work_mode?: string | null;
  role_name?: string | null;
}): BriefTag[] {
  const text = job.description ?? "";
  const tags: BriefTag[] = [];
  const push = (kind: BriefTag["kind"], label: string | null) => { if (label) tags.push({ kind, label }); };
  push("pay", payTag(text));
  push("term", termTag(job.title, text));
  push("duration", durationTag(`${job.title} ${text}`));
  push("type", choice(job.employment_type));
  push("hours", job.hours_type === "PART_TIME" ? "Part-time" : null);
  push("mode", choice(job.work_mode));
  push("role", job.role_name && job.role_name !== "Unspecified" ? job.role_name : null);
  return tags;
}
