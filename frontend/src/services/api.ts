import axios from "axios";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000/api";

export const api = axios.create({ baseURL: API_BASE });

// ── Interceptors ────────────────────────────────────────────

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem("access_token");
      localStorage.removeItem("refresh_token");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

// ═════════════════════════════════════════════════════════════
// Types — mirror backend Pydantic schemas
// ═════════════════════════════════════════════════════════════

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  /** "candidate" | "recruiter" | "admin" — returned by login so the UI can route by role. */
  role?: string | null;
}

export interface ResumeUploadResponse {
  resume_id: string;
  parsed_data: Record<string, unknown>;
  file_path: string;
  parse_error: boolean;
}

export interface ResumeSummary {
  resume_id: string;
  name: string;
  // "resume" for an uploaded resume, "declared" for a profile typed by a candidate who has
  // no resume yet (Phase 9, task 10). Left out by an older server: read it as "resume".
  source?: string;
  ats_score: number | null;
  created_at: string;
}

export interface ResumeDetail {
  resume_id: string;
  parsed_data: Record<string, unknown>;
  // null for a declared profile, which has no file
  file_path: string | null;
  source?: string;
  ats_score: number | null;
  created_at: string;
}

/** One line of education in a declared profile. Every part is optional. */
export interface DeclaredEducation {
  institution?: string;
  degree?: string;
  field?: string;
}

/** The body of POST /candidate/profile. Only `skills` is required. */
export interface ProfileCreateRequest {
  skills: string[];
  name?: string;
  /** Years of work that count towards the role, 0 to 60. 0 for a fresher. */
  experience_years?: number;
  education?: DeclaredEducation[];
  certifications?: string[];
}

export interface ProfileCreateResponse {
  resume_id: string;
  parsed_data: Record<string, unknown>;
  source: string;
}

export interface JDCreateRequest {
  title: string;
  raw_text: string;
}

export interface JDUploadResponse {
  jd_id: string;
  parsed_data: Record<string, unknown>;
  parse_error: boolean;
}

export interface JDSummary {
  jd_id: string;
  title: string;
  created_at: string;
}

export interface ATSScoreResponse {
  resume_id: string;
  jd_id: string;
  // What was scored: "resume", or "declared" for a profile typed by the candidate (then
  // formatting and job titles are not part of the score). Left out by an older server.
  basis?: string;
  ats_score: number;
  matching_keywords: string[];
  missing_keywords: string[];
  formatting_issues: string[];
  recommendations: string[];
  summary: string | null;
}

export interface SkillGapResponse {
  resume_id: string;
  jd_id: string;
  missing_skills: string[];
  matching_skills: string[];
  gap_percentage: number;
}

// One reviewed page behind an answer (the backend's SourceItem).
export interface SourceItem {
  title: string;
  url: string;
  licence: string;
  attribution: string; // the credit line to show next to the link
}

// A resource inside a plan week. `url` is empty for a general suggestion with no page.
export interface PlanResource {
  title: string;
  url?: string;
  type?: string;
}

export interface RoadmapWeek {
  week: number;
  topic: string;
  // What sort of learning the week is: skill, tool, soft_skill, certification or
  // domain_knowledge. Left out by an older server.
  kind?: string;
  goal?: string | null;
  tasks: string[];
  resources: PlanResource[];
  estimated_hours: number | null;
}

/** What the learning plan request can be shaped with. Both are optional. */
export interface LearningPlanOptions {
  /** The most hours a week the candidate can give (a whole number, 2 to 40). */
  hoursPerWeek?: number | null;
  /** Keep the plan to free resources. Leave out for the server's default (on). */
  freeOnly?: boolean;
}

/**
 * The query of GET /candidate/learning-plan. Only what was chosen is sent, so a call with
 * no options is the request the app has always made. A number that is not a whole number
 * is left out; the range is the server's to check (a 422).
 */
export function buildPlanParams(
  resumeId: string,
  jdId: string,
  options: LearningPlanOptions = {},
): Record<string, string | number | boolean> {
  const params: Record<string, string | number | boolean> = {
    resume_id: resumeId,
    jd_id: jdId,
  };
  const hours = options.hoursPerWeek;
  if (typeof hours === "number" && Number.isInteger(hours)) {
    params.hours_per_week = hours;
  }
  if (typeof options.freeOnly === "boolean") {
    params.free_only = options.freeOnly;
  }
  return params;
}

