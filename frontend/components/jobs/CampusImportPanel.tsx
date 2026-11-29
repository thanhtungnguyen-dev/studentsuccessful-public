"use client";

import { useEffect, useRef, useState } from "react";

import { ApiError } from "../../lib/api/errors";
import { jsonRequest } from "../../lib/api/request";

type CampusFormat = "CSV" | "TSV" | "HTML" | "JSON";
type CampusRow = {
  id: string;
  portal_id: string;
  title: string;
  company: string;
  term?: string;
  deadline?: string;
  deadline_timezone?: string;
  duration?: string;
  location?: string;
  description?: string;
  qualifications?: string;
  application_instructions?: string;
  eligibility?: string;
  verification: string;
  canonical_job_id?: string | null;
};
type CampusList = { items: CampusRow[] };
type CampusBatch = { results: { status: string; candidate_id: string | null }[] };
type Submission = { request_key: string; format: CampusFormat; content: string };

const IMPORTS = "/api/v1/platform/campus/imports";
const LIMIT_BYTES = 256 * 1024;
const LIMIT_CHARS = 200000;
const PAGE_SIZE = 20;

function detectFormat(name: string): CampusFormat | null {
  const suffix = name.toLowerCase().split(".").pop();
  if (suffix === "csv") return "CSV";
  if (suffix === "tsv") return "TSV";
  if (suffix === "html" || suffix === "htm") return "HTML";
  if (suffix === "json") return "JSON";
  return null;
}

function validateSize(value: string) {
  if (value.length > LIMIT_CHARS || new TextEncoder().encode(value).length > LIMIT_BYTES) {
    throw new Error("Export is too large. Split it into smaller batches of at most 100 postings.");
  }
}

