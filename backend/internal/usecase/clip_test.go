package usecase

import (
	"context"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"clipper_ai/backend/internal/adapter/storage/memory"
	"clipper_ai/backend/internal/domain"
	"clipper_ai/backend/internal/port"
)

type fakeAIRunner struct {
	result   *port.ClipResult
	err      error
	requests chan port.ClipRequest
}

func (runner fakeAIRunner) RunClipper(
	_ context.Context,
	request port.ClipRequest,
) (*port.ClipResult, error) {
	if runner.requests != nil {
		runner.requests <- request
	}
	return runner.result, runner.err
}

type fakeArtifactStorage struct {
	saved map[string]string
}

type blockingAIRunner struct {
	started chan string
	release chan struct{}
}

func (runner blockingAIRunner) RunClipper(
	_ context.Context,
	request port.ClipRequest,
) (*port.ClipResult, error) {
	runner.started <- request.JobID
	<-runner.release
	return &port.ClipResult{
		RunDir:   "../ai/runs/" + request.JobID,
		Manifest: json.RawMessage(`{"clips":[]}`),
	}, nil
}

func (storage *fakeArtifactStorage) SaveFile(
	_ context.Context,
	key string,
	path string,
	contentType string,
) (*port.StoredArtifact, error) {
	if _, err := os.Stat(path); err != nil {
		return nil, err
	}
	if storage.saved == nil {
		storage.saved = make(map[string]string)
	}
	storage.saved[key] = contentType
	return &port.StoredArtifact{
		Key:         key,
		Filename:    filepath.Base(key),
		ContentType: contentType,
		Size:        42,
	}, nil
}

func (storage *fakeArtifactStorage) Open(
	_ context.Context,
	key string,
) (*port.ArtifactObject, error) {
	return &port.ArtifactObject{
		Key:         key,
		Filename:    filepath.Base(key),
		ContentType: "video/mp4",
		Size:        0,
		Body:        io.NopCloser(strings.NewReader("")),
	}, nil
}

func TestClipServiceCreateJobProcessesSuccessfully(t *testing.T) {
	t.Parallel()

	store := memory.NewStore()
	requests := make(chan port.ClipRequest, 1)
	service := NewClipService(ClipServiceConfig{
		Jobs: store,
		Runner: fakeAIRunner{
			result: &port.ClipResult{
				RunDir:   "../ai/runs/test",
				Manifest: json.RawMessage(`{"clips":[{"id":"c001"}]}`),
			},
			requests: requests,
		},
		ProgressCallbackBaseURL: "http://backend:8080",
		ProgressCallbackToken:   "progress-token",
	})

	ctx := context.Background()
	job, err := service.CreateJob(ctx, CreateClipJobInput{
		UserID:     "user-1",
		YouTubeURL: "https://www.youtube.com/watch?v=test",
	})
	if err != nil {
		t.Fatalf("create job: %v", err)
	}
	if job.Status != domain.ClipJobStatusQueued {
		t.Fatalf("expected queued status, got %q", job.Status)
	}

	completed := waitForJob(t, store, job.ID, domain.ClipJobStatusSucceeded)
	if completed.RunDir == "" {
		t.Fatal("expected run dir")
	}
	if len(completed.Manifest) == 0 {
		t.Fatal("expected manifest")
	}
	if completed.Progress != 100 {
		t.Fatalf("expected 100 progress, got %d", completed.Progress)
	}

	request := <-requests
	if request.JobID != job.ID {
		t.Fatalf("expected request job id %q, got %q", job.ID, request.JobID)
	}
	if request.ProgressCallbackURL != "http://backend:8080/internal/clip-progress/"+job.ID {
		t.Fatalf("unexpected progress callback url %q", request.ProgressCallbackURL)
	}
	if request.ProgressCallbackToken != "progress-token" {
		t.Fatalf("unexpected progress callback token")
	}
}

func TestClipServiceRejectsInvalidURL(t *testing.T) {
	t.Parallel()

	store := memory.NewStore()
	service := NewClipService(ClipServiceConfig{
		Jobs:   store,
		Runner: fakeAIRunner{},
	})

	_, err := service.CreateJob(context.Background(), CreateClipJobInput{
		UserID:     "user-1",
		YouTubeURL: "https://example.com/watch?v=test",
	})
	if err != ErrInvalidInput {
		t.Fatalf("expected invalid input, got %v", err)
	}
}