export interface LearningPlanResponse {
  resume_id: string;
  jd_id: string;
  target_role: string | null;
  // The settings the plan was made with, and its totals (Phase 9, task 9). The server
  // always sends them; they are optional here so an older server still type-checks.
  role_family?: string | null;
  total_weeks?: number;
  total_hours?: number;
  hours_per_week?: number | null;
  free_only?: boolean;
  weeks: RoadmapWeek[];
  summary: string | null;
  // The reviewed pages the plan links to. `notice` is set when it rests on none.
  sources: SourceItem[];
  notice: string | null;
}

// ── Interview (Phase 4) ─────────────────────────────────────

export interface InterviewMessage {
  role: "interviewer" | "candidate";
  content: string;
}

/**
 * How an interview was set up (Phase 9, task 5): the choices that were made, with the
 * names understood and the rest filled in. The ids are the ones of the registries; the
 * labels are what to show.
 */
export interface InterviewConfig {
  role_family: string;
  role_family_label: string;
  level: string;
  level_label: string;
  interview_type: string;
  interview_type_label: string;
  max_questions: number;
  /** About how long the interview takes. */
  minutes: number;
  language: string;
  /** Whether the candidate planned to speak. It only records the plan: it switches nothing on. */
  voice: boolean;
}

export interface InterviewStartResponse {
  session_id: string;
  question: string;
  question_number: number;
  max_questions: number;
  // Reviewed pages the opening question drew on. `notice` is set when it drew on none.
  // The backend also saves them, so the chat screen reads them from the session.
  sources: SourceItem[];
  notice: string | null;
  /** How the interview was set up. */
  config?: InterviewConfig | null;
}

export interface InterviewRespondResponse {
  question: string;
  session_complete: boolean;
  question_number: number;
  max_questions: number;
}

export interface InterviewSession {
  session_id: string;
  company: string;
  role: string;
  messages: InterviewMessage[];
  question_number: number;
  max_questions: number;
  session_complete: boolean;
  feedback_ready: boolean;
  // What the opening question was based on, saved when the interview started.
  // Empty (and no notice) for interviews created before these were saved.
  sources: SourceItem[];
  notice: string | null;
  /** How the interview was set up. Null (or missing) for an interview from before set-ups. */
  config?: InterviewConfig | null;
}

// ── The choices of the interview set-up (Phase 9, task 8) ────────────────────

/** A role family that can be chosen. `id` is what to send as `role_family`. */
export interface InterviewFamilyOption {
  id: string;
  label: string;
  /** "technical" or "non_technical". */
  track: string;
  description: string;
  /** Typical job titles in this family. */
  example_roles: string[];
}

/** A seniority level that can be chosen. `id` is what to send as `level`. */
export interface InterviewLevelOption {
  id: string;
  label: string;
  years_min: number;
  /** Null means "and above". */
  years_max: number | null;
}

/** How many questions an interview type allows, and how many it asks if nothing is chosen. */
export interface InterviewQuestionRange {
  minimum: number;
  default: number;
  maximum: number;
}

/** An interview type that can be chosen. `id` is what to send as `interview_type`. */
export interface InterviewTypeOption {
  id: string;
  label: string;
  description: string;
  /** "conversation", or "panel" when several named interviewers take turns. */
  delivery: string;
  /** What the interview looks at, in plain phrases. */
  focus: string[];
  /** About how long it takes. */
  minutes: number;
  questions: InterviewQuestionRange;
  /** Advice only: any type can be chosen with any family and level. */
  recommended_families: string[];
  recommended_levels: string[];
}

export interface InterviewLanguageOption {
  id: string;
  label: string;
}

/** GET /candidate/interview/options: everything the start request accepts. */
export interface InterviewOptions {
  families: InterviewFamilyOption[];
  levels: InterviewLevelOption[];
  interview_types: InterviewTypeOption[];
  languages: InterviewLanguageOption[];
  /** The set-up of a request that chooses nothing. Its family and type mean "no choice". */
  defaults: InterviewConfig;
}

export interface SuggestedChoice {
  id: string;
  label: string;
}

/** GET /candidate/interview/suggest: what a typed role most likely means. Advice only. */
export interface InterviewSuggestion {
  role_family: SuggestedChoice | null;
  level: SuggestedChoice | null;
}

