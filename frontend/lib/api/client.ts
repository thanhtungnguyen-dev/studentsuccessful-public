import { ApiError } from "./errors";
import { jsonRequest } from "./request";
/**
 * Typed API client consuming generated OpenAPI schema.
 */

import type { paths } from "./schema";
import { readCsrfCookie } from "../auth/cookies";
import { isDemoModeEnabled } from "../demo/config";
import { demoStore } from "../demo/demo-store";

export type RegisterRequest = paths["/api/v1/auth/register"]["post"]["requestBody"]["content"]["application/json"];
export type LoginRequest = paths["/api/v1/auth/login"]["post"]["requestBody"]["content"]["application/json"];
export type RegisterResponse = paths["/api/v1/auth/register"]["post"]["responses"][201]["content"]["application/json"];
export type LoginResponse = paths["/api/v1/auth/login"]["post"]["responses"][200]["content"]["application/json"];
export type CurrentUser = paths["/api/v1/auth/me"]["get"]["responses"][200]["content"]["application/json"];
export type LogoutResponse = paths["/api/v1/auth/logout"]["post"]["responses"][200]["content"]["application/json"];
export type Artifact = paths["/api/v1/artifacts"]["get"]["responses"][200]["content"]["application/json"][number];
export type ArtifactCreate = paths["/api/v1/artifacts"]["post"]["requestBody"]["content"]["application/json"];
export type ArtifactUpdate = paths["/api/v1/artifacts/{id}"]["patch"]["requestBody"]["content"]["application/json"];
export type Resume = paths["/api/v1/resumes"]["get"]["responses"][200]["content"]["application/json"][number];
export type ResumeCreate = paths["/api/v1/resumes"]["post"]["requestBody"]["content"]["application/json"];
export type ResumeUpdate = paths["/api/v1/resumes/{id}"]["patch"]["requestBody"]["content"]["application/json"];
export type ResumeVersion = paths["/api/v1/resumes/{id}/versions"]["get"]["responses"][200]["content"]["application/json"][number];
export type ResumePrimaryVersionUpdate = paths["/api/v1/resumes/{id}/primary-version"]["put"]["requestBody"]["content"]["application/json"];
export type ResumeEvidence = paths["/api/v1/resume-versions/{id}/evidence"]["get"]["responses"][200]["content"]["application/json"][number];
export type ResumeExtractedText = paths["/api/v1/resume-versions/{id}/extracted-text"]["get"]["responses"][200]["content"]["application/json"];
export type SkillSelection = paths["/api/v1/profile/skills"]["put"]["requestBody"]["content"]["application/json"];
export type Project = paths["/api/v1/profile/projects"]["get"]["responses"][200]["content"]["application/json"][number];
export type ProjectCreate = paths["/api/v1/profile/projects"]["post"]["requestBody"]["content"]["application/json"];
export type ProjectUpdate = paths["/api/v1/profile/projects/{id}"]["patch"]["requestBody"]["content"]["application/json"];
export type Profile = NonNullable<paths["/api/v1/profile"]["get"]["responses"][200]["content"]["application/json"]>;
export type ProfileUpdate = paths["/api/v1/profile"]["patch"]["requestBody"]["content"]["application/json"];

export type Education = paths["/api/v1/profile/education"]["get"]["responses"][200]["content"]["application/json"][number];
export type EducationCreate = paths["/api/v1/profile/education"]["post"]["requestBody"]["content"]["application/json"];
export type EducationUpdate = paths["/api/v1/profile/education/{id}"]["patch"]["requestBody"]["content"]["application/json"];

