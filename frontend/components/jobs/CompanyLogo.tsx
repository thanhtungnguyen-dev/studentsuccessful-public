"use client";

import Image from "next/image";
import { useState } from "react";

// Hand-made marks for a few employers; every other company gets its site icon.
const EMPLOYER_ASSETS: ReadonlyArray<[RegExp, string]> = [
  [/\badvanced micro devices\b|\bamd\b/i, "amd"],
  [/\bnvidia\b/i, "nvidia"],
  [/\bamazon\b|\baws\b/i, "amazon"],
  [/\bibm\b|international business machines/i, "ibm"],
];
// Hosts that belong to a hiring system, not to the employer.
const ATS_HOST = /(greenhouse\.io|lever\.co|ashbyhq\.com|myworkdayjobs\.com|myworkdaysite\.com|icims\.com|smartrecruiters\.com|workable\.com|jobvite\.com|successfactors\.\w+|taleo\.net|bamboohr\.com|recruitee\.com|linkedin\.com|indeed\.com|oraclecloud\.com|ultipro\.com|dayforcehcm\.com)$/i;

export function companyLogoAsset(company: string): string | null {
  return EMPLOYER_ASSETS.find(([pattern]) => pattern.test(company))?.[1] ?? null;
}

/** Best guess at the employer's own domain: its job URL when that is its own site, else its name. */
export function companyDomain(company: string, url?: string | null): string | null {
  try {
    const host = url ? new URL(url).hostname.toLowerCase() : "";
    const workday = host.match(/^([a-z0-9-]+)\.wd\d+\.myworkday(?:jobs|site)\.com$/);
    if (workday) return `${workday[1]}.com`;
    if (host && !ATS_HOST.test(host)) {
      const labels = host.replace(/^(www|careers|jobs|apply|job-boards|boards)\./, "").split(".");
      return labels.slice(-2).join(".");
    }
  } catch { /* fall back to the name */ }
  const slug = company.toLowerCase().replace(/\b(inc|ltd|llc|corp|corporation|limited|co|group|the)\b\.?/g, "").replace(/[^a-z0-9]/g, "");
  return slug ? `${slug}.com` : null;
}

export function CompanyLogo({ company, url, size = "medium" }: { company: string; url?: string | null; size?: "small" | "medium" | "large" }) {
  const asset = companyLogoAsset(company);
  const domain = asset ? null : companyDomain(company, url);
  const [failed, setFailed] = useState(false);
  const initials = company.trim().split(/\s+/).slice(0, 2).map((word) => word[0] ?? "").join("").toUpperCase() || "?";
  const icon = domain && !failed ? `https://icons.duckduckgo.com/ip3/${domain}.ico` : null;
  return (
    <span className={`company-logo company-logo--${size}${asset ? ` company-logo--${asset}` : icon ? " company-logo--site" : " company-logo--fallback"}`} aria-label={`${company} logo`}>
      {asset ? <Image src={`/brand-icons/${asset}.svg`} alt="" width={64} height={48} unoptimized />
        : icon ? <Image src={icon} alt="" width={32} height={32} unoptimized referrerPolicy="no-referrer" onError={() => setFailed(true)} />
          : <span aria-hidden="true">{initials}</span>}
    </span>
  );
}
