"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowDownToLine,
  CheckCircle2,
  Clock3,
  Copy,
  Loader2,
  LogOut,
  Play,
  Scissors,
  Send,
  ShieldCheck,
  TriangleAlert,
  UserRound,
} from "lucide-react";
import {
  artifactUrl,
  clearToken,
  ClipCandidate,
  ClipJob,
  createClipJob,
  fileNameFromPath,
  getToken,
  listClipJobs,
  login,
  me,
  register,
  saveToken,
  User,
} from "@/lib/api";

type AuthMode = "login" | "register";

const statusLabel: Record<ClipJob["status"], string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Done",
  failed: "Failed",
};

export default function DashboardPage() {
  const [token, setToken] = useState("");
  const [user, setUser] = useState<User | null>(null);
  const [jobs, setJobs] = useState<ClipJob[]>([]);
  const [loadingSession, setLoadingSession] = useState(true);
  const [loadingJobs, setLoadingJobs] = useState(false);
  const [message, setMessage] = useState("");

  const loadJobs = useCallback(async (activeToken = token) => {
    if (!activeToken) {
      return;
    }
    setLoadingJobs(true);
    try {
      setJobs(await listClipJobs(activeToken));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Failed to load jobs");
    } finally {
      setLoadingJobs(false);
    }
  }, [token]);

  useEffect(() => {
    const storedToken = getToken();
    if (!storedToken) {
      setLoadingSession(false);
      return;
    }

    setToken(storedToken);
    Promise.all([me(storedToken), listClipJobs(storedToken)])
      .then(([profile, clipJobs]) => {
        setUser(profile);
        setJobs(clipJobs);
      })
      .catch(() => {
        clearToken();
        setToken("");
      })
      .finally(() => setLoadingSession(false));
  }, []);

  useEffect(() => {
    if (!token || jobs.every((job) => job.status !== "queued" && job.status !== "running")) {
      return;
    }

    const timer = window.setInterval(() => {
      void loadJobs(token);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [jobs, loadJobs, token]);

  function handleSignedIn(authToken: string, profile: User) {
    saveToken(authToken);
    setToken(authToken);
    setUser(profile);
    setMessage("");
    void loadJobs(authToken);
  }

  function signOut() {
    clearToken();
    setToken("");
    setUser(null);
    setJobs([]);
  }

  return (
    <main className="min-h-screen bg-paper text-ink">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5 sm:px-8">
          <Link href="/" className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded bg-coral text-white">
              <Scissors size={19} />
            </span>
            <span className="text-lg font-semibold">Clipper AI</span>
          </Link>
          {user ? (
            <div className="flex items-center gap-3">
              <div className="hidden items-center gap-2 text-sm text-muted sm:flex">
                <UserRound size={16} />
                {user.name}
              </div>
              <button
                onClick={signOut}
                className="inline-flex h-10 items-center gap-2 rounded border border-line px-4 text-sm font-semibold transition hover:bg-ink hover:text-white"
              >
                <LogOut size={16} />
                Keluar
              </button>
            </div>
          ) : (
            <Link
              href="/"
              className="inline-flex h-10 items-center rounded border border-line px-4 text-sm font-semibold"
            >
              Landing
            </Link>
          )}
        </div>
      </header>

      <section className="mx-auto grid max-w-7xl gap-6 px-5 py-8 sm:px-8 lg:grid-cols-[380px_1fr]">
        {loadingSession ? (
          <div className="lg:col-span-2">
            <Panel>
              <div className="flex items-center gap-3 text-muted">
                <Loader2 className="animate-spin" size={19} />
                Loading session
              </div>
            </Panel>
          </div>
        ) : user ? (
          <>
            <CreateJobPanel
              token={token}
              onCreated={(job) => {
                setJobs((current) => [job, ...current]);
                setMessage("Job masuk queue. Dashboard akan update otomatis.");
              }}
              onError={setMessage}
            />
            <JobListPanel
              jobs={jobs}
              token={token}
              loading={loadingJobs}
              message={message}
              onRefresh={() => loadJobs(token)}
            />
          </>
        ) : (
          <div className="mx-auto w-full max-w-xl lg:col-span-2">
            <AuthPanel onSignedIn={handleSignedIn} />
          </div>
        )}
      </section>
    </main>
  );
}

function AuthPanel({
  onSignedIn,
}: {
  onSignedIn: (token: string, user: User) => void;
}) {
  const [mode, setMode] = useState<AuthMode>("login");
  const [name, setName] = useState("Creator");
  const [email, setEmail] = useState("creator@example.com");
  const [password, setPassword] = useState("secret123");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const result =
        mode === "login"
          ? await login({ email, password })
          : await register({ name, email, password });
      onSignedIn(result.access_token, result.user);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <Panel>
      <div className="mb-6 flex items-center justify-between">
        <div>
          <p className="text-sm font-bold uppercase tracking-[0.2em] text-cyan">Dashboard</p>
          <h1 className="mt-2 text-3xl font-semibold">Masuk ke workspace</h1>
        </div>
        <ShieldCheck className="text-lime" size={30} />
      </div>

      <div className="mb-5 grid grid-cols-2 gap-2 rounded bg-paper p-1">
        {(["login", "register"] as AuthMode[]).map((item) => (
          <button
            key={item}
            onClick={() => setMode(item)}
            className={`h-10 rounded text-sm font-semibold transition ${
              mode === item ? "bg-ink text-white" : "text-muted hover:bg-white"
            }`}
          >
            {item === "login" ? "Login" : "Register"}
          </button>
        ))}
      </div>

      <form onSubmit={submit} className="grid gap-4">
        {mode === "register" && (
          <Field label="Name" value={name} onChange={setName} autoComplete="name" />
        )}
        <Field
          label="Email"
          type="email"
          value={email}
          onChange={setEmail}
          autoComplete="email"
        />
        <Field
          label="Password"
          type="password"
          value={password}
          onChange={setPassword}
          autoComplete={mode === "login" ? "current-password" : "new-password"}
        />
        {error && <p className="rounded border border-coral/40 bg-coral/10 p-3 text-sm">{error}</p>}
        <button
          disabled={loading}
          className="inline-flex h-12 items-center justify-center gap-2 rounded bg-coral px-5 text-sm font-bold text-white transition hover:bg-ink disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? <Loader2 className="animate-spin" size={18} /> : <Send size={18} />}
          {mode === "login" ? "Login" : "Create account"}
        </button>
      </form>
    </Panel>
  );
}

function CreateJobPanel({
  token,
  onCreated,
  onError,
}: {
  token: string;
  onCreated: (job: ClipJob) => void;
  onError: (message: string) => void;
}) {
  const [youtubeURL, setYoutubeURL] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    onError("");
    try {
      const job = await createClipJob(token, {
        youtube_url: youtubeURL,
      });
      setYoutubeURL("");
      onCreated(job);
    } catch (error) {
      onError(error instanceof Error ? error.message : "Failed to create job");
    } finally {
      setLoading(false);
    }
  }

  return (
    <Panel>
      <div className="mb-6">
        <p className="text-sm font-bold uppercase tracking-[0.2em] text-coral">New job</p>
        <h1 className="mt-2 text-3xl font-semibold">Create shorts</h1>
        <p className="mt-3 leading-7 text-muted">
          Paste video YouTube, lalu AI akan mencari semua momen yang cukup kuat
          untuk dijadikan short.
        </p>
      </div>
      <form onSubmit={submit} className="grid gap-4">
        <Field
          label="YouTube URL"
          value={youtubeURL}
          onChange={setYoutubeURL}
          placeholder="https://www.youtube.com/watch?v=..."
        />
        <button
          disabled={loading || !youtubeURL}
          className="inline-flex h-12 items-center justify-center gap-2 rounded bg-ink px-5 text-sm font-bold text-white transition hover:bg-cyan disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? <Loader2 className="animate-spin" size={18} /> : <Play size={18} />}
          Run AI clipper
        </button>
      </form>
    </Panel>
  );
}

function JobListPanel({
  jobs,
  token,
  loading,
  message,
  onRefresh,
}: {
  jobs: ClipJob[];
  token: string;
  loading: boolean;
  message: string;
  onRefresh: () => void;
}) {
  return (
    <section className="grid gap-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm font-bold uppercase tracking-[0.2em] text-cyan">Jobs</p>
          <h2 className="mt-2 text-3xl font-semibold">Clip queue</h2>
        </div>
        <button
          onClick={onRefresh}
          className="inline-flex h-10 items-center gap-2 rounded border border-line bg-white px-4 text-sm font-semibold transition hover:bg-ink hover:text-white"
        >
          {loading ? <Loader2 className="animate-spin" size={16} /> : <Clock3 size={16} />}
          Refresh
        </button>
      </div>

      {message && <p className="rounded border border-line bg-white p-4 text-sm">{message}</p>}

      {jobs.length === 0 ? (
        <Panel>
          <p className="text-muted">Belum ada job.</p>
        </Panel>
      ) : (
        <div className="grid gap-4">
          {jobs.map((job) => (
            <JobCard key={job.id} job={job} token={token} />
          ))}
        </div>
      )}
    </section>
  );
}

function JobCard({ job, token }: { job: ClipJob; token: string }) {
  const [copiedClip, setCopiedClip] = useState("");
  const candidates = job.manifest?.selected_candidates ?? [];
  const progress = normalizedProgress(job);
  const progressStage = job.progress_stage || fallbackProgressStage(job.status);
  const renderedClips = useMemo(
    () =>
      (job.manifest?.clips ?? [])
        .map((clip) => ({
          ...clip,
          filename: fileNameFromPath(clip.video_path ?? ""),
        }))
        .filter((clip) => Boolean(clip.filename)),
    [job.manifest?.clips],
  );
  const readyClipCount = job.manifest?.clips_ready ?? renderedClips.length;
  const totalClipCount = job.manifest?.clips_total ?? candidates.length;

  return (
    <article className="rounded border border-line bg-white p-5 shadow-sm">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="min-w-0">
          <div className="flex items-center gap-3">
            <StatusIcon status={job.status} />
            <p className="font-semibold">{statusLabel[job.status]}</p>
          </div>
          <p className="mt-3 break-all text-sm leading-6 text-muted">{job.youtube_url}</p>
        </div>
        <div className="rounded bg-paper px-3 py-2 text-sm font-semibold">
          {candidates.length || renderedClips.length || "AI"} clips
        </div>
      </div>

      {job.error && (
        <p className="mt-4 rounded border border-coral/40 bg-coral/10 p-3 text-sm">{job.error}</p>
      )}

      <ProgressBar percent={progress} stage={progressStage} status={job.status} />

      {job.status === "running" && readyClipCount > 0 && (
        <div className="mt-5 flex items-center gap-3 rounded border border-lime/40 bg-lime/10 p-4 text-sm font-semibold">
          <CheckCircle2 className="shrink-0 text-lime" size={18} />
          <span>
            {readyClipCount}
            {totalClipCount > 0 ? `/${totalClipCount}` : ""} clip sudah siap di MinIO.
          </span>
        </div>
      )}

      {candidates.length > 0 && (
        <div className="mt-5 grid gap-3">
          {candidates.map((candidate) => (
            <div key={candidate.id} className="rounded border border-line bg-paper p-4">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <p className="font-semibold">{candidate.title || candidate.id}</p>
                <p className="text-sm font-bold text-coral">{candidate.score.toFixed(1)} score</p>
              </div>
              <p className="mt-2 text-sm leading-6 text-muted">
                {candidate.start.toFixed(1)}s - {candidate.end.toFixed(1)}s
              </p>
            </div>
          ))}
        </div>
      )}

      {job.status === "succeeded" && candidates.length === 0 && (
        <p className="mt-5 rounded border border-line bg-paper p-4 text-sm leading-6 text-muted">
          AI tidak menemukan momen yang cukup kuat untuk dijadikan short dari video ini.
        </p>
      )}

      {renderedClips.length > 0 && (
        <div className="mt-5 grid gap-3">
          {renderedClips.map((clip, index) => {
            const upload = uploadCopyForClip(clip.candidate);
            const copyID = clip.candidate?.id ?? clip.filename;

            return (
              <div key={clip.filename} className="rounded border border-line bg-paper p-4">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="font-semibold">
                      {index + 1}. {clip.candidate?.title || clip.filename}
                    </p>
                    {upload.caption && (
                      <p className="mt-2 text-sm leading-6 text-muted">{upload.caption}</p>
                    )}
                    {upload.hashtags.length > 0 && (
                      <p className="mt-2 break-words text-sm font-semibold text-coral">
                        {upload.hashtags.join(" ")}
                      </p>
                    )}
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <button
                      onClick={() => copyUploadText(upload.text, copyID, setCopiedClip)}
                      className="inline-flex h-10 items-center gap-2 rounded border border-line bg-white px-4 text-sm font-semibold transition hover:bg-ink hover:text-white"
                    >
                      <Copy size={16} />
                      {copiedClip === copyID ? "Copied" : "Copy caption"}
                    </button>
                    <button
                      onClick={() => downloadArtifact(job.id, clip.filename, token)}
                      className="inline-flex h-10 items-center gap-2 rounded bg-ink px-4 text-sm font-semibold text-white transition hover:bg-coral"
                    >
                      <ArrowDownToLine size={16} />
                      Video
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </article>
  );
}

function ProgressBar({
  percent,
  stage,
  status,
}: {
  percent: number;
  stage: string;
  status: ClipJob["status"];
}) {
  const color =
    status === "failed"
      ? "bg-coral"
      : status === "succeeded"
        ? "bg-lime"
        : "bg-cyan";

  return (
    <div className="mt-5 rounded border border-line bg-paper p-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <p className="min-w-0 truncate text-sm font-semibold">{stage}</p>
        <p className="shrink-0 text-sm font-bold text-ink">{percent}%</p>
      </div>
      <div className="h-2 overflow-hidden rounded bg-white">
        <div
          className={`h-full rounded ${color} transition-all duration-500 ease-out`}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}

function normalizedProgress(job: ClipJob) {
  if (job.status === "succeeded") {
    return 100;
  }
  if (job.status === "failed") {
    return Math.max(0, Math.min(100, job.progress_percent || 0));
  }
  return Math.max(0, Math.min(99, job.progress_percent || 0));
}

function fallbackProgressStage(status: ClipJob["status"]) {
  if (status === "queued") {
    return "Masuk queue";
  }
  if (status === "running") {
    return "Memproses video";
  }
  if (status === "succeeded") {
    return "Selesai";
  }
  return "Gagal";
}

async function downloadArtifact(jobID: string, filename: string, token: string) {
  const response = await fetch(artifactUrl(jobID, filename), {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
  if (!response.ok) {
    return;
  }

  const blob = await response.blob();
  const href = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = href;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(href);
}

function uploadCopyForClip(candidate?: ClipCandidate) {
  const upload = candidate?.metadata?.upload;
  const caption = upload?.caption ?? candidate?.caption ?? "";
  const hashtags = upload?.hashtags ?? candidate?.hashtags ?? [];
  const text =
    upload?.text ??
    [caption, hashtags.join(" ")].filter((part) => part.trim().length > 0).join("\n\n");

  return {
    caption,
    hashtags,
    text,
  };
}

async function copyUploadText(
  text: string,
  clipID: string,
  setCopiedClip: (clipID: string) => void,
) {
  if (!text.trim()) {
    return;
  }
  await navigator.clipboard.writeText(text);
  setCopiedClip(clipID);
  window.setTimeout(() => setCopiedClip(""), 1800);
}

function StatusIcon({ status }: { status: ClipJob["status"] }) {
  if (status === "succeeded") {
    return <CheckCircle2 className="text-lime" size={21} />;
  }
  if (status === "failed") {
    return <TriangleAlert className="text-coral" size={21} />;
  }
  return <Loader2 className="animate-spin text-cyan" size={21} />;
}

function Field({
  label,
  value,
  onChange,
  type = "text",
  placeholder,
  autoComplete,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  placeholder?: string;
  autoComplete?: string;
}) {
  return (
    <label className="grid gap-2">
      <span className="text-sm font-semibold">{label}</span>
      <input
        type={type}
        value={value}
        placeholder={placeholder}
        autoComplete={autoComplete}
        onChange={(event) => onChange(event.target.value)}
        className="h-12 rounded border border-line bg-white px-4 outline-none transition placeholder:text-muted/60 focus:border-cyan"
      />
    </label>
  );
}

function Panel({ children }: { children: React.ReactNode }) {
  return <section className="rounded border border-line bg-white p-6 shadow-sm">{children}</section>;
}