func TestClipServiceProcessesJobsOneAtATime(t *testing.T) {
	store := memory.NewStore()
	runner := blockingAIRunner{
		started: make(chan string, 2),
		release: make(chan struct{}),
	}
	service := NewClipService(ClipServiceConfig{
		Jobs:              store,
		Runner:            runner,
		MaxConcurrentJobs: 1,
	})

	ctx := context.Background()
	firstJob, err := service.CreateJob(ctx, CreateClipJobInput{
		UserID:     "user-1",
		YouTubeURL: "https://www.youtube.com/watch?v=first",
	})
	if err != nil {
		t.Fatalf("create first job: %v", err)
	}

	if started := <-runner.started; started != firstJob.ID {
		t.Fatalf("expected first job to start, got %q", started)
	}

	secondJob, err := service.CreateJob(ctx, CreateClipJobInput{
		UserID:     "user-1",
		YouTubeURL: "https://www.youtube.com/watch?v=second",
	})
	if err != nil {
		t.Fatalf("create second job: %v", err)
	}

	select {
	case started := <-runner.started:
		t.Fatalf("expected second job to wait, but %q started", started)
	case <-time.After(100 * time.Millisecond):
	}

	releaseJob(t, runner.release, firstJob.ID)
	if started := <-runner.started; started != secondJob.ID {
		t.Fatalf("expected second job to start after release, got %q", started)
	}
	releaseJob(t, runner.release, secondJob.ID)

	waitForJob(t, store, firstJob.ID, domain.ClipJobStatusSucceeded)
	waitForJob(t, store, secondJob.ID, domain.ClipJobStatusSucceeded)
}

func TestClipServiceUpdatesProgressFromCallback(t *testing.T) {
	t.Parallel()

	store := memory.NewStore()
	service := NewClipService(ClipServiceConfig{
		Jobs:                  store,
		Runner:                fakeAIRunner{},
		ProgressCallbackToken: "progress-token",
	})

	now := time.Now().UTC()
	job := &domain.ClipJob{
		ID:            "job-1",
		UserID:        "user-1",
		YouTubeURL:    "https://www.youtube.com/watch?v=test",
		Status:        domain.ClipJobStatusRunning,
		Progress:      8,
		ProgressStage: "Running",
		CreatedAt:     now,
		UpdatedAt:     now,
	}
	if err := store.CreateClipJob(context.Background(), job); err != nil {
		t.Fatalf("create job: %v", err)
	}

	if err := service.UpdateJobProgress(
		context.Background(),
		job.ID,
		"progress-token",
		55,
		"Mencari momen menarik",
	); err != nil {
		t.Fatalf("update progress: %v", err)
	}

	updated, err := store.FindClipJobByID(context.Background(), job.ID)
	if err != nil {
		t.Fatalf("find job: %v", err)
	}
	if updated.Progress != 55 {
		t.Fatalf("expected progress 55, got %d", updated.Progress)
	}
	if updated.ProgressStage != "Mencari momen menarik" {
		t.Fatalf("unexpected progress stage %q", updated.ProgressStage)
	}
}

func TestClipServiceRecoversActiveJobs(t *testing.T) {
	t.Parallel()

	store := memory.NewStore()
	requests := make(chan port.ClipRequest, 1)
	service := NewClipService(ClipServiceConfig{
		Jobs: store,
		Runner: fakeAIRunner{
			result: &port.ClipResult{
				RunDir:   "../ai/runs/recovered",
				Manifest: json.RawMessage(`{"clips":[]}`),
			},
			requests: requests,
		},
	})

	now := time.Now().UTC()
	job := &domain.ClipJob{
		ID:            "job-recover",
		UserID:        "user-1",
		YouTubeURL:    "https://www.youtube.com/watch?v=test",
		Status:        domain.ClipJobStatusRunning,
		Progress:      30,
		ProgressStage: "Mentranskripsi audio",
		CreatedAt:     now,
		UpdatedAt:     now,
	}
	if err := store.CreateClipJob(context.Background(), job); err != nil {
		t.Fatalf("create job: %v", err)
	}

	if err := service.RecoverActiveJobs(context.Background()); err != nil {
		t.Fatalf("recover jobs: %v", err)
	}

	request := <-requests
	if request.JobID != job.ID {
		t.Fatalf("expected recovered request for %q, got %q", job.ID, request.JobID)
	}

	completed := waitForJob(t, store, job.ID, domain.ClipJobStatusSucceeded)
	if completed.Progress != 100 {
		t.Fatalf("expected recovered job progress 100, got %d", completed.Progress)
	}
}

