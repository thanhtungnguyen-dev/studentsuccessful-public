"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  House,
  BriefcaseBusiness,
  ClipboardList,
  ContactRound,
  UserRound,
  GraduationCap,
  Building2,
  Globe2,
  SlidersHorizontal,
  ListChecks,
  ChartColumn,
  FolderOpen,
  Files,
  Menu,
  X,
  ArrowUpRight,
  RotateCcw,
  Info,
  ChevronDown,
} from "lucide-react";
import { AccountControls } from "../auth/AccountControls";
import { SlidingIndicator } from "../ui/SlidingIndicator";
import { useAuth } from "../auth/AuthProvider";
import { apiClient } from "../../lib/api/client";
import { isDemoModeEnabled } from "../../lib/demo/config";
import { endDemoSession, resetDemoApiState } from "../../lib/demo/demo-store";

const profile = [
  { href: "/profile", label: "Personal Information", icon: UserRound },
  { href: "/education", label: "Education", icon: GraduationCap },
  { href: "/employment", label: "Employment", icon: Building2 },
  { href: "/work-authorization", label: "Work Authorization", icon: Globe2 },
  { href: "/preferences", label: "Career Preferences", icon: SlidersHorizontal },
  { href: "/skills", label: "Skills", icon: ListChecks },
  { href: "/projects", label: "Projects", icon: FolderOpen },
];

function NavGroup({ children, pathname, className = "nav-group" }: { children: ReactNode; pathname: string; className?: string }) {
  const group = useRef<HTMLDivElement>(null);
  return (
    <div ref={group} className={`${className} has-sliding-indicator`}>
      <SlidingIndicator containerRef={group} selector='[aria-current="page"]' watch={pathname} />
      {children}
    </div>
  );
}