export type Preferences = paths["/api/v1/preferences"]["put"]["requestBody"]["content"]["application/json"];
export type CatalogItem = paths["/api/v1/catalog/roles"]["get"]["responses"][200]["content"]["application/json"][number];
export type CatalogLocation = paths["/api/v1/catalog/locations"]["get"]["responses"][200]["content"]["application/json"][number];
export type Employment = paths["/api/v1/profile/employment"]["get"]["responses"][200]["content"]["application/json"][number];
export type EmploymentCreate = paths["/api/v1/profile/employment"]["post"]["requestBody"]["content"]["application/json"];
export type EmploymentUpdate = paths["/api/v1/profile/employment/{id}"]["patch"]["requestBody"]["content"]["application/json"];
export type WorkAuthorization = paths["/api/v1/profile/work-authorizations"]["get"]["responses"][200]["content"]["application/json"][number];
export type WorkAuthorizationCreate = paths["/api/v1/profile/work-authorizations"]["post"]["requestBody"]["content"]["application/json"];
export type WorkAuthorizationUpdate = paths["/api/v1/profile/work-authorizations/{id}"]["patch"]["requestBody"]["content"]["application/json"];
export type CandidateProfile = paths["/api/v1/profile/candidate"]["get"]["responses"][200]["content"]["application/json"];
export type PublicJobSearch = paths["/api/v1/jobs"]["get"]["responses"][200]["content"]["application/json"];
export type PublicJob = PublicJobSearch["items"][number];
export type JobSearchParams = NonNullable<paths["/api/v1/jobs"]["get"]["parameters"]["query"]>;
export type PublicJobDetail = paths["/api/v1/jobs/{id}"]["get"]["responses"][200]["content"]["application/json"];
export type JobUserState = paths["/api/v1/jobs/{id}/state"]["patch"]["responses"][200]["content"]["application/json"];
export type JobUserStateUpdate = paths["/api/v1/jobs/{id}/state"]["patch"]["requestBody"]["content"]["application/json"];
export type SavedJobSearch = paths["/api/v1/saved-searches"]["get"]["responses"][200]["content"]["application/json"][number];
export type SavedJobSearchCreate = paths["/api/v1/saved-searches"]["post"]["requestBody"]["content"]["application/json"];
export type SavedJobSearchUpdate = paths["/api/v1/saved-searches/{id}"]["patch"]["requestBody"]["content"]["application/json"];
export type DiscoveryReviewList = paths["/api/v1/discovery/review-queue"]["get"]["responses"][200]["content"]["application/json"];
export type DiscoveryReviewItem = DiscoveryReviewList["items"][number];
export type ProfileProposal = paths["/api/v1/profile-updates"]["get"]["responses"][200]["content"]["application/json"][number];
export type DiscoveryStatus = paths["/api/v1/discovery/status"]["get"]["responses"][200]["content"]["application/json"];
export type ApplicationPackageImport = paths["/api/v1/jobs/{job_id}/application-drafts/import"]["post"]["requestBody"]["content"]["application/json"];
export type JobAlertInbox = paths["/api/v1/alerts"]["get"]["responses"][200]["content"]["application/json"];
export type JobAlert = JobAlertInbox["items"][number];
export type JobAlertReadState = paths["/api/v1/alerts/{id}"]["patch"]["responses"][200]["content"]["application/json"];
export type Application = paths["/api/v1/applications"]["get"]["responses"][200]["content"]["application/json"]["items"][number];
export type ApplicationCreate = paths["/api/v1/applications"]["post"]["requestBody"]["content"]["application/json"];
export type ApplicationUpdate = paths["/api/v1/applications/{id}"]["patch"]["requestBody"]["content"]["application/json"];
export type ApplicationFilterStatus = NonNullable<paths["/api/v1/applications"]["get"]["parameters"]["query"]>["status"];
export type FitAnalysis = paths["/api/v1/jobs/{id}/fit"]["get"]["responses"][200]["content"]["application/json"];
export type ResumeAlignment = paths["/api/v1/jobs/{id}/resume-alignment"]["get"]["responses"][200]["content"]["application/json"];
export type SkillsToLearn = { total_jobs: number; items: { skill: string; jobs: number }[] };
export type SkillGapAnalysis = paths["/api/v1/jobs/{id}/gaps"]["get"]["responses"][200]["content"]["application/json"];
export type ResumeImprovementPlan = paths["/api/v1/jobs/{id}/resume-plan"]["get"]["responses"][200]["content"]["application/json"];
export type ResumeTailoringDraft = paths["/api/v1/jobs/{id}/resume-draft"]["get"]["responses"][200]["content"]["application/json"];
export type ResumeTailoringReview = paths["/api/v1/jobs/{id}/resume-reviews"]["get"]["responses"][200]["content"]["application/json"];
export type ResumeTailoringReviewCreate = paths["/api/v1/jobs/{id}/resume-reviews"]["post"]["requestBody"]["content"]["application/json"];
export type ResumeTailoringReviewItemUpdate = paths["/api/v1/jobs/{id}/resume-reviews/{review_id}/items/{item_id}"]["patch"]["requestBody"]["content"]["application/json"];
export type TailoredResumeRun = paths["/api/v1/tailored-resumes/{id}"]["get"]["responses"][200]["content"]["application/json"];
export type TailoredResumeRunSummary = paths["/api/v1/jobs/{id}/tailor-runs"]["get"]["responses"][200]["content"]["application/json"][number];
export type TailoredResumeRevision = TailoredResumeRun["revisions"][number];
export type AutomationJob = paths["/api/v1/automation/{id}"]["get"]["responses"][200]["content"]["application/json"];
export type AutomationJobSummary = paths["/api/v1/automation/queue"]["get"]["responses"][200]["content"]["application/json"][number];
export type AutomationSettings = paths["/api/v1/automation/settings"]["get"]["responses"][200]["content"]["application/json"];
export type AutomationReadiness = paths["/api/v1/automation/readiness"]["get"]["responses"][200]["content"]["application/json"];
export type AutomationMode = AutomationJob["mode"];
export type AnswerBankEntry = paths["/api/v1/automation/answer-bank"]["get"]["responses"][200]["content"]["application/json"][number];
export type MailProposalList = paths["/api/v1/integrations/gmail/proposals"]["get"]["responses"][200]["content"]["application/json"];
export type MailProposal = MailProposalList["proposals"][number];
export type MailImportRequest = paths["/api/v1/integrations/gmail/import"]["post"]["requestBody"]["content"]["application/json"];
export type MailImportResult = paths["/api/v1/integrations/gmail/import"]["post"]["responses"][200]["content"]["application/json"];
export type AnalyticsOverview = paths["/api/v1/analytics/overview"]["get"]["responses"][200]["content"]["application/json"];
export type AnalyticsFunnel = paths["/api/v1/analytics/funnel"]["get"]["responses"][200]["content"]["application/json"];
export type AnalyticsWeeks = paths["/api/v1/analytics/timeseries"]["get"]["responses"][200]["content"]["application/json"];
export type AnalyticsBreakdown = paths["/api/v1/analytics/breakdown"]["get"]["responses"][200]["content"]["application/json"];
export type AnalyticsApplications = paths["/api/v1/analytics/applications"]["get"]["responses"][200]["content"]["application/json"];
export type AnalyticsDimension = "source" | "role" | "portal" | "resume";
export type WorkerTokenCreated = paths["/api/v1/automation/worker-tokens"]["post"]["responses"][201]["content"]["application/json"];
export type AgentGrant = paths["/api/v1/agent-access/grants"]["get"]["responses"][200]["content"]["application/json"][number];
export type AgentGrantCreate = paths["/api/v1/agent-access/grants"]["post"]["requestBody"]["content"]["application/json"];
export type AgentGrantCreated = paths["/api/v1/agent-access/grants"]["post"]["responses"][201]["content"]["application/json"];
export type AgentAccessEvent = paths["/api/v1/agent-access/grants/{grant_id}/events"]["get"]["responses"][200]["content"]["application/json"][number];
export type ApplicationStages = paths["/api/v1/applications/{id}/stages"]["get"]["responses"][200]["content"]["application/json"];
export type ApplicationDraft = paths["/api/v1/application-drafts/{draft_id}"]["get"]["responses"][200]["content"]["application/json"];
export type ApplicationDraftSummary = paths["/api/v1/application-drafts"]["get"]["responses"][200]["content"]["application/json"][number];

export { ApiError } from "./errors";

export function authErrorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

export type HealthLiveResponse =
  paths["/health/live"]["get"]["responses"][200]["content"]["application/json"];
export type HealthReadyResponse =
  paths["/health/ready"]["get"]["responses"][200]["content"]["application/json"];

export class ApiClient {
  private baseUrl: string;

  constructor(baseUrl: string = "") {
    this.baseUrl = baseUrl;
  }

  getPlatformReadiness(signal?: AbortSignal): Promise<paths["/api/v1/platform/readiness"]["get"]["responses"][200]["content"]["application/json"]> {
    return jsonRequest(`${this.baseUrl}/api/v1/platform/readiness`, { signal });
  }
  updatePlatformSettings(payload: paths["/api/v1/platform/settings"]["patch"]["requestBody"]["content"]["application/json"]): Promise<paths["/api/v1/platform/settings"]["patch"]["responses"][200]["content"]["application/json"]> {
    return jsonRequest(`${this.baseUrl}/api/v1/platform/settings`, { method: "PATCH", payload });
  }

