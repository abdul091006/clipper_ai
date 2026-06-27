# Clipper AI

AI clipper product prototype:

- `frontend`: Next.js + Tailwind landing page and dashboard.
- `backend`: Go API with JWT auth, job management, PostgreSQL, and AI adapter.
- `ai`: Python clipper pipeline and HTTP service.

## Run Everything With Docker

```bash
docker compose up --build
```

Open:

```text
Frontend: http://localhost:3000
Backend:  http://localhost:8080/health
AI:       http://localhost:8000/health
MinIO:    http://localhost:9001
```

The first real clip job can take a while because the AI container may download
Whisper models and process/render the video. Docker uses the `small` Whisper
model by default for better Indonesian subtitle accuracy.

Users only submit a YouTube URL. The AI decides how many shorts to create with a
quality-first gate: the default score floor is `82`, and there is no fixed output
count cap by default. The selector rejects moments that feel generic, are merely
informative, or end before the speaker finishes the point. Each candidate now
must start from an actually compelling spoken moment and run as one continuous
clip until the point is finished. The renderer no longer prepends teaser/hook
segments. Clips may run up to `150` seconds; if the point needs more than that,
the candidate is discarded instead of being cut mid-topic. The user still only
pastes a YouTube URL; the AI decides how many clips are truly worth rendering.

Long videos can take hours because the AI service downloads, transcribes,
selects, renders, and uploads the clips in one job. Docker sets the backend AI
request timeout to `12h` so a one-hour source video does not fail at the old
two-hour limit while the progress bar keeps updating.

Local Docker runs process one heavy AI job at a time via
`AI_MAX_CONCURRENT_JOBS=1`. Extra jobs stay queued and log
`clip job waiting for ai worker` / `ai job waiting for worker`. This keeps long
Whisper transcriptions and FFmpeg renders from competing for the same laptop
CPU/disk and making MinIO appear stuck.

Rendered output videos are uploaded to MinIO by the backend. The dashboard still
downloads files through the backend API, so private bucket credentials stay
server-side. Local MinIO credentials:

```text
Username: minioadmin
Password: minioadmin123
Bucket:   clipper-artifacts
```

The dashboard polls job status every two seconds and shows AI progress stages
reported by the AI service during download, transcription, scene selection,
rendering, and artifact upload.

The AI service probes the real downloaded media with FFprobe before rendering,
then validates each rendered MP4. If a rendered clip looks black or visually
empty, it retries once with a safer portrait fallback filter instead of silently
returning a bad file.

For landscape sources, the renderer now creates real portrait crops instead of a
landscape foreground over a blurred background. It samples source frames around
each clip, estimates the active speaker/focal area, and moves the crop smoothly
between focus points.

Rendering uses fast input seeking, so clips from late timestamps in long videos
do not require FFmpeg to decode from the beginning of the source each time.
After each rendered clip is validated, the AI service notifies the backend, and
the backend immediately uploads that clip's video, subtitle, and metadata to
MinIO. The dashboard shows how many clips are already ready while the rest of
the job is still rendering.

Each rendered clip also includes upload-ready copy: a short caption, relevant
hashtags, and a `.txt` file containing the full caption text. The dashboard shows
that copy next to each ready video with a `Copy caption` action.

To watch the real processing logs, follow backend and AI containers:

```bash
docker compose logs -f backend ai
```

Useful log messages include `clip job queued`, `clip job progress`,
`ai progress`, `download complete`, `transcription progress`,
`transcription complete`,
`youtube media probed`, `clip selection summary`, `selected clip`,
`selection complete`, `rendered clip validated`, `rendered clip ready`,
`rendered clip stored`, `render complete`, `artifact uploaded`, and `clip job
succeeded`. PostgreSQL checkpoint logs are normal database noise and do not
indicate clip processing progress.

If YouTube download logs show `Temporary failure in name resolution`, Docker DNS
failed to resolve YouTube temporarily. The AI service retries transient download
network errors by default and uses public DNS fallback in `docker-compose.yml`.
You can tune retries with `YTDLP_DOWNLOAD_ATTEMPTS`,
`YTDLP_DOWNLOAD_RETRY_DELAY_SECONDS`, `YTDLP_SOCKET_TIMEOUT_SECONDS`, and
`YTDLP_FORCE_IPV4`.

MinIO logs like `taking drive /data offline` mean Docker storage did not respond
to a read/write check quickly enough. If the next line says `bringing drive
/data online`, MinIO recovered; repeated messages usually mean the local machine
is under heavy disk or CPU pressure while AI jobs are running.

When the backend starts, it also logs `recovering active clip jobs` if there are
old `queued` or `running` jobs from a previous container stop. Those jobs are
queued again automatically and processed from the beginning.

Optional Gemini scoring:

```bash
set GEMINI_API_KEY=your_key
docker compose up --build
```

The Docker setup also reads `ai/.env` for local Gemini credentials. Check
`http://localhost:8000/health`; `gemini_configured` should be `true` when the AI
container can see the key. During selection, logs include `ai llm config`,
`gemini scoring request started`, and `gemini scoring response parsed` when
Gemini is actually used.

## Local Development

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Backend:

```bash
cd backend
go run ./cmd/api
```

AI:

```bash
cd ai
python -m pip install -e ".[llm,server,dev]"
clipper-ai-api
```