/**
 * The optional choices of POST /candidate/interview/start. A field that is left out (or
 * undefined or null) is not sent, and the server fills it in.
 */
export interface InterviewStartChoices {
  role_family?: string | null;
  level?: string | null;
  interview_type?: string | null;
  max_questions?: number | null;
  language?: string | null;
  voice?: boolean | null;
}

/** One dimension of the rubric an interview was scored by (Phase 9, task 6). */
export interface RubricDimension {
  /** The key of this dimension in `scores`. */
  key: string;
  /** What to call it in a list. */
  label: string;
  /** What to call it beside an axis of a chart: 16 characters at most. */
  short: string;
  /** How much it counts in `overall_score` (the weights of a rubric add up to 1). */
  weight: number;
}

/** How an interview was scored: which rubric and version, and its dimensions in order. */
export interface FeedbackRubric {
  id: string;
  version: number;
  /** The id and version joined, for example `technical-v1`. */
  ref: string;
  dimensions: RubricDimension[];
}

export interface InterviewFeedback {
  /**
   * One score (0 to 10) for each dimension of `rubric`. Do not assume which keys there
   * are: read them from `rubric.dimensions`. Feedback with no `rubric` has the four
   * fixed keys `communication`, `technical_knowledge`, `problem_solving` and `confidence`.
   */
  scores: Record<string, number>;
  overall_score: number;
  strengths: string[];
  improvements: string[];
  summary: string | null;
  parse_error: boolean;
  /** How the spoken answers were delivered. Null (or missing) when nothing was spoken. */
  delivery?: DeliveryReport | null;
  /** How it was scored. Null (or missing) for feedback from before rubrics. */
  rubric?: FeedbackRubric | null;
}

/**
 * How one spoken answer, or all of them together, was delivered (Phase 8, task 10).
 * Numbers for the candidate to read: they are never part of a score. They come from word
 * times that Whisper estimates, so they are approximate.
 */
export interface DeliveryNumbers {
  /** Words said. */
  words: number;
  /** From the first word to the last, in seconds. */
  speaking_seconds: number;
  /** Words a minute. Null when there is too little speech to say (under 10 words or 5 s). */
  pace_wpm: number | null;
  /** Filler words by name, for example { um: 3, "you know": 1 }. English only, and a lower bound. */
  fillers: Record<string, number>;
  filler_count: number;
  /** Fillers for every 100 words. Null when there are no words. */
  filler_per_100: number | null;
  /** Gaps of at least 1.5 seconds between two words. */
  long_pauses: number;
  longest_pause_seconds: number | null;
}

export interface DeliveryAnswer extends DeliveryNumbers {
  /** Which answer of the interview this is (1 is the first). */
  answer: number;
}

export interface DeliveryReport {
  answers_spoken: number;
  answers_total: number;
  /** All the spoken answers added together. */
  overall: DeliveryNumbers;
  /** One item for each spoken answer, in order. */
  per_answer: DeliveryAnswer[];
}

// ── Voice (Phase 8) ─────────────────────────────────────────

/** GET /candidate/voice/config: what the server lets the app do with voice. */
export interface VoiceConfig {
  /** False when the server switched voice off: hide the voice controls. */
  enabled: boolean;
  /** Which voice reads the questions: the browser's own, or a clip from the server. */
  tts_provider: "browser" | "orpheus";
  /** The longest recording the server accepts, in seconds. */
  max_recording_seconds: number;
  /** Whether this candidate has agreed to being recorded (Phase 8, task 12). */
  consent: VoiceConsent;
}

/**
 * Where this candidate stands on voice recording. The server decides: `given` is true only
 * when the candidate agreed to the version that is in force now.
 */
export interface VoiceConsent {
  /** True when the candidate agreed to `version`, the wording in force now. */
  given: boolean;
  /** The wording in force now. Send it back when the candidate agrees. */
  version: string;
  /** When they agreed (UTC, ISO 8601). Null when they have not, or withdrew. */
  accepted_at: string | null;
  /** True when they agreed to an older wording, so they are asked again. */
  outdated: boolean;
}

/** What a spoken answer is sent as. `VoiceRecording` from useVoiceRecorder fits it. */
export interface TranscribeUpload {
  /** The audio exactly as the browser recorded it. */
  blob: Blob;
  /** The recording's own type, e.g. "audio/webm;codecs=opus". */
  contentType: string;
  /** Seconds between start and stop. Lets the server reserve the right amount of quota. */
  durationSeconds: number;
}

