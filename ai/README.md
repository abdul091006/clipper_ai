# Clipper AI

Core AI pipeline untuk produk AI clipper:

1. Input YouTube URL.
2. Download video.
3. Transcribe audio dengan timestamp.
4. Generate kandidat clip short.
5. Score kandidat berdasarkan potensi viral.
6. Render video portrait 9:16 dengan subtitle bergaya short-form.

## Upgrade Seleksi Momen

Scorer sekarang tidak cuma mencari keyword. Kandidat clip dinilai dari:

- Opening 1-3 detik pertama harus sudah menarik dari audio/video aslinya.
- Clip dirender kontinu dari start sampai end, tanpa teaser/hook tambahan di depan.
- Apakah clip bisa dipahami tanpa konteks panjang.
- Tension/problem/stakes.
- Novelty atau angle counterintuitive.
- Payoff/kesimpulan di akhir.
- Specificity, pacing, dan durasi.
- Penalty keras untuk score palsu: filler, pembuka lemah, ending menggantung,
  atau clip yang hanya terlihat bagus karena LLM memberi score tinggi.

AI sekarang menentukan jumlah output sendiri. Jika hanya ada dua momen yang kuat,
hanya dua clip yang dibuat. Jika tidak ada momen yang cukup menarik, hasil clip
bisa kosong.

Saat berjalan sebagai HTTP service, backend bisa mengirim `progress_callback_url`
dan `progress_callback_token`. AI akan mengirim stage progress saat download,
transkripsi, seleksi momen, render, dan finalisasi.

Render juga diberi treatment short-form:

- Smart portrait composite untuk video landscape/talkshow: background blur
  memenuhi 9:16, sementara foreground tetap lebih utuh agar wajah/orang tidak
  gampang kepotong oleh center crop.
- Color grade, sharpening, dan vignette tipis.
- Progress bar di bagian atas.
- Subtitle uppercase pendek, satu warna, dan mengikuti word timestamp audio.

## Requirements

- Python 3.11+
- `ffmpeg` tersedia di PATH
- Paket Python dari `pyproject.toml`

Install:

```bash
cd ai
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -e ".[llm,dev]"
```

Kalau belum mau pakai LLM, cukup:

```bash
python -m pip install -e ".[dev]"
```

## Jalankan Pipeline

```bash
clipper-ai run "https://www.youtube.com/watch?v=VIDEO_ID"
```

## Jalankan AI HTTP Service

```bash
clipper-ai-api
```

Endpoint:

```text
GET  /health
POST /clip
```

Output akan dibuat di:

```text
ai/runs/<run-id>/
  source/
  transcript.json
  clips/
  manifest.json
```

## Scoring Mode

Default mode `auto`:

- Jika `GEMINI_API_KEY` ada, kandidat akan di-enhance dengan Gemini.
- Jika tidak ada API key, sistem tetap jalan dengan heuristic viral scorer.
- Saat jalan via Docker, `ai/.env` ikut dibaca oleh service AI.

Contoh pakai LLM secara eksplisit:

```bash
set GEMINI_API_KEY=...
set GEMINI_MODEL=gemini-3.5-flash
clipper-ai run "https://www.youtube.com/watch?v=VIDEO_ID" --scorer llm
```

## Catatan Hak Cipta

Gunakan video yang kamu miliki haknya atau memang boleh kamu olah ulang.