  private async authRequest<T>(path: string, options: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`/api/v1/auth/${path}`, {
        ...options, credentials: "same-origin", cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Please try again.");
    }
    if (!response.ok) {
      // Never display server detail, validation input, HTML, or exception text.
      let message = "Something went wrong. Please try again.";
      if (response.status === 401) message = path === "login"
        ? "Invalid email or password." : "Your session has ended. Please log in again.";
      if (response.status === 409 && path === "register") message = "An account with this email already exists. Please log in.";
      if (response.status === 422) message = "Please check your email and password and try again.";
      if (response.status === 403) message = path === "logout"
        ? "Could not log out securely. Please log in again, then retry logout."
        : "This request could not be accepted. Please reload and try again.";
      if (response.status >= 500) message = "StudentSuccessful is temporarily unavailable. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Please try again."); }
  }

  register(payload: RegisterRequest): Promise<RegisterResponse> {
    if (isDemoModeEnabled()) return demoStore.register(payload);
    return this.authRequest("register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  }

  login(payload: LoginRequest): Promise<LoginResponse> {
    if (isDemoModeEnabled()) return demoStore.login(payload);
    return this.authRequest("login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  }

  async getCurrentUser(): Promise<CurrentUser | null> {
    if (isDemoModeEnabled()) return demoStore.getCurrentUser();
    try { return await this.authRequest<CurrentUser>("me", { method: "GET" }); }
    catch (error) {
      if (error instanceof ApiError && error.status === 401) return null;
      throw error;
    }
  }

  completeOnboarding(): Promise<CurrentUser> {
    if (isDemoModeEnabled()) return demoStore.completeOnboarding();
    const csrf = readCsrfCookie();
    if (!csrf) return Promise.reject(new ApiError(403, "Your security cookie is missing. Please log in again before completing onboarding."));
    return this.authRequest("onboarding/complete", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: "{}" });
  }

  logout(): Promise<LogoutResponse> {
    if (isDemoModeEnabled()) return demoStore.logout();
    const csrf = readCsrfCookie();
    if (!csrf) return Promise.reject(new ApiError(403, "Could not log out securely. Please log in again, then retry logout."));
    return this.authRequest("logout", { method: "POST", headers: { "X-CSRF-Token": csrf } });
  }

  private async artifactRequest<T>(method:string, id?:string, payload?:ArtifactCreate|ArtifactUpdate):Promise<T> {
    const headers:Record<string,string>={};
    if(method!=="GET") {const csrf=readCsrfCookie();if(!csrf)throw new ApiError(403,"Your security cookie is missing. Please log in again before saving.");headers["X-CSRF-Token"]=csrf;}
    if(payload!==undefined)headers["Content-Type"]="application/json";
    let response:Response;
    try{response=await fetch(`/api/v1/artifacts${id===undefined?"":`/${encodeURIComponent(id)}`}`,{method,headers,...(payload===undefined?{}:{body:JSON.stringify(payload)}),credentials:"same-origin",cache:"no-store",signal:AbortSignal.timeout(10000)});}
    catch{throw new ApiError(0,"Unable to reach StudentSuccessful. Your edits are still here. Reload to check whether the change was saved before retrying.");}
    if(!response.ok)throw new ApiError(response.status,response.status===401?"Your session has ended. Please log in again.":response.status===403?"This change could not be authorized. Please log in again and retry.":response.status===404?"This Resume link is no longer available. Reload the list.":response.status===422?"Enter a title and an absolute http or https Resume URL without embedded credentials.":"Resume links could not be saved or loaded. Please try again.");
    if(response.status===204)return undefined as T;
    try{return await response.json() as T;}catch{throw new ApiError(response.status,"Unexpected response. Reload to check your saved Resume links.");}
  }
  listArtifacts():Promise<Artifact[]>{if (isDemoModeEnabled()) return demoStore.listArtifacts(); return this.artifactRequest("GET");}
  createArtifact(value:ArtifactCreate):Promise<Artifact>{if (isDemoModeEnabled()) return demoStore.createArtifact(value); return this.artifactRequest("POST",undefined,value);}
  updateArtifact(id:string,value:ArtifactUpdate):Promise<Artifact>{if (isDemoModeEnabled()) return demoStore.updateArtifact(id, value); return this.artifactRequest("PATCH",id,value);}
  deleteArtifact(id:string):Promise<void>{if (isDemoModeEnabled()) return demoStore.deleteArtifact(id); return this.artifactRequest("DELETE",id);}

  private async resumeRequest<T>(path: string, method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE", payload?: ResumeCreate | ResumeUpdate | ResumePrimaryVersionUpdate | FormData): Promise<T> {
    const headers: Record<string, string> = {};
    if (method !== "GET") {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before changing resumes.");
      headers["X-CSRF-Token"] = csrf;
    }
    if (payload !== undefined && !(payload instanceof FormData)) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/${path}`, {
        method, headers, ...(payload === undefined ? {} : { body: payload instanceof FormData ? payload : JSON.stringify(payload) }),
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Reload to check whether the change was saved before retrying.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This resume is no longer available. Reload the list."
        : response.status === 422 ? "Check the resume title and upload a valid PDF or DOCX no larger than 5 MB."
        : "Resumes could not be saved or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    if (response.status === 204) return undefined as T;
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload your resumes to check the saved information."); }
  }

  listResumes(): Promise<Resume[]> { if (isDemoModeEnabled()) return demoStore.listResumes(); return this.resumeRequest("resumes", "GET"); }
  createResume(payload: ResumeCreate): Promise<Resume> { if (isDemoModeEnabled()) return demoStore.createResume(payload); return this.resumeRequest("resumes", "POST", payload); }
  updateResume(id: string, payload: ResumeUpdate): Promise<Resume> { if (isDemoModeEnabled()) return demoStore.updateResume(id, payload); return this.resumeRequest(`resumes/${encodeURIComponent(id)}`, "PATCH", payload); }
  deleteResume(id: string): Promise<void> { if (isDemoModeEnabled()) return demoStore.deleteResume(id); return this.resumeRequest(`resumes/${encodeURIComponent(id)}`, "DELETE"); }
  listResumeVersions(resumeId: string): Promise<ResumeVersion[]> { if (isDemoModeEnabled()) return demoStore.listResumeVersions(resumeId); return this.resumeRequest(`resumes/${encodeURIComponent(resumeId)}/versions`, "GET"); }
  uploadResumeVersion(resumeId: string, file: File): Promise<ResumeVersion> {
    if (isDemoModeEnabled()) return demoStore.uploadResumeVersion(resumeId, file);
    const form = new FormData(); form.append("file", file, file.name);
    return this.resumeRequest(`resumes/${encodeURIComponent(resumeId)}/versions`, "POST", form);
  }
  setResumePrimaryVersion(resumeId: string, payload: ResumePrimaryVersionUpdate): Promise<ResumeVersion> {
    if (isDemoModeEnabled()) return demoStore.setResumePrimaryVersion(resumeId, payload);
    return this.resumeRequest(`resumes/${encodeURIComponent(resumeId)}/primary-version`, "PUT", payload);
  }
  deleteResumeVersion(id: string): Promise<void> { if (isDemoModeEnabled()) return demoStore.deleteResumeVersion(id); return this.resumeRequest(`resume-versions/${encodeURIComponent(id)}`, "DELETE"); }
  resumeVersionFileUrl(id: string): string { if (isDemoModeEnabled()) return demoStore.resumeVersionFileUrl(id); return `/api/v1/resume-versions/${encodeURIComponent(id)}/file`; }
  parseResumeVersion(id: string): Promise<ResumeVersion> { if (isDemoModeEnabled()) return demoStore.parseResumeVersion(id); return this.resumeRequest(`resume-versions/${encodeURIComponent(id)}/parse`, "POST"); }
  listResumeEvidence(id: string): Promise<ResumeEvidence[]> { if (isDemoModeEnabled()) return demoStore.listResumeEvidence(id); return this.resumeRequest(`resume-versions/${encodeURIComponent(id)}/evidence`, "GET"); }
  getResumeExtractedText(id: string): Promise<ResumeExtractedText> { if (isDemoModeEnabled()) return demoStore.getResumeExtractedText(id); return this.resumeRequest(`resume-versions/${encodeURIComponent(id)}/extracted-text`, "GET"); }

  private async portfolioRequest<T>(path: string, method = "GET", payload?: SkillSelection | ProjectCreate | ProjectUpdate): Promise<T> {
    const headers: Record<string,string> = {};
    if (method !== "GET") {
      const csrf=readCsrfCookie();
      if (!csrf) throw new ApiError(403,"Your security cookie is missing. Please log in again before saving.");
      headers["X-CSRF-Token"]=csrf;
    }
    if(payload !== undefined) headers["Content-Type"]="application/json";
    let response: Response;
    try {response=await fetch(`/api/v1/profile/${path}`,{method,headers,...(payload === undefined ? {} : {body:JSON.stringify(payload)}),credentials:"same-origin",cache:"no-store",signal:AbortSignal.timeout(10000)});}
    catch {throw new ApiError(0,"Unable to reach StudentSuccessful. Your edits have not been discarded. Reload to check whether the change was saved before retrying.");}
    if(!response.ok) throw new ApiError(response.status,response.status===401 ? "Your session has ended. Please log in again." : response.status===403 ? "This change could not be authorized. Please log in again and retry." : response.status===404 ? "This project is no longer available. Reload the list." : response.status===422 ? "Check required text, URLs and duplicate skills. Use an existing catalog choice instead of a matching custom name or alias." : "Skills or projects could not be saved or loaded. Please try again.");
    if(response.status===204)return undefined as T;
    try{return await response.json() as T;}catch{throw new ApiError(response.status,"Unexpected response. Reload to check your saved information.");}
  }
  getSkills(): Promise<SkillSelection> {if (isDemoModeEnabled()) return demoStore.getSkills(); return this.portfolioRequest("skills");}
  replaceSkills(values: SkillSelection): Promise<SkillSelection> {if (isDemoModeEnabled()) return demoStore.replaceSkills(values); return this.portfolioRequest("skills","PUT",values);}
  listProjects(): Promise<Project[]> {if (isDemoModeEnabled()) return demoStore.listProjects(); return this.portfolioRequest("projects");}
  createProject(values: ProjectCreate): Promise<Project> {if (isDemoModeEnabled()) return demoStore.createProject(values); return this.portfolioRequest("projects","POST",values);}
  updateProject(id: string, values: ProjectUpdate): Promise<Project> {if (isDemoModeEnabled()) return demoStore.updateProject(id, values); return this.portfolioRequest(`projects/${encodeURIComponent(id)}`,"PATCH",values);}
  deleteProject(id: string): Promise<void> {if (isDemoModeEnabled()) return demoStore.deleteProject(id); return this.portfolioRequest(`projects/${encodeURIComponent(id)}`,"DELETE");}

  private async profileRequest<T>(options: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await fetch("/api/v1/profile", {
        ...options, credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Your edits have not been discarded.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "The update could not be authorized. Please log in again and retry."
        : response.status === 422 ? "Check the required names, field lengths, phone, country code and web links."
        : "Your profile could not be saved or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Please reload your profile to check whether changes were saved."); }
  }

  getProfile(): Promise<Profile | null> {
    if (isDemoModeEnabled()) return demoStore.getProfile();
    return this.profileRequest({ method: "GET" });
  }

  updateProfile(payload: ProfileUpdate): Promise<Profile> {
    if (isDemoModeEnabled()) return demoStore.updateProfile(payload);
    const csrf = readCsrfCookie();
    if (!csrf) return Promise.reject(new ApiError(403, "Your security cookie is missing. Please log in again before saving."));
    return this.profileRequest({ method: "PATCH", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(payload) });
  }

  async getCandidateProfile(): Promise<CandidateProfile> {
    if (isDemoModeEnabled()) return demoStore.getCandidateProfile();
    let response: Response;
    try {
      response = await fetch("/api/v1/profile/candidate", {
        method: "GET", headers: {}, credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Please try again.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This profile could not be authorized. Please log in again and retry."
        : "Your Candidate Profile could not be loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as CandidateProfile; }
    catch { throw new ApiError(response.status, "Unexpected response. Please reload your Candidate Profile."); }
  }

  private async jobsRequest<T>(path: string, signal?: AbortSignal): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`/api/v1/jobs${path}`, {
        method: "GET", headers: {}, credentials: "same-origin", cache: "no-store",
        signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000),
      });
    } catch (reason) {
      if (signal?.aborted) throw reason;
      throw new ApiError(0, "Unable to reach StudentSuccessful. Please try again.");
    }
    if (!response.ok) throw new ApiError(response.status, response.status === 401 ? "Your session has ended. Please log in again." : "Jobs could not be loaded. Please try again.");
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Please reload Jobs."); }
  }
  private async jobsMutation<T>(method: "POST" | "PATCH", path: string, payload?: unknown): Promise<T> {
    const csrf = readCsrfCookie();
    if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before saving this review.");
    const headers: Record<string, string> = { "X-CSRF-Token": csrf };
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/jobs${path}`, {
        method,
        headers,
        ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin",
        cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Reload to check whether the review was saved before retrying.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This review change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This saved review is no longer available. Return to the tailoring draft and try again."
        : response.status === 409 ? "Finish every decision before finalizing. A finalized review cannot be changed."
        : response.status === 422 ? "Choose ACCEPT or REJECT, and enter non-empty user wording when editing."
        : "The resume review could not be saved. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload the review to check its saved state."); }
  }
  listJobs(params: JobSearchParams = {}, signal?: AbortSignal): Promise<PublicJobSearch> {
    if (isDemoModeEnabled()) return demoStore.listJobs(params);
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === "") continue;
      if (Array.isArray(value)) {
        for (const item of value) if (item !== "") query.append(key, String(item));
      } else query.set(key, String(value));
    }
    return this.jobsRequest(query.size ? `?${query}` : "", signal);
  }
  getJob(id: string, signal?: AbortSignal): Promise<PublicJobDetail> { if (isDemoModeEnabled()) return demoStore.getJob(id); return this.jobsRequest(`/${encodeURIComponent(id)}`, signal); }
  async updateJobState(id: string, payload: JobUserStateUpdate): Promise<JobUserState> {
    if (isDemoModeEnabled()) return demoStore.updateJobState(id, payload);
    const csrf = readCsrfCookie();
    if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before changing this job.");
    let response: Response;
    try {
      response = await fetch(`/api/v1/jobs/${encodeURIComponent(id)}/state`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(payload),
        credentials: "same-origin",
        cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Reload to confirm this job state.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This job change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This job is no longer available."
        : response.status === 422 ? "This job change was not valid. Please try again."
        : "This job change could not be saved. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as JobUserState; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload to confirm this job state."); }
  }

  private async savedSearchRequest<T>(
    method: "GET" | "POST" | "PATCH" | "DELETE",
    path = "",
    payload?: unknown,
  ): Promise<T> {
    const isMutation = method !== "GET";
    const csrf = isMutation ? readCsrfCookie() : undefined;
    if (isMutation && !csrf) {
      throw new ApiError(403, "Your security cookie is missing. Please log in again before saving a search.");
    }
    const headers: Record<string, string> = {};
    if (csrf) headers["X-CSRF-Token"] = csrf;
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/saved-searches${path}`, {
        method,
        headers,
        ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin",
        cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Please try again.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This saved search change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This saved search is no longer available."
        : response.status === 422 ? "Check the saved search name and filter criteria."
        : "This saved search could not be saved. Please try again.";
      throw new ApiError(response.status, message);
    }
    if (response.status === 204) return undefined as T;
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload to confirm the saved search."); }
  }

  listSavedSearches(): Promise<SavedJobSearch[]> {
    if (isDemoModeEnabled()) return demoStore.listSavedSearches();
    return this.savedSearchRequest<SavedJobSearch[]>("GET");
  }
  createSavedSearch(payload: SavedJobSearchCreate): Promise<SavedJobSearch> {
    if (isDemoModeEnabled()) return demoStore.createSavedSearch(payload);
    return this.savedSearchRequest<SavedJobSearch>("POST", "", payload);
  }
  updateSavedSearch(id: string, payload: SavedJobSearchUpdate): Promise<SavedJobSearch> {
    if (isDemoModeEnabled()) return demoStore.updateSavedSearch(id, payload);
    return this.savedSearchRequest<SavedJobSearch>("PATCH", `/${encodeURIComponent(id)}`, payload);
  }
  deleteSavedSearch(id: string): Promise<void> {
    if (isDemoModeEnabled()) return demoStore.deleteSavedSearch(id);
    return this.savedSearchRequest<void>("DELETE", `/${encodeURIComponent(id)}`);
  }
  private async alertRequest<T>(
    method: "GET" | "PATCH",
    path = "",
    payload?: { read: true },
  ): Promise<T> {
    const csrf = method === "PATCH" ? readCsrfCookie() : undefined;
    if (method === "PATCH" && !csrf) {
      throw new ApiError(403, "Your security cookie is missing. Please log in again before changing an alert.");
    }
    const headers: Record<string, string> = {};
    if (csrf) headers["X-CSRF-Token"] = csrf;
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch("/api/v1/alerts" + path, {
        method,
        headers,
        ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin",
        cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Please try again.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This alert change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This alert is no longer available."
        : "Alerts could not be loaded or changed. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload alerts and try again."); }
  }

  listAlerts(): Promise<JobAlertInbox> {
    if (isDemoModeEnabled()) return demoStore.listAlerts();
    return this.alertRequest<JobAlertInbox>("GET");
  }
  markAlertRead(id: string): Promise<JobAlertReadState> {
    if (isDemoModeEnabled()) return demoStore.markAlertRead(id);
    return this.alertRequest<JobAlertReadState>("PATCH", "/" + encodeURIComponent(id), { read: true });
  }

  getJobFit(id: string): Promise<FitAnalysis> { if (isDemoModeEnabled()) return demoStore.getJobFit(id); return this.jobsRequest(`/${encodeURIComponent(id)}/fit`); }
  getJobResumeAlignment(id: string, resumeVersionId: string): Promise<ResumeAlignment> {
    if (isDemoModeEnabled()) return demoStore.getJobResumeAlignment(id, resumeVersionId);
    return this.jobsRequest(
      `/${encodeURIComponent(id)}/resume-alignment?resume_version_id=${encodeURIComponent(resumeVersionId)}`,
    );
  }
  /** Skills open jobs ask for that are not on your profile yet, with how many jobs ask. */
  getSkillsToLearn(): Promise<SkillsToLearn> {
    if (isDemoModeEnabled()) return Promise.resolve({ total_jobs: 0, items: [] });
    return this.jobsRequest("/skills-to-learn");
  }
  getJobSkillGaps(id: string, resumeVersionId: string): Promise<SkillGapAnalysis> {
    if (isDemoModeEnabled()) return demoStore.getJobSkillGaps(id, resumeVersionId);
    return this.jobsRequest(
      `/${encodeURIComponent(id)}/gaps?resume_version_id=${encodeURIComponent(resumeVersionId)}`,
    );
  }
  getResumeImprovementPlan(id: string, resumeVersionId: string): Promise<ResumeImprovementPlan> {
    if (isDemoModeEnabled()) return demoStore.getResumeImprovementPlan(id, resumeVersionId);
    return this.jobsRequest(
      `/${encodeURIComponent(id)}/resume-plan?resume_version_id=${encodeURIComponent(resumeVersionId)}`,
    );
  }
  getResumeTailoringDraft(id: string, resumeVersionId: string): Promise<ResumeTailoringDraft> {
    if (isDemoModeEnabled()) return demoStore.getResumeTailoringDraft(id, resumeVersionId);
    return this.jobsRequest(
      `/${encodeURIComponent(id)}/resume-draft?resume_version_id=${encodeURIComponent(resumeVersionId)}`,
    );
  }
  getResumeTailoringReview(id: string, resumeVersionId: string): Promise<ResumeTailoringReview> {
    if (isDemoModeEnabled()) return demoStore.getResumeTailoringReview(id, resumeVersionId);
    return this.jobsRequest(
      `/${encodeURIComponent(id)}/resume-reviews?resume_version_id=${encodeURIComponent(resumeVersionId)}`,
    );
  }
  createResumeTailoringReview(id: string, payload: ResumeTailoringReviewCreate): Promise<ResumeTailoringReview> {
    if (isDemoModeEnabled()) return demoStore.createResumeTailoringReview(id, payload);
    return this.jobsMutation("POST", `/${encodeURIComponent(id)}/resume-reviews`, payload);
  }
  updateResumeTailoringReviewItem(
    id: string,
    reviewId: string,
    itemId: string,
    payload: ResumeTailoringReviewItemUpdate,
  ): Promise<ResumeTailoringReview> {
    if (isDemoModeEnabled()) return demoStore.updateResumeTailoringReviewItem(id, reviewId, itemId, payload);
    return this.jobsMutation(
      "PATCH",
      `/${encodeURIComponent(id)}/resume-reviews/${encodeURIComponent(reviewId)}/items/${encodeURIComponent(itemId)}`,
      payload,
    );
  }
  finalizeResumeTailoringReview(id: string, reviewId: string): Promise<ResumeTailoringReview> {
    if (isDemoModeEnabled()) return demoStore.finalizeResumeTailoringReview(id, reviewId);
    return this.jobsMutation(
      "POST",
      `/${encodeURIComponent(id)}/resume-reviews/${encodeURIComponent(reviewId)}/finalize`,
    );
  }

  private async tailoredResumeRequest<T>(method: "GET" | "POST", path: string, payload?: unknown): Promise<T> {
    if (isDemoModeEnabled()) {
      throw new ApiError(0, "Tailored resume files are generated by the full workspace. The demo keeps data only in your browser.");
    }
    const headers: Record<string, string> = {};
    if (method !== "GET") {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before generating a tailored resume.");
      headers["X-CSRF-Token"] = csrf;
    }
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/${path}`, {
        method, headers, ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(method === "POST" ? 180000 : 10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Reload to check whether a tailored resume was saved before retrying.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This request could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This job, resume version or tailored resume is no longer available."
        : response.status === 409 ? "Add employment or project records, or parse a resume with experience or project sections, before generating a tailored resume."
        : "The tailored resume could not be generated or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload to check your tailored resumes."); }
  }
  createTailoredResume(jobId: string, resumeVersionId: string): Promise<TailoredResumeRun> {
    return this.tailoredResumeRequest("POST", `jobs/${encodeURIComponent(jobId)}/tailor`, { resume_version_id: resumeVersionId });
  }
  listTailoredResumes(jobId: string, resumeVersionId: string): Promise<TailoredResumeRunSummary[]> {
    return this.tailoredResumeRequest("GET", `jobs/${encodeURIComponent(jobId)}/tailor-runs?resume_version_id=${encodeURIComponent(resumeVersionId)}`);
  }
  getTailoredResume(runId: string): Promise<TailoredResumeRun> {
    return this.tailoredResumeRequest("GET", `tailored-resumes/${encodeURIComponent(runId)}`);
  }
  tailoredResumeFileUrl(revisionId: string, format: "pdf" | "docx"): string {
    return `/api/v1/tailored-resume-revisions/${encodeURIComponent(revisionId)}/file?format=${format}`;
  }

  private async automationRequest<T>(method: "GET" | "POST" | "PATCH" | "DELETE", path: string, payload?: unknown): Promise<T> {
    if (isDemoModeEnabled()) {
      throw new ApiError(0, "Application automation runs with the full workspace and a local worker. The demo never applies to jobs.");
    }
    const headers: Record<string, string> = {};
    if (method !== "GET") {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before changing automation.");
      headers["X-CSRF-Token"] = csrf;
    }
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/automation${path}`, {
        method, headers, ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Reload to check whether the change was saved before retrying.");
    }
    if (!response.ok) {
      let detail = "";
      try { const body = await response.json(); detail = typeof body?.detail === "string" ? body.detail : ""; } catch { /* keep the status message */ }
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This queued application is no longer available. Reload the queue."
        : response.status === 409 ? (detail || "That action is not available for this application right now.")
        : response.status === 422 ? (detail || "Check the answer and try again.")
        : "Automation could not be saved or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    if (response.status === 204) return undefined as T;
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload the automation queue."); }
  }
  selectLatestAutomationResume(id: string, expectedRevisionId: string | null): Promise<AutomationJob> {
    return this.automationRequest("PATCH", `/${encodeURIComponent(id)}/resume`, { expected_revision_id: expectedRevisionId });
  }
  confirmManualSubmission(id: string, confirmedRevisionId: string, note: string): Promise<AutomationJob> {
    return this.automationRequest("POST", `/${encodeURIComponent(id)}/confirm-manual`, { confirmed_revision_id: confirmedRevisionId, note });
  }
  listAutomationQueue(): Promise<AutomationJobSummary[]> { return this.automationRequest("GET", "/queue"); }
  getAutomationJob(id: string): Promise<AutomationJob> { return this.automationRequest("GET", `/${encodeURIComponent(id)}`); }
  queueAutomation(jobId: string, mode: AutomationMode, tailoredRevisionId?: string, applicationDraftId?: string): Promise<AutomationJob> {
    return this.automationRequest("POST", "/queue", {
      job_id: jobId, mode,
      ...(tailoredRevisionId ? { tailored_revision_id: tailoredRevisionId } : {}),
      ...(applicationDraftId ? { application_draft_id: applicationDraftId } : {}),
    });
  }
  controlAutomation(id: string, action: "start" | "pause" | "cancel" | "approve"): Promise<AutomationJob> {
    // Approving also records your readiness confirmation for this job (the checkbox beside the button).
    if (action === "approve") {
      return this.automationRequest("POST", `/${encodeURIComponent(id)}/approve-and-confirm`,
        { authorization_reviewed: true, availability_compatible: true });
    }
    return this.automationRequest("POST", `/${encodeURIComponent(id)}/${action}`);
  }
  setAutomationMode(id: string, mode: AutomationMode): Promise<AutomationJob> {
    return this.automationRequest("PATCH", `/${encodeURIComponent(id)}/mode`, { mode });
  }
  answerAutomationQuestion(id: string, questionId: string, answerValue: string | null, saveToAnswerBank: boolean): Promise<AutomationJob> {
    return this.automationRequest("PATCH", `/${encodeURIComponent(id)}/questions/${encodeURIComponent(questionId)}`, { answer_value: answerValue, save_to_answer_bank: saveToAnswerBank });
  }
  getAutomationSettings(): Promise<AutomationSettings> { return this.automationRequest("GET", "/settings"); }
  createAutomationWorkerToken(label: string, capabilities: ("APPLY" | "REVIEW")[] = ["APPLY"]): Promise<WorkerTokenCreated> { return this.automationRequest("POST", "/worker-tokens", { label, capabilities }); }
  revokeAutomationWorkerToken(id: string): Promise<void> { return this.automationRequest("DELETE", `/worker-tokens/${encodeURIComponent(id)}`); }
  listAnswerBank(): Promise<AnswerBankEntry[]> { return this.automationRequest("GET", "/answer-bank"); }
  createAnswerBankEntry(question: string, answerValue: string): Promise<AnswerBankEntry> {
    return this.automationRequest("POST", "/answer-bank", { question, answer_value: answerValue });
  }
  deleteAnswerBankEntry(id: string): Promise<void> { return this.automationRequest("DELETE", `/answer-bank/${encodeURIComponent(id)}`); }
  automationScreenshotUrl(id: string, attemptId: string, index: number): string {
    return `/api/v1/automation/${encodeURIComponent(id)}/attempts/${encodeURIComponent(attemptId)}/screenshots/${index}`;
  }

  private async mailRequest<T>(method: "GET" | "POST" | "PATCH", path: string, payload?: unknown): Promise<T> {
    if (isDemoModeEnabled()) throw new ApiError(0, "Email updates need the full workspace. The demo never reads email.");
    const headers: Record<string, string> = {};
    if (method !== "GET") {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before changing email updates.");
      headers["X-CSRF-Token"] = csrf;
    }
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/integrations/gmail${path}`, {
        method, headers, ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(20000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Reload to check whether the change was saved before retrying.");
    }
    if (!response.ok) {
      let detail = "";
      try { const body = await response.json(); detail = typeof body?.detail === "string" ? body.detail : ""; } catch { /* keep the status message */ }
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This email update is no longer available. Reload the list."
        : response.status === 409 ? (detail || "Choose which application this email is about first.")
        : response.status === 422 ? "That text is not the expected email list. Paste the JSON block exactly as Gemini produced it (up to 100 emails)."
        : "Email updates could not be saved or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload email updates."); }
  }
  listMailProposals(): Promise<MailProposalList> { return this.mailRequest("GET", "/proposals"); }

  getAutomationReadiness(): Promise<AutomationReadiness> {
    return jsonRequest(`${this.baseUrl}/api/v1/automation/readiness`);
  }
  listProfileProposals(): Promise<ProfileProposal[]> {
    return jsonRequest(`${this.baseUrl}/api/v1/profile-updates`);
  }
  decideProfileProposal(id: string, action: "accept" | "reject"): Promise<ProfileProposal> {
    return jsonRequest(`${this.baseUrl}/api/v1/profile-updates/${encodeURIComponent(id)}/${action}`, { method: "POST" });
  }
  acceptAllProfileProposals(): Promise<{ accepted: number; failed: number }> {
    return jsonRequest(`${this.baseUrl}/api/v1/profile-updates/accept-all`, { method: "POST" });
  }
  getDiscoveryStatus(): Promise<DiscoveryStatus> {
    return jsonRequest(`${this.baseUrl}/api/v1/discovery/status`);
  }
  preparationRequestUrl(jobId: string, resumeVersionId: string, sections: string[]): string {
    const query = new URLSearchParams({ resume_version_id: resumeVersionId });
    for (const section of sections) query.append("sections", section);
    return `${this.baseUrl}/api/v1/jobs/${encodeURIComponent(jobId)}/preparation-request?${query.toString()}`;
  }
  importApplicationPackage(jobId: string, payload: ApplicationPackageImport): Promise<ApplicationDraft> {
    return jsonRequest(`${this.baseUrl}/api/v1/jobs/${encodeURIComponent(jobId)}/application-drafts/import`, { method: "POST", payload });
  }
  listDiscoveryReview(offset = 0): Promise<DiscoveryReviewList> {
    return jsonRequest(`${this.baseUrl}/api/v1/discovery/review-queue?limit=50&offset=${offset}`);
  }
  decideDiscoveryReview(pipelineJobKey: string, decision: "APPROVE" | "DISMISS"): Promise<void> {
    return jsonRequest(`${this.baseUrl}/api/v1/discovery/review-queue/${encodeURIComponent(pipelineJobKey)}/decision`,
      { method: "POST", payload: { decision } });
  }
  listAgentGrants(): Promise<AgentGrant[]> { return jsonRequest(`${this.baseUrl}/api/v1/agent-access/grants`); }
  createAgentGrant(payload: AgentGrantCreate): Promise<AgentGrantCreated> {
    return jsonRequest(`${this.baseUrl}/api/v1/agent-access/grants`, { method: "POST", payload });
  }
  revokeAgentGrant(id: string): Promise<AgentGrant> {
    return jsonRequest(`${this.baseUrl}/api/v1/agent-access/grants/${encodeURIComponent(id)}/revoke`, { method: "POST" });
  }
  listAgentGrantEvents(id: string): Promise<AgentAccessEvent[]> {
    return jsonRequest(`${this.baseUrl}/api/v1/agent-access/grants/${encodeURIComponent(id)}/events`);
  }
  prepareApplicationDraft(jobId: string, resumeVersionId: string, extraQuestions: string[] = []): Promise<ApplicationDraft> {
    return jsonRequest(`${this.baseUrl}/api/v1/jobs/${encodeURIComponent(jobId)}/application-drafts`, {
      method: "POST", payload: { resume_version_id: resumeVersionId, extra_questions: extraQuestions },
    });
  }
  listJobApplicationDrafts(jobId: string): Promise<ApplicationDraftSummary[]> {
    return jsonRequest(`${this.baseUrl}/api/v1/jobs/${encodeURIComponent(jobId)}/application-drafts`);
  }
  listApplicationDrafts(): Promise<ApplicationDraftSummary[]> { return jsonRequest(`${this.baseUrl}/api/v1/application-drafts`); }
  getApplicationDraft(id: string): Promise<ApplicationDraft> {
    return jsonRequest(`${this.baseUrl}/api/v1/application-drafts/${encodeURIComponent(id)}`);
  }
  coverLetterUrl(id: string, format: "pdf" | "docx"): string {
    return `${this.baseUrl}/api/v1/application-drafts/${encodeURIComponent(id)}/cover-letter/${format}`;
  }
  importMail(payload: MailImportRequest): Promise<MailImportResult> { return this.mailRequest("POST", "/import", payload); }
  linkMailProposal(id: string, applicationId: string | null): Promise<MailProposal> { return this.mailRequest("PATCH", `/proposals/${encodeURIComponent(id)}`, { application_id: applicationId }); }
  decideMailProposal(id: string, action: "accept" | "ignore"): Promise<MailProposal> { return this.mailRequest("POST", `/proposals/${encodeURIComponent(id)}/${action}`); }

  private async analyticsRequest<T>(path: string, query: URLSearchParams, signal?: AbortSignal): Promise<T> {
    if (isDemoModeEnabled()) throw new ApiError(0, "Analytics needs the full workspace with your tracked applications.");
    const suffix = query.toString();
    return jsonRequest<T>(`/api/v1/analytics/${path}${suffix ? `?${suffix}` : ""}`, { signal });
  }
  async getAnalytics(start: string | null, noResponseDays: number, dimension: AnalyticsDimension, signal?: AbortSignal) {
    const query = new URLSearchParams();
    if (start) query.set("start", start);
    query.set("no_response_days", String(noResponseDays));
    const withDimension = new URLSearchParams(query);
    withDimension.set("dimension", dimension);
    return this.analyticsRequest<{
      overview: AnalyticsOverview; funnel: AnalyticsFunnel; weeks: AnalyticsWeeks;
      breakdown: AnalyticsBreakdown; applications: AnalyticsApplications; timezone: string;
    }>("dashboard", withDimension, signal);
  }

  private async educationRequest<T>(method: "GET" | "POST" | "PATCH" | "DELETE", id?: string, payload?: EducationCreate | EducationUpdate): Promise<T> {
    const headers: Record<string, string> = {};
    if (method !== "GET") {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before saving or deleting.");
      headers["X-CSRF-Token"] = csrf;
    }
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/profile/education${id === undefined ? "" : `/${encodeURIComponent(id)}`}`, {
        method, headers, ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000),
      });
    } catch { throw new ApiError(0, "Unable to reach StudentSuccessful. Your edits have not been discarded. Reload to check whether the change was saved before retrying."); }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This education record is no longer available. Reload the list."
        : response.status === 422 ? "Check required fields, dates, and the GPA value, scale and inclusion setting."
        : "Education could not be saved or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    if (response.status === 204) return undefined as T;
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload education to check whether the change was saved."); }
  }

  listEducation(): Promise<Education[]> { if (isDemoModeEnabled()) return demoStore.listEducation(); return this.educationRequest("GET"); }
  createEducation(payload: EducationCreate): Promise<Education> { if (isDemoModeEnabled()) return demoStore.createEducation(payload); return this.educationRequest("POST", undefined, payload); }
  updateEducation(id: string, payload: EducationUpdate): Promise<Education> { if (isDemoModeEnabled()) return demoStore.updateEducation(id, payload); return this.educationRequest("PATCH", id, payload); }
  deleteEducation(id: string): Promise<void> { if (isDemoModeEnabled()) return demoStore.deleteEducation(id); return this.educationRequest("DELETE", id); }

  private async employmentRequest<T>(method: "GET" | "POST" | "PATCH" | "DELETE", id?: string, payload?: EmploymentCreate | EmploymentUpdate): Promise<T> {
    const headers: Record<string, string> = {};
    if (method !== "GET") {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before saving or deleting.");
      headers["X-CSRF-Token"] = csrf;
    }
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/profile/employment${id === undefined ? "" : `/${encodeURIComponent(id)}`}`, {
        method, headers, ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000),
      });
    } catch { throw new ApiError(0, "Unable to reach StudentSuccessful. Your edits have not been discarded. Reload to check whether the change was saved before retrying."); }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This employment record is no longer available. Reload the list."
        : response.status === 422 ? "Check required fields and dates. Non-current employment requires an end date; end date cannot precede start date."
        : "Employment could not be saved or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    if (response.status === 204) return undefined as T;
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload employment to check whether the change was saved."); }
  }

  listEmployment(): Promise<Employment[]> { if (isDemoModeEnabled()) return demoStore.listEmployment(); return this.employmentRequest("GET"); }
  createEmployment(payload: EmploymentCreate): Promise<Employment> { if (isDemoModeEnabled()) return demoStore.createEmployment(payload); return this.employmentRequest("POST", undefined, payload); }
  updateEmployment(id: string, payload: EmploymentUpdate): Promise<Employment> { if (isDemoModeEnabled()) return demoStore.updateEmployment(id, payload); return this.employmentRequest("PATCH", id, payload); }
  deleteEmployment(id: string): Promise<void> { if (isDemoModeEnabled()) return demoStore.deleteEmployment(id); return this.employmentRequest("DELETE", id); }

  private async workAuthorizationRequest<T>(method: "GET" | "POST" | "PATCH" | "DELETE", id?: string, payload?: WorkAuthorizationCreate | WorkAuthorizationUpdate): Promise<T> {
    const headers: Record<string, string> = {};
    if (method !== "GET") {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before saving or deleting.");
      headers["X-CSRF-Token"] = csrf;
    }
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1/profile/work-authorizations${id === undefined ? "" : `/${encodeURIComponent(id)}`}`, {
        method, headers, ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000),
      });
    } catch { throw new ApiError(0, "Unable to reach StudentSuccessful. Your edits have not been discarded. Reload to check whether the change was saved before retrying."); }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This work authorization record is no longer available. Reload the list."
        : response.status === 409 ? "You already have a record for this country. Edit that record or choose another country."
        : response.status === 422 ? "Check the two-letter country code, status, sponsorship answers and notes (255 characters maximum)."
        : "Work authorization could not be saved or loaded. Please try again.";
      throw new ApiError(response.status, message);
    }
    if (response.status === 204) return undefined as T;
    try { return await response.json() as T; }
    catch { throw new ApiError(response.status, "Unexpected response. Reload work authorization to check whether the change was saved."); }
  }

  listWorkAuthorizations(): Promise<WorkAuthorization[]> { if (isDemoModeEnabled()) return demoStore.listWorkAuthorizations(); return this.workAuthorizationRequest("GET"); }
  createWorkAuthorization(payload: WorkAuthorizationCreate): Promise<WorkAuthorization> { if (isDemoModeEnabled()) return demoStore.createWorkAuthorization(payload); return this.workAuthorizationRequest("POST", undefined, payload); }
  updateWorkAuthorization(id: string, payload: WorkAuthorizationUpdate): Promise<WorkAuthorization> { if (isDemoModeEnabled()) return demoStore.updateWorkAuthorization(id, payload); return this.workAuthorizationRequest("PATCH", id, payload); }
  deleteWorkAuthorization(id: string): Promise<void> { if (isDemoModeEnabled()) return demoStore.deleteWorkAuthorization(id); return this.workAuthorizationRequest("DELETE", id); }

  private async preferenceRequest<T>(path: string, payload?: Preferences): Promise<T> {
    const headers: Record<string, string> = {};
    if (payload !== undefined) {
      const csrf = readCsrfCookie();
      if (!csrf) throw new ApiError(403, "Your security cookie is missing. Please log in again before saving.");
      headers["X-CSRF-Token"] = csrf; headers["Content-Type"] = "application/json";
    }
    let response: Response;
    try { response = await fetch(`/api/v1/${path}`, { method: payload === undefined ? "GET" : "PUT", headers,
      ...(payload === undefined ? {} : { body: JSON.stringify(payload) }), credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(10000) }); }
    catch { throw new ApiError(0, "Unable to reach StudentSuccessful. Your selections remain in the form. Reload to check whether saving succeeded before retrying."); }
    if (!response.ok) throw new ApiError(response.status, response.status === 401 ? "Your session has ended. Please log in again."
      : response.status === 403 ? "Saving could not be authorized. Please log in again."
      : response.status === 422 ? "Check your selections and custom values. A catalog choice may no longer exist or custom values may be duplicated."
      : "Preferences or catalogs could not be loaded or saved. Please try again.");
    try { return await response.json() as T; } catch { throw new ApiError(response.status, "Unexpected response. Reload to check saved preferences."); }
  }

  getPreferences(): Promise<Preferences> { if (isDemoModeEnabled()) return demoStore.getPreferences(); return this.preferenceRequest("preferences"); }
  replacePreferences(payload: Preferences): Promise<Preferences> { if (isDemoModeEnabled()) return demoStore.replacePreferences(payload); return this.preferenceRequest("preferences", payload); }
  listRoles(params: NonNullable<paths["/api/v1/catalog/roles"]["get"]["parameters"]["query"]> = {}): Promise<CatalogItem[]> {
    if (isDemoModeEnabled()) return demoStore.listRoles();
    const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== undefined && value !== null).map(([key, value]) => [key, String(value)]));
    return this.preferenceRequest(`catalog/roles${query.size ? `?${query}` : ""}`);
  }
  listSkills(params: NonNullable<paths["/api/v1/catalog/skills"]["get"]["parameters"]["query"]> = {}): Promise<CatalogItem[]> {
    if (isDemoModeEnabled()) return demoStore.listSkills();
    const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== undefined && value !== null).map(([key, value]) => [key, String(value)]));
    return this.preferenceRequest(`catalog/skills${query.size ? `?${query}` : ""}`);
  }
  listCompanies(params: NonNullable<paths["/api/v1/catalog/companies"]["get"]["parameters"]["query"]> = {}): Promise<CatalogItem[]> {
    if (isDemoModeEnabled()) return demoStore.listCompanies();
    const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== undefined && value !== null).map(([key, value]) => [key, String(value)]));
    return this.preferenceRequest(`catalog/companies${query.size ? `?${query}` : ""}`);
  }
  listLocations(params: NonNullable<paths["/api/v1/catalog/locations"]["get"]["parameters"]["query"]> = {}): Promise<CatalogLocation[]> {
    if (isDemoModeEnabled()) return demoStore.listLocations();
    const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== undefined && value !== null).map(([key, value]) => [key, String(value)]));
    return this.preferenceRequest(`catalog/locations${query.size ? `?${query}` : ""}`);
  }
  listIndustries(): Promise<CatalogItem[]> { if (isDemoModeEnabled()) return demoStore.listIndustries(); return this.preferenceRequest("catalog/industries"); }

  private async applicationRequest<T>(
    method: "GET" | "POST" | "PATCH",
    path = "",
    payload?: ApplicationCreate | ApplicationUpdate,
  ): Promise<T> {
    const csrf = method === "GET" ? undefined : readCsrfCookie();
    if (method !== "GET" && !csrf) {
      throw new ApiError(403, "Your security cookie is missing. Please log in again before tracking an application.");
    }
    const headers: Record<string, string> = {};
    if (csrf) headers["X-CSRF-Token"] = csrf;
    if (payload !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch("/api/v1/applications" + path, {
        method,
        headers,
        ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
        credentials: "same-origin",
        cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
    } catch {
      throw new ApiError(0, "Unable to reach StudentSuccessful. Reload to confirm your application tracking.");
    }
    if (!response.ok) {
      const message = response.status === 401 ? "Your session has ended. Please log in again."
        : response.status === 403 ? "This application change could not be authorized. Please log in again and retry."
        : response.status === 404 ? "This application is no longer available."
        : response.status === 409 ? "This application changed elsewhere. Refresh and try again."
        : response.status === 422 ? "Check the application date, status, and concise notes."
        : "Application tracking could not be saved. Please try again.";
      throw new ApiError(response.status, message);
    }
    try {
      return await response.json() as T;
    } catch {
      throw new ApiError(response.status, "Unexpected response. Reload Applications to confirm the change.");
    }
  }

  listApplications(status?: ApplicationFilterStatus): Promise<Application[]> {
    if (isDemoModeEnabled()) return demoStore.listApplications(status);
    const query = status && status !== "ALL" ? "?status=" + encodeURIComponent(status) : "";
    return this.applicationRequest<{ items: Application[] }>("GET", query).then((result) => result.items);
  }
  createApplication(payload: ApplicationCreate): Promise<Application> {
    if (isDemoModeEnabled()) return demoStore.createApplication(payload);
    return this.applicationRequest<Application>("POST", "", payload);
  }
  getApplication(id: string): Promise<Application> {
    if (isDemoModeEnabled()) return demoStore.getApplication(id);
    return this.applicationRequest<Application>("GET", "/" + encodeURIComponent(id));
  }
  getApplicationStages(id: string): Promise<ApplicationStages> {
    if (isDemoModeEnabled()) return demoStore.getApplication(id).then(demoStages);
    return jsonRequest(`${this.baseUrl}/api/v1/applications/${encodeURIComponent(id)}/stages`);
  }
  updateApplication(id: string, payload: ApplicationUpdate): Promise<Application> {
    if (isDemoModeEnabled()) return demoStore.updateApplication(id, payload);
    return this.applicationRequest<Application>("PATCH", "/" + encodeURIComponent(id), payload);
  }

  async getHealthLive(): Promise<HealthLiveResponse> {
    if (isDemoModeEnabled()) return demoStore.getHealthLive();
    const res = await fetch(`${this.baseUrl}/health/live`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
    });
    if (!res.ok) {
      throw new Error(`Health live check failed: ${res.status} ${res.statusText}`);
    }
    return (await res.json()) as HealthLiveResponse;
  }

  async getHealthReady(): Promise<HealthReadyResponse> {
    if (isDemoModeEnabled()) return demoStore.getHealthReady();
    const res = await fetch(`${this.baseUrl}/health/ready`, {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
    });
    if (!res.ok && res.status !== 503) {
      throw new Error(`Health ready check request failed: ${res.status} ${res.statusText}`);
    }
    return (await res.json()) as HealthReadyResponse;
  }
}

export const apiClient = new ApiClient();


/** Demo mode has no email history: derive a plausible one from the tracked status only. */
function demoStages(application: Application): ApplicationStages {
  const path: Record<string, string[]> = {
    APPLIED: ["APPLIED"], INTERVIEW: ["APPLIED", "R1"], OFFER: ["APPLIED", "R1", "R2", "OFFER"],
    REJECTED: ["APPLIED"], WITHDRAWN: ["APPLIED"],
  };
  const reached = path[application.current_status] ?? ["APPLIED"];
  const at = application.applied_at ?? new Date().toISOString();
  return {
    application_id: application.id, reached, highest_stage: reached[reached.length - 1],
    events: reached.map((stage) => ({ id: `${application.id}-${stage}`, stage, phase: null, rejection_stage: null,
      occurred_at: at, source: "MANUAL", note: null })),
  };
}
