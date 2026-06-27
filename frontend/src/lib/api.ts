export type User = {
  id: string;
  name: string;
  email: string;
  created_at: string;
};

export type AuthResponse = {
  access_token: string;
  token_type: string;
  user: User;
};

export type ClipCandidate = {
  id: string;
  start: number;
  end: number;
  text: string;
  score: number;
  reasons?: string[];
  title?: string;
  caption?: string;
  hashtags?: string[];
  metadata?: {
    upload?: ClipUpload;
    upload_text?: string;
  };
};

export type ClipUpload = {
  title?: string;
  caption?: string;
  hashtags?: string[];
  text?: string;
};

export type ClipManifest = {
  run_dir?: string;
  clips_ready?: number;
  clips_total?: number;
  selected_candidates?: ClipCandidate[];
  clips?: Array<{
    video_path?: string;
    subtitle_path?: string;
    upload_text_path?: string;
    candidate?: ClipCandidate;
  }>;
};

export type ClipJob = {
  id: string;
  youtube_url: string;
  status: "queued" | "running" | "succeeded" | "failed";
  error?: string;
  run_dir?: string;
  manifest?: ClipManifest;
  progress_percent: number;
  progress_stage: string;
  created_at: string;
  updated_at: string;
  started_at?: string;
  completed_at?: string;
};

type ApiEnvelope<T> = {
  data?: T;
  error?: {
    code: string;
    message: string;
  };
};

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8080/api/v1";

export function saveToken(token: string) {
  window.localStorage.setItem("clipper_access_token", token);
}

export function getToken() {
  if (typeof window === "undefined") {
    return "";
  }
  return window.localStorage.getItem("clipper_access_token") ?? "";
}

export function clearToken() {
  window.localStorage.removeItem("clipper_access_token");
}

export async function register(input: {
  name: string;
  email: string;
  password: string;
}) {
  return apiRequest<AuthResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function login(input: { email: string; password: string }) {
  return apiRequest<AuthResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function me(token: string) {
  return apiRequest<User>("/me", {
    headers: authHeaders(token),
  });
}

export async function createClipJob(
  token: string,
  input: {
    youtube_url: string;
  },
) {
  return apiRequest<ClipJob>("/clips/jobs", {
    method: "POST",
    headers: authHeaders(token),
    body: JSON.stringify(input),
  });
}

export async function listClipJobs(token: string) {
  return apiRequest<ClipJob[]>("/clips/jobs", {
    headers: authHeaders(token),
  });
}

export function artifactUrl(jobID: string, filename: string) {
  return `${API_BASE_URL}/clips/jobs/${jobID}/files/${encodeURIComponent(filename)}`;
}

function authHeaders(token: string) {
  return {
    Authorization: `Bearer ${token}`,
  };
}

async function apiRequest<T>(path: string, init: RequestInit = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  });
  const payload = (await response.json().catch(() => ({}))) as ApiEnvelope<T>;

  if (!response.ok) {
    throw new Error(payload.error?.message ?? "Request failed");
  }
  if (!payload.data) {
    throw new Error("Response data is empty");
  }
  return payload.data;
}

export function fileNameFromPath(path: string) {
  const normalized = path.replaceAll("\\", "/");
  return normalized.split("/").filter(Boolean).pop() ?? "";
}