/** Campus data stays within the mounted account; closing the panel cancels its read. */
export function CampusImportPanel() {
  const [format, setFormat] = useState<CampusFormat>("CSV");
  const [content, setContent] = useState("");
  const [items, setItems] = useState<CampusRow[]>([]);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [readingFile, setReadingFile] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [listAttempt, setListAttempt] = useState(0);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [listError, setListError] = useState("");
  const mounted = useRef(false);
  const fileVersion = useRef(0);
  const inFlight = useRef(false);
  const submission = useRef<Submission | null>(null);
  const mutationController = useRef<AbortController | null>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      fileVersion.current += 1;
      mutationController.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setListLoading(true);
    setListError("");
    void jsonRequest<CampusList>(
      IMPORTS + "?limit=" + PAGE_SIZE + "&offset=" + page * PAGE_SIZE,
      { signal: controller.signal },
    )
      .then((value) => {
        if (controller.signal.aborted) return;
        setItems(value.items);
        setHasMore(value.items.length === PAGE_SIZE);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setListError("Unable to load your private campus imports. Retry the list.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setListLoading(false);
      });
    return () => controller.abort();
  }, [listAttempt, open, page]);

  async function importExport() {
    if (!content.trim() || inFlight.current || readingFile) return;
    try {
      validateSize(content);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Export is too large.");
      return;
    }
    // A failed/timeout response does not prove that the server rolled back.
    // Reuse the key until this exact submission is acknowledged or edited.
    if (submission.current?.format !== format || submission.current?.content !== content) {
      submission.current = { request_key: "campus-" + crypto.randomUUID(), format, content };
    }
    const controller = new AbortController();
    mutationController.current = controller;
    inFlight.current = true;
    setSaving(true);
    setError("");
    setStatus("");
    try {
      const imported = await jsonRequest<CampusBatch>(IMPORTS, {
        method: "POST", payload: submission.current, signal: controller.signal,
      });
      if (!mounted.current) return;
      submission.current = null;
      setContent("");
      setStatus(imported.results.length + " campus postings saved privately for review.");
      setPage(0);
      // Refresh has its own error state. A successful write is not reported
      // as failed merely because this subsequent read cannot complete.
      setListAttempt((value) => value + 1);
    } catch (reason) {
      if (!mounted.current || controller.signal.aborted) return;
      setError(reason instanceof ApiError && reason.status === 422
        ? "Check the file: posting IDs, employers and titles. Import at most 100 postings."
        : reason instanceof Error ? reason.message : "Could not import the campus export.");
    } finally {
      inFlight.current = false;
      if (mounted.current) setSaving(false);
    }
  }

  async function selectFile(file?: File) {
    const version = ++fileVersion.current;
    setReadingFile(false);
    if (!file) return;
    setError("");
    const kind = detectFormat(file.name);
    if (!kind) {
      setError("Choose a CSV, TSV, HTML, or JSON export.");
      return;
    }
    if (file.size > LIMIT_BYTES) {
      setError("Export exceeds 256 KB. Split it into smaller batches.");
      return;
    }
    setReadingFile(true);
    try {
      const next = await file.text();
      if (!mounted.current || version !== fileVersion.current) return;
      validateSize(next);
      setFormat(kind);
      setContent(next);
    } catch (reason) {
      if (mounted.current && version === fileVersion.current) {
        setError(reason instanceof Error ? reason.message : "Unable to read that file.");
      }
    } finally {
      if (mounted.current && version === fileVersion.current) setReadingFile(false);
    }
  }

  return (
    <details
      className="auth-card dashboard-card campus-import-panel"
      aria-label="Private university co-op imports"
      onToggle={(event) => {
        if (event.target === event.currentTarget) setOpen(event.currentTarget.open);
      }}
    >
      <summary>Add UCalgary co-op postings</summary>
      <p className="muted">
        Download your postings list from UCalgary Elevate and choose the file here.
        Only you can see these postings.
      </p>
      <p>
        <a
          href="https://elevate.ucalgary.ca/myAccount/science/scienceCo-opInternship/SCIOverview/postings.htm"
          target="_blank"
          rel="noopener noreferrer"
        >Open UCalgary Elevate</a>
      </p>
      <label htmlFor="campus-export-file">Postings file</label>
      <input
        id="campus-export-file" type="file" accept=".csv,.tsv,.html,.htm,.json"
        disabled={saving}
        onChange={(event) => void selectFile(event.target.files?.[0])}
      />
      {readingFile && <p role="status">Reading export…</p>}
      <button
        className="secondary" type="button"
        disabled={!content.trim() || saving || readingFile}
        onClick={() => void importExport()}
      >{saving ? "Saving…" : "Import privately"}</button>
      {error && <p role="alert" className="auth-error">{error}</p>}
      {status && <p role="status">{status}</p>}
      <h3>Saved campus postings</h3>
      {listLoading && open && <p role="status">Loading private postings…</p>}
      {listError && (
        <div role="alert">
          <p className="auth-error">{listError}</p>
          <button className="secondary" type="button" onClick={() => setListAttempt((value) => value + 1)}>
            Retry campus list
          </button>
        </div>
      )}
      {!listLoading && !listError && items.length === 0 && (
        <p className="muted">No private postings on this page. Import your export to get started.</p>
      )}
      <ul aria-busy={listLoading} style={{ overflowWrap: "anywhere" }}>
        {items.map((item) => (
          <li key={item.id}>
            <strong>{item.title}</strong> — {item.company}
            {item.term ? " · " + item.term : ""}
            {item.duration ? " · " + item.duration : ""}
            {item.location ? " · " + item.location : ""}
            {item.deadline ? " · Campus deadline: " + item.deadline : ""}
            {item.deadline_timezone ? " (" + item.deadline_timezone + ")" : ""}
            {item.canonical_job_id ? " · Exact public-job link" : " · Campus-only"}
            {" · "}<span className="muted">Elevate #{item.portal_id} · Private</span>
            {(item.description || item.qualifications || item.eligibility || item.application_instructions) && (
              <details>
                <summary>Posting details</summary>
                {item.description && <p>{item.description}</p>}
                {item.qualifications && <p>Qualifications: {item.qualifications}</p>}
                {item.eligibility && <p>Eligibility: {item.eligibility}</p>}
                {item.application_instructions && <p>How to apply: {item.application_instructions}</p>}
              </details>
            )}
          </li>
        ))}
      </ul>
      <div role="group" aria-label="Campus pagination">
        <button
          className="secondary" type="button" aria-label="Previous campus postings"
          disabled={page === 0 || listLoading || saving}
          onClick={() => setPage((value) => Math.max(0, value - 1))}
        >Previous</button>
        <span> Page {page + 1} </span>
        <button
          className="secondary" type="button" aria-label="Next campus postings"
          disabled={!hasMore || listLoading || saving}
          onClick={() => setPage((value) => value + 1)}
        >Next</button>
      </div>
    </details>
  );
}