/** POST /candidate/interview/{id}/transcribe: the words that were said. Nothing is saved. */
export interface TranscribeResponse {
  /** What was said. Never empty. The candidate edits it before sending it as an answer. */
  text: string;
  /** Length of the recording as the speech service measured it. */
  audio_seconds: number | null;
  /** What this user can still use now; null when the server could not read its counters. */
  remaining: { requests: number; seconds: number } | null;
  /**
   * Names the delivery numbers the server kept for this recording. Send it back with the
   * answer (respondToInterview's `voiceClips`). Null or missing: nothing was kept, and
   * the answer is simply not measured.
   */
  clip_id?: string | null;
}

/** The longest clip id the server accepts, and how many it takes for one answer. */
export const MAX_CLIP_ID_LENGTH = 64;
export const MAX_VOICE_CLIPS = 10;

/** How long to wait for a transcript. A 120 s recording is a few MB, then Whisper is fast. */
export const TRANSCRIBE_TIMEOUT_MS = 60_000;

// ── Recruiter (Phase 5) ─────────────────────────────────────

export interface RankCandidatesRequest {
  /** Return only the best N candidates (1-100). Omit for everyone. */
  top_n?: number;
}

/** rank and the scores are null when a candidate could not be scored. */
export interface CandidateRankingItem {
  rank: number | null;
  candidate_id: string;
  resume_id: string | null;
  name: string | null;
  match_score: number | null;
  skill_match: number | null;
  experience_match: number | null;
  semantic_match: number | null;
  semantic_available: boolean;
  matching_skills: string[];
  missing_skills: string[];
  matching_preferred: string[];
  summary: string | null;
  interview_score: number | null;
}

export interface CandidateRankingResponse {
  jd_id: string;
  jd_title: string | null;
  total_candidates: number;
  ranked_candidates: CandidateRankingItem[];
}

export interface RecruiterQuestion {
  question: string;
  category: string;
  difficulty: string;
  rationale: string | null;
}

export interface RecruiterQuestionsResponse {
  jd_id: string;
  candidate_id: string;
  questions: RecruiterQuestion[];
  parse_error: boolean;
}

export type HiringVerdict = "HIRE" | "CONSIDER" | "REJECT";

export interface HiringRecommendationResponse {
  jd_id: string;
  candidate_id: string;
  recommendation: HiringVerdict;
  confidence: number;
  combined_score: number | null;
  match_score: number | null;
  interview_score: number | null;
  flags: string[];
  reasoning: string;
  strengths: string[];
  risks: string[];
  reasoning_source: "llm" | "template";
  /** English text for API clients; the screen shows its own translated notice. */
  decision_support_notice: string;
}

// ═════════════════════════════════════════════════════════════
// Auth
// ═════════════════════════════════════════════════════════════

export const authAPI = {
  register: (data: { email: string; password: string; role: string }) =>
    api.post("/auth/register", data),

  login: (email: string, password: string) =>
    api.post<LoginResponse>(
      "/auth/login",
      new URLSearchParams({ username: email, password }),
      { headers: { "Content-Type": "application/x-www-form-urlencoded" } }
    ),

  logout: (token: string) => api.post("/auth/logout", { token }),

  refresh: (refreshToken: string) =>
    api.post("/auth/refresh", { refresh_token: refreshToken }),
};

// ═════════════════════════════════════════════════════════════
// Candidate
// ═════════════════════════════════════════════════════════════

/**
 * The body of POST /candidate/interview/start. `role` is always sent; `company` only when
 * it has text; each choice only when it was made. `voice: false` and `max_questions: 0`
 * are choices (the server then refuses the zero), so only undefined and null are left out.
 */
export function buildStartBody(
  company: string | null | undefined,
  role: string,
  choices: InterviewStartChoices = {},
): Record<string, string | number | boolean> {
  const body: Record<string, string | number | boolean> = {};
  const name = typeof company === "string" ? company.trim() : "";
  if (name !== "") body.company = name;
  body.role = role.trim();
  for (const [key, value] of Object.entries(choices)) {
    if (value === undefined || value === null) continue;
    if (typeof value === "string" && value.trim() === "") continue;
    body[key] = typeof value === "string" ? value.trim() : value;
  }
  return body;
}