export function WorkspaceNavigation({
  pathname,
  onNavigate,
  showNeedsReview = false,
}: {
  pathname: string;
  onNavigate?: () => void;
  showNeedsReview?: boolean;
}) {
  const demoEnabled = isDemoModeEnabled();
  const homeHref = demoEnabled ? "/demo" : "/";
  // A display dashboard: what you look at every day stays on top.
  const primary = [
    { href: homeHref, label: "Home", icon: House },
    { href: "/automation", label: "Automation", icon: ListChecks },
    { href: "/jobs", label: "Jobs", icon: BriefcaseBusiness },
    { href: "/applications", label: "Applications", icon: ClipboardList },
    ...(showNeedsReview ? [{ href: "/needs-review", label: "Needs review", icon: Info }] : []),
    { href: "/candidate", label: "Profile", icon: ContactRound },
    { href: "/resumes", label: "Resumes", icon: Files },
  ];
  const more = [
    { href: "/analytics", label: "Analytics", icon: ChartColumn },
  ];

  const links = (items: typeof primary) =>
    items.map(({ href, label, icon: Icon }) => {
      const active = label === "Home"
        ? pathname === "/" || pathname === "/demo"
        : pathname === href || pathname.startsWith(`${href}/`);
      return (
        <Link key={href} href={href} aria-current={active ? "page" : undefined} onClick={onNavigate}>
          <Icon size={18} aria-hidden="true" />
          <span>{label}</span>
        </Link>
      );
    });

  const infoOpen = profile.some(item => pathname === item.href);
  const moreOpen = more.some(item => pathname === item.href) || pathname === "/alerts";

  return (
    <nav aria-label="Workspace" className="workspace-nav workspace-nav-refined">
      <p className="nav-caption">Workspace</p>
      <NavGroup pathname={pathname}>{links(primary)}</NavGroup>
      <details className="nav-section" open={infoOpen ? true : undefined} key={`info-${infoOpen}`}>
        <summary className="nav-section-trigger">Edit profile <ChevronDown size={15} aria-hidden="true" /></summary>
        <NavGroup pathname={pathname}>{links(profile)}</NavGroup>
      </details>
      <details className="nav-section" open={moreOpen ? true : undefined} key={`more-${moreOpen}`}>
        <summary className="nav-section-trigger">More <ChevronDown size={15} aria-hidden="true" /></summary>
        <NavGroup pathname={pathname}>{links(more)}</NavGroup>
        <div className="nav-utilities">
          <Link href="/jobs?view=saved" onClick={onNavigate}>Saved jobs <ArrowUpRight size={14} aria-hidden="true" /></Link>
          <Link href="/alerts" aria-current={pathname === "/alerts" ? "page" : undefined} onClick={onNavigate}>Alerts <ArrowUpRight size={14} aria-hidden="true" /></Link>
        </div>
      </details>
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, error, refresh } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [resetMessage, setResetMessage] = useState(false);
  const [isReviewOperator, setIsReviewOperator] = useState(false);
  const demoEnabled = isDemoModeEnabled();

  // Needs review is private to the discovery operator: the status route reveals a count only to them.
  useEffect(() => {
    if (!user || demoEnabled) return;
    let active = true;
    apiClient.getDiscoveryStatus()
      .then((status) => { if (active) setIsReviewOperator(status.review_queue_count !== null && status.review_queue_count !== undefined); })
      .catch(() => {});
    return () => { active = false; };
  }, [demoEnabled, user]);

  // Keep anonymous visitors on the public landing rather than exposing a
  // half-mounted workspace when they open a deep link or log out.
  useEffect(() => {
    if (
      demoEnabled &&
      user === null &&
      !["/", "/demo", "/login", "/register"].includes(pathname)
    ) {
      router.replace("/");
    }
  }, [demoEnabled, pathname, router, user]);

  const close = () => {
    dialog.current?.close();
    trigger.current?.focus();
  };

  // Keep the root landing page (/ in Demo Mode) and auth pages outside the sidebar shell
  if (
    !user ||
    error ||
    pathname === "/login" ||
    pathname === "/register" ||
    (demoEnabled && pathname === "/")
  ) {
    return children;
  }

  const brand = (
    <Link className="workspace-brand" href={demoEnabled ? "/demo" : "/"}>
      <span className="brand-glyph" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M4 12.5 9.5 18 20 6" /></svg>
      </span>
      <span className="brand-word">StudentSuccessful</span>
    </Link>
  );

  async function handleResetSampleRecords() {
    resetDemoApiState();
    setResetMessage(true);
    window.location.assign("/demo");
  }

  async function handleReturnToLanding() {
    endDemoSession();
    await refresh();
    router.push("/");
  }

  return (
    <div className="workspace">
      <a className="skip-link" href="#workspace-content">
        Skip to content
      </a>
      <aside className="desktop-sidebar">
        {brand}
        <WorkspaceNavigation pathname={pathname} showNeedsReview={isReviewOperator} />
        <div className="sidebar-account">
          {demoEnabled && (
            <details className="ss-env-disclosure">
              <summary className="ss-env-summary">
                <Info size={14} aria-hidden="true" />
                <span>Workspace information</span>
              </summary>
              <div className="ss-env-panel">
                <p>
                  This preview uses illustrative student and 2027 internship
                  records stored locally in your browser. External job links
                  open official employer career portals and do not submit
                  applications automatically.
                </p>
                <div className="ss-env-actions">
                  <button
                    type="button"
                    className="ss-env-btn"
                    onClick={handleResetSampleRecords}
                  >
                    <RotateCcw size={12} aria-hidden="true" />
                    {resetMessage ? "Records reset" : "Reset sample records"}
                  </button>
                  <button
                    type="button"
                    className="ss-env-btn"
                    onClick={handleReturnToLanding}
                  >
                    Public landing page
                  </button>
                </div>
              </div>
            </details>
          )}
          <AccountControls desktopMenu />
        </div>
      </aside>
      <header className="mobile-topbar">
        {brand}
        <button
          ref={trigger}
          className="icon-button"
          aria-label="Open navigation"
          aria-haspopup="dialog"
          onClick={() => dialog.current?.showModal()}
        >
          <Menu size={22} aria-hidden="true" />
        </button>
      </header>
      <dialog
        ref={dialog}
        className="navigation-sheet"
        aria-labelledby="navigation-title"
        onClose={() => trigger.current?.focus()}
        onClick={(event) => {
          if (event.target === event.currentTarget) close();
        }}
        onKeyDown={(event) => {
          if (event.key !== "Tab") return;
          const controls = event.currentTarget.querySelectorAll<HTMLElement>(
            "a[href], button:not(:disabled)"
          );
          const first = controls[0],
            last = controls[controls.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          }
          if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
        }}
      >
        <div className="sheet-content">
          <div className="sheet-heading">
            <h2 id="navigation-title">Navigation</h2>
            <button
              className="icon-button"
              aria-label="Close navigation"
              onClick={close}
            >
              <X size={22} aria-hidden="true" />
            </button>
          </div>
          <WorkspaceNavigation pathname={pathname} onNavigate={close} showNeedsReview={isReviewOperator} />
          <div className="mobile-sheet-account" aria-label="Account controls">
            <AccountControls />
            <Link href="/onboarding/review" className="mobile-sheet-review" onClick={close}>Review profile setup</Link>
          </div>
        </div>
      </dialog>
      <div
        id="workspace-content"
        className="workspace-content"
        tabIndex={-1}
      >
        {children}
      </div>
    </div>
  );
}