func TestClipServiceStoresRenderedArtifactsInObjectStorage(t *testing.T) {
	t.Parallel()

	runDir := t.TempDir()
	clipsDir := filepath.Join(runDir, "clips")
	subtitlesDir := filepath.Join(clipsDir, "subtitles")
	if err := os.MkdirAll(subtitlesDir, 0o755); err != nil {
		t.Fatalf("make dirs: %v", err)
	}

	videoPath := filepath.Join(clipsDir, "01-hook.mp4")
	subtitlePath := filepath.Join(subtitlesDir, "01-hook.ass")
	metadataPath := filepath.Join(clipsDir, "01-hook.json")
	uploadTextPath := filepath.Join(clipsDir, "01-hook.txt")
	for _, path := range []string{videoPath, subtitlePath, metadataPath, uploadTextPath} {
		if err := os.WriteFile(path, []byte("artifact"), 0o644); err != nil {
			t.Fatalf("write artifact: %v", err)
		}
	}

	storage := &fakeArtifactStorage{}
	service := NewClipService(ClipServiceConfig{
		Jobs:      memory.NewStore(),
		Runner:    fakeAIRunner{},
		Artifacts: storage,
	})

	manifest := json.RawMessage(`{
		"clips": [{
			"video_path": "` + strings.ReplaceAll(videoPath, "\\", "\\\\") + `",
			"subtitle_path": "` + strings.ReplaceAll(subtitlePath, "\\", "\\\\") + `",
			"metadata_path": "` + strings.ReplaceAll(metadataPath, "\\", "\\\\") + `",
			"upload_text_path": "` + strings.ReplaceAll(uploadTextPath, "\\", "\\\\") + `"
		}]
	}`)

	updatedManifest, err := service.storeArtifacts(context.Background(), "job-1", runDir, manifest)
	if err != nil {
		t.Fatalf("store artifacts: %v", err)
	}

	if _, ok := storage.saved["jobs/job-1/clips/01-hook.mp4"]; !ok {
		t.Fatal("expected video upload")
	}
	if _, ok := storage.saved["jobs/job-1/captions/01-hook.txt"]; !ok {
		t.Fatal("expected upload caption text upload")
	}

	var payload struct {
		Clips []struct {
			VideoPath      string `json:"video_path"`
			VideoObjectKey string `json:"video_object_key"`
		} `json:"clips"`
	}
	if err := json.Unmarshal(updatedManifest, &payload); err != nil {
		t.Fatalf("decode manifest: %v", err)
	}
	if len(payload.Clips) != 1 {
		t.Fatalf("expected one clip")
	}
	if payload.Clips[0].VideoPath != "jobs/job-1/clips/01-hook.mp4" {
		t.Fatalf("unexpected video path %q", payload.Clips[0].VideoPath)
	}
	if payload.Clips[0].VideoObjectKey != "jobs/job-1/clips/01-hook.mp4" {
		t.Fatalf("unexpected video object key %q", payload.Clips[0].VideoObjectKey)
	}
}