export const candidateAPI = {
  // Resumes
  uploadResume: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.post<ResumeUploadResponse>("/candidate/resume/upload", form);
  },

  /**
   * Saves a profile typed by a candidate who has no resume yet. Build the body with
   * `checkProfile` (candidate/profileModel.ts), which applies the server's limits first.
   */
  createProfile: (body: ProfileCreateRequest) =>
    api.post<ProfileCreateResponse>("/candidate/profile", body),

  listResumes: () => api.get<ResumeSummary[]>("/candidate/resumes"),

  getResume: (resumeId: string) =>
    api.get<ResumeDetail>(`/candidate/resume/${resumeId}`),

  // JDs
  createJD: (data: JDCreateRequest) =>
    api.post<JDUploadResponse>("/candidate/jd", data),

  listJDs: () => api.get<JDSummary[]>("/candidate/jds"),

  // Analysis
  getATSScore: (resumeId: string, jdId: string) =>
    api.get<ATSScoreResponse>("/candidate/ats-score", {
      params: { resume_id: resumeId, jd_id: jdId },
    }),

  getSkillGap: (resumeId: string, jdId: string) =>
    api.get<SkillGapResponse>("/candidate/skill-gap", {
      params: { resume_id: resumeId, jd_id: jdId },
    }),

  getLearningPlan: (
    resumeId: string,
    jdId: string,
    options: LearningPlanOptions = {},
  ) =>
    api.get<LearningPlanResponse>("/candidate/learning-plan", {
      params: buildPlanParams(resumeId, jdId, options),
    }),

  // Interview (Phase 4)
  /**
   * Starts an interview. With only `company` and `role` the body is what it has always
   * been. `company` may be left out (null, undefined or blank): the interviewer then speaks
   * of "the company". `choices` are the optional fields of the set-up.
   */
  startInterview: (
    company: string | null | undefined,
    role: string,
    choices: InterviewStartChoices = {},
  ) =>
    api.post<InterviewStartResponse>(
      "/candidate/interview/start",
      buildStartBody(company, role, choices),
    ),

  /** The choices of the set-up screen: families, levels, interview types, languages. */
  getInterviewOptions: () =>
    api.get<InterviewOptions>("/candidate/interview/options"),

  /**
   * The role family and level that a typed role most likely means. Advice for the screen
   * to pre-fill. Each call counts toward the rate limit, so ask only after the person
   * stops typing. `signal` lets the caller give up on a call that is no longer wanted.
   */
  suggestInterview: (role: string, signal?: AbortSignal) =>
    api.get<InterviewSuggestion>("/candidate/interview/suggest", {
      params: { role },
      signal,
    }),

  getInterviewSession: (sessionId: string) =>
    api.get<InterviewSession>(`/candidate/interview/${sessionId}`),

  /**
   * Sends one answer. `voiceClips` are the `clip_id`s of the recordings it was spoken in
   * (from transcribeAnswer): the server looks up their delivery numbers. A typed answer
   * leaves them out, and then the body is just `{ response }`, as before.
   */
  respondToInterview: (sessionId: string, response: string, voiceClips: string[] = []) =>
    api.post<InterviewRespondResponse>(
      `/candidate/interview/${sessionId}/respond`,
      voiceClips.length > 0 ? { response, voice_clips: voiceClips } : { response }
    ),

  getInterviewFeedback: (sessionId: string) =>
    api.get<InterviewFeedback>(`/candidate/interview/${sessionId}/feedback`),

  // Voice (Phase 8)
  getVoiceConfig: () => api.get<VoiceConfig>("/candidate/voice/config"),

  /**
   * The candidate agrees to being recorded. `version` is the wording they were shown (from
   * getVoiceConfig). A 409 "consent_version_changed" means the wording changed since: ask
   * the server again, and show the new wording. Errors are read with voiceError.
   */
  giveVoiceConsent: (version: string) =>
    api.post<VoiceConsent>("/candidate/voice/consent", { version }),

  /**
   * The candidate takes the agreement back. Recordings stop being accepted from now on;
   * answers already saved stay. Safe to repeat.
   */
  withdrawVoiceConsent: () => api.delete<VoiceConsent>("/candidate/voice/consent"),

  /**
   * Turns one spoken answer into text. The recording is the raw request body (not
   * multipart): its own type is the Content-Type and its length goes in X-Audio-Duration.
   * The text is only returned: the candidate edits it and sends it through
   * respondToInterview. Nothing is saved, and the audio is not stored by the server.
   * Errors are read with voiceError. `signal` lets the caller give up on a slow call.
   */
  transcribeAnswer: (sessionId: string, upload: TranscribeUpload, signal?: AbortSignal) => {
    const headers: Record<string, string> = {
      "Content-Type": upload.contentType || upload.blob.type,
    };
    if (Number.isFinite(upload.durationSeconds) && upload.durationSeconds > 0) {
      headers["X-Audio-Duration"] = String(upload.durationSeconds);
    }
    return api.post<TranscribeResponse>(
      `/candidate/interview/${sessionId}/transcribe`,
      upload.blob,
      { headers, signal, timeout: TRANSCRIBE_TIMEOUT_MS }
    );
  },

  /**
   * One interviewer question as a WAV clip (only when the server uses Orpheus).
   * `messageIndex` is the question's place in the session's messages; leave it out
   * for the latest question. The text is never sent: the server reads it from the
   * caller's own interview. `signal` lets the caller give up on a slow clip.
   */
  speakQuestion: (sessionId: string, messageIndex?: number, signal?: AbortSignal) =>
    api.post<Blob>(
      `/candidate/interview/${sessionId}/speak`,
      messageIndex === undefined ? undefined : { message_index: messageIndex },
      { responseType: "blob", signal }
    ),
};

