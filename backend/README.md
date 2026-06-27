# Clipper AI Backend

Backend Go untuk produk AI clipper. Service ini menyediakan:

- Auth register/login dengan JWT.
- Endpoint user profile.
- Endpoint clip job dari YouTube URL.
- Worker async yang memanggil pipeline Python di folder `../ai`.
- Storage in-memory untuk development cepat.
- Adapter PostgreSQL untuk environment production.
- Adapter MinIO/S3-compatible untuk menyimpan video output.
- Progress job realtime lewat callback dari AI service.

## Run Local

```bash
cd backend
go mod download
go run ./cmd/api
```

Service jalan di:

```text
http://localhost:8080
```

Secara default backend memakai in-memory storage. Untuk PostgreSQL, set `DATABASE_URL`.

Untuk menyimpan video output ke MinIO, set:

```text
MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin123
MINIO_BUCKET=clipper-artifacts
MINIO_USE_SSL=false
```

Jika backend memanggil AI service lewat HTTP, progress callback memakai:

```text
PROGRESS_CALLBACK_BASE_URL=http://localhost:8080
PROGRESS_CALLBACK_TOKEN=local-progress-token
```

## AI Dependency

Backend memanggil AI lewat:

```bash
python -m clipper_ai run <youtube-url>
```

Pastikan package AI sudah siap:

```bash
cd ../ai
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -e ".[llm,dev]"
```

Set `AI_PYTHON_BIN` ke interpreter venv kalau perlu:

```text
AI_PYTHON_BIN=../ai/.venv/Scripts/python.exe
```

## API

Register:

```http
POST /api/v1/auth/register
Content-Type: application/json

{
  "name": "Creator",
  "email": "creator@example.com",
  "password": "secret123"
}
```

Login:

```http
POST /api/v1/auth/login
Content-Type: application/json

{
  "email": "creator@example.com",
  "password": "secret123"
}
```

Create clip job:

```http
POST /api/v1/clips/jobs
Authorization: Bearer <token>
Content-Type: application/json

{
  "youtube_url": "https://www.youtube.com/watch?v=VIDEO_ID"
}
```

List jobs:

```http
GET /api/v1/clips/jobs
Authorization: Bearer <token>
```

Response job membawa `progress_percent` dan `progress_stage`, sehingga frontend
bisa menampilkan progress bar realtime saat job masih `queued` atau `running`.