func TestClipServiceStoresRenderedClipFromCallback(t *testing.T) {
	t.Parallel()

	runDir := t.TempDir()
	clipsDir := filepath.Join(runDir, "clips")
	subtitlesDir := filepath.Join(clipsDir, "subtitles")
	if err := os.MkdirAll(subtitlesDir, 0o755); err != nil {
		t.Fatalf("make dirs: %v", err)
	}

	videoPath := filepath.Join(clipsDir, "01-hook.mp4")
	subtitlePath := filepath.Join(subtitlesDir, "01-hook.ass")
	metadataPath := filepath.Join(clipsDir, "01-hook.json")
	uploadTextPath := filepath.Join(clipsDir, "01-hook.txt")
	for _, path := range []string{videoPath, subtitlePath, metadataPath, uploadTextPath} {
		if err := os.WriteFile(path, []byte("artifact"), 0o644); err != nil {
			t.Fatalf("write artifact: %v", err)
		}
	}

	store := memory.NewStore()
	storage := &fakeArtifactStorage{}
	service := NewClipService(ClipServiceConfig{
		Jobs:                  store,
		Runner:                fakeAIRunner{},
		Artifacts:             storage,
		ProgressCallbackToken: "progress-token",
	})
	now := time.Now().UTC()
	job := &domain.ClipJob{
		ID:            "job-1",
		UserID:        "user-1",
		YouTubeURL:    "https://www.youtube.com/watch?v=test",
		Status:        domain.ClipJobStatusRunning,
		Progress:      68,
		ProgressStage: "Merender 2 clip",
		CreatedAt:     now,
		UpdatedAt:     now,
	}
	if err := store.CreateClipJob(context.Background(), job); err != nil {
		t.Fatalf("create job: %v", err)
	}

	clip := json.RawMessage(`{
		"candidate": {"id": "c001", "score": 88},
		"video_path": "` + strings.ReplaceAll(videoPath, "\\", "\\\\") + `",
		"subtitle_path": "` + strings.ReplaceAll(subtitlePath, "\\", "\\\\") + `",
		"metadata_path": "` + strings.ReplaceAll(metadataPath, "\\", "\\\\") + `",
		"upload_text_path": "` + strings.ReplaceAll(uploadTextPath, "\\", "\\\\") + `"
	}`)

	if err := service.StoreRenderedClip(context.Background(), StoreRenderedClipInput{
		JobID:  job.ID,
		Token:  "progress-token",
		RunDir: runDir,
		Done:   1,
		Total:  2,
		Clip:   clip,
	}); err != nil {
		t.Fatalf("store rendered clip: %v", err)
	}

	if _, ok := storage.saved["jobs/job-1/clips/01-hook.mp4"]; !ok {
		t.Fatal("expected video upload")
	}
	if _, ok := storage.saved["jobs/job-1/subtitles/01-hook.ass"]; !ok {
		t.Fatal("expected subtitle upload")
	}
	if _, ok := storage.saved["jobs/job-1/captions/01-hook.txt"]; !ok {
		t.Fatal("expected upload caption text upload")
	}

	updated, err := store.FindClipJobByID(context.Background(), job.ID)
	if err != nil {
		t.Fatalf("find job: %v", err)
	}

	var payload struct {
		ClipsReady int `json:"clips_ready"`
		ClipsTotal int `json:"clips_total"`
		Clips      []struct {
			VideoPath string `json:"video_path"`
		} `json:"clips"`
	}
	if err := json.Unmarshal(updated.Manifest, &payload); err != nil {
		t.Fatalf("decode manifest: %v", err)
	}
	if payload.ClipsReady != 1 || payload.ClipsTotal != 2 {
		t.Fatalf("unexpected ready/total %d/%d", payload.ClipsReady, payload.ClipsTotal)
	}
	if len(payload.Clips) != 1 || payload.Clips[0].VideoPath != "jobs/job-1/clips/01-hook.mp4" {
		t.Fatalf("unexpected clips payload: %+v", payload.Clips)
	}
	if updated.ProgressStage != "Clip 1/2 siap di MinIO" {
		t.Fatalf("unexpected stage %q", updated.ProgressStage)
	}
}

func waitForJob(
	t *testing.T,
	store *memory.Store,
	jobID string,
	status domain.ClipJobStatus,
) *domain.ClipJob {
	t.Helper()

	deadline := time.Now().Add(time.Second)
	for time.Now().Before(deadline) {
		job, err := store.FindClipJobByID(context.Background(), jobID)
		if err != nil {
			t.Fatalf("find job: %v", err)
		}
		if job.Status == status {
			return job
		}
		time.Sleep(10 * time.Millisecond)
	}

	job, _ := store.FindClipJobByID(context.Background(), jobID)
	t.Fatalf("job did not reach status %q, latest=%q", status, job.Status)
	return nil
}

func releaseJob(t *testing.T, release chan struct{}, jobID string) {
	t.Helper()
	select {
	case release <- struct{}{}:
	case <-time.After(time.Second):
		t.Fatalf("timed out releasing job %q", jobID)
	}
}