// ═════════════════════════════════════════════════════════════
// Recruiter (Phase 5) — every route needs the "recruiter" role
// ═════════════════════════════════════════════════════════════

export const recruiterAPI = {
  uploadJD: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.post<JDUploadResponse>("/recruiter/jd/upload", form);
  },

  listJDs: () => api.get<JDSummary[]>("/recruiter/jds"),

  // POST: it runs the matching + ranking pipeline (not a plain read).
  rankCandidates: (jdId: string, topN?: number) =>
    api.post<CandidateRankingResponse>(
      `/recruiter/jd/${jdId}/rank-candidates`,
      topN ? ({ top_n: topN } satisfies RankCandidatesRequest) : {}
    ),

  getQuestions: (jdId: string, candidateId: string) =>
    api.get<RecruiterQuestionsResponse>(
      `/recruiter/jd/${jdId}/questions/${candidateId}`
    ),

  getRecommendation: (jdId: string, candidateId: string) =>
    api.get<HiringRecommendationResponse>(
      `/recruiter/jd/${jdId}/recommendation/${candidateId}`
    ),
};

// ═════════════════════════════════════════════════════════════
// Admin (Phase 9, task 15) — needs the "admin" role
// ═════════════════════════════════════════════════════════════

/** How well a cell of the coverage matrix is covered. */
export type CoverageStatus = "ok" | "thin" | "gap" | "not_needed";

export interface CoverageSummary {
  /** The number of documents a cell needs to be "ok". */
  minimum: number;
  total_cells: number;
  /** The cells a type is usually asked for: only these are judged. */
  recommended_cells: number;
  ok: number;
  thin: number;
  gap: number;
  not_needed: number;
  counted_docs: number;
  expired_docs: number;
  ignored_rows: number;
}

/** One role family and one interview type. */
export interface CoverageCell {
  family: string;
  type: string;
  content_types: string[];
  /** The type is usually asked for this family. Other cells are counted, not judged. */
  recommended: boolean;
  docs: number;
  /** The same count in the "general" set, which retrieval falls back to. */
  fallback_docs: number;
  status: CoverageStatus;
  /** Other types with exactly the same content types. */
  shares_with: string[];
}

/** One thing to ingest: types that share content types are listed together. */
export interface CoverageGap {
  family: string;
  types: string[];
  content_types: string[];
  docs: number;
  fallback_docs: number;
  status: "thin" | "gap";
}

/** The body of GET /admin/knowledge/coverage. */
export interface KnowledgeCoverage {
  summary: CoverageSummary;
  families: string[];
  types: string[];
  cells: CoverageCell[];
  /** Most urgent first. */
  gaps: CoverageGap[];
}

export const adminAPI = {
  /** `minimum` is 1 to 100; left out, the server uses 3. */
  getKnowledgeCoverage: (minimum?: number) =>
    api.get<KnowledgeCoverage>("/admin/knowledge/coverage", {
      params: minimum === undefined ? undefined : { minimum },
    }),
};