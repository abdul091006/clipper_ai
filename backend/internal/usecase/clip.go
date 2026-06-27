package usecase

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"mime"
	"net/url"
	"os"
	"path"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"clipper_ai/backend/internal/domain"
	"clipper_ai/backend/internal/port"
	"clipper_ai/backend/internal/shared/id"
)

type ClipServiceConfig struct {
	Jobs                    port.ClipJobRepository
	Runner                  port.AIRunner
	Artifacts               port.ArtifactStorage
	Logger                  *slog.Logger
	MaxConcurrentJobs       int
	ProgressCallbackBaseURL string
	ProgressCallbackToken   string
}

type ClipService struct {
	jobs                    port.ClipJobRepository
	runner                  port.AIRunner
	artifacts               port.ArtifactStorage
	logger                  *slog.Logger
	workerSlots             chan struct{}
	progressCallbackBaseURL string
	progressCallbackToken   string
}

type CreateClipJobInput struct {
	UserID     string
	YouTubeURL string
}

type StoreRenderedClipInput struct {
	JobID  string
	Token  string
	RunDir string
	Done   int
	Total  int
	Clip   json.RawMessage
}

func NewClipService(config ClipServiceConfig) *ClipService {
	logger := config.Logger
	if logger == nil {
		logger = slog.Default()
	}
	maxConcurrentJobs := config.MaxConcurrentJobs
	if maxConcurrentJobs <= 0 {
		maxConcurrentJobs = 1
	}

	return &ClipService{
		jobs:                    config.Jobs,
		runner:                  config.Runner,
		artifacts:               config.Artifacts,
		logger:                  logger,
		workerSlots:             make(chan struct{}, maxConcurrentJobs),
		progressCallbackBaseURL: strings.TrimRight(config.ProgressCallbackBaseURL, "/"),
		progressCallbackToken:   config.ProgressCallbackToken,
	}
}

func (service *ClipService) CreateJob(
	ctx context.Context,
	input CreateClipJobInput,
) (*domain.ClipJob, error) {
	youtubeURL := strings.TrimSpace(input.YouTubeURL)

	if input.UserID == "" || !isYouTubeURL(youtubeURL) {
		return nil, ErrInvalidInput
	}

	now := time.Now().UTC()
	job := &domain.ClipJob{
		ID:            id.New(),
		UserID:        input.UserID,
		YouTubeURL:    youtubeURL,
		MaxClips:      0,
		SkipRender:    false,
		Status:        domain.ClipJobStatusQueued,
		Progress:      0,
		ProgressStage: "Masuk queue",
		CreatedAt:     now,
		UpdatedAt:     now,
	}

	if err := service.jobs.CreateClipJob(ctx, job); err != nil {
		return nil, err
	}

	service.logger.Info(
		"clip job queued",
		"job_id", job.ID,
		"user_id", job.UserID,
		"url", job.YouTubeURL,
		"progress", job.Progress,
		"stage", job.ProgressStage,
	)

	go service.processJob(context.Background(), job.ID)

	return job, nil
}

func (service *ClipService) ListJobs(
	ctx context.Context,
	userID string,
	limit int,
	offset int,
) ([]*domain.ClipJob, error) {
	if userID == "" {
		return nil, ErrUnauthorized
	}
	if limit <= 0 || limit > 100 {
		limit = 20
	}
	if offset < 0 {
		offset = 0
	}
	return service.jobs.ListClipJobsByUserID(ctx, userID, limit, offset)
}

func (service *ClipService) GetJob(ctx context.Context, userID string, jobID string) (*domain.ClipJob, error) {
	if userID == "" {
		return nil, ErrUnauthorized
	}

	job, err := service.jobs.FindClipJobByID(ctx, jobID)
	if err != nil {
		return nil, err
	}
	if job.UserID != userID {
		return nil, ErrForbidden
	}
	return job, nil
}

func (service *ClipService) RecoverActiveJobs(ctx context.Context) error {
	jobs, err := service.jobs.ListActiveClipJobs(ctx, 50)
	if err != nil {
		return err
	}
	if len(jobs) == 0 {
		service.logger.Info("no active clip jobs to recover")
		return nil
	}

	service.logger.Info("recovering active clip jobs", "count", len(jobs))
	for _, job := range jobs {
		now := time.Now().UTC()
		previousStatus := job.Status
		job.Status = domain.ClipJobStatusQueued
		job.Error = ""
		job.Progress = 0
		job.ProgressStage = "Masuk queue ulang setelah restart"
		job.StartedAt = nil
		job.CompletedAt = nil
		job.UpdatedAt = now

		if err := service.jobs.UpdateClipJob(ctx, job); err != nil {
			service.logger.Error("recover clip job update failed", "job_id", job.ID, "error", err)
			continue
		}

		service.logger.Info(
			"clip job recovered",
			"job_id", job.ID,
			"previous_status", previousStatus,
			"stage", job.ProgressStage,
		)
		go service.processJob(context.Background(), job.ID)
	}
	return nil
}

func (service *ClipService) GetJobVideoPath(
	ctx context.Context,
	userID string,
	jobID string,
	filename string,
) (string, error) {
	job, err := service.GetJob(ctx, userID, jobID)
	if err != nil {
		return "", err
	}
	if job.Status != domain.ClipJobStatusSucceeded || job.RunDir == "" {
		return "", port.ErrNotFound
	}

	cleanName := filepath.Base(filename)
	if cleanName == "." || cleanName == string(filepath.Separator) || cleanName != filename {
		return "", ErrInvalidInput
	}
	if strings.ToLower(filepath.Ext(cleanName)) != ".mp4" {
		return "", ErrInvalidInput
	}

	return filepath.Join(job.RunDir, "clips", cleanName), nil
}

func (service *ClipService) OpenJobVideo(
	ctx context.Context,
	userID string,
	jobID string,
	filename string,
) (*port.ArtifactObject, error) {
	job, err := service.GetJob(ctx, userID, jobID)
	if err != nil {
		return nil, err
	}
	if job.Status != domain.ClipJobStatusSucceeded && job.Status != domain.ClipJobStatusRunning {
		return nil, port.ErrNotFound
	}

	cleanName, err := cleanVideoFilename(filename)
	if err != nil {
		return nil, err
	}

	if service.artifacts != nil {
		if key, ok := findVideoObjectKey(job.Manifest, cleanName); ok {
			return service.artifacts.Open(ctx, key)
		}
	}
	if job.Status != domain.ClipJobStatusSucceeded {
		return nil, port.ErrNotFound
	}

	localPath, err := service.GetJobVideoPath(ctx, userID, jobID, cleanName)
	if err != nil {
		return nil, err
	}
	file, err := os.Open(localPath)
	if err != nil {
		return nil, err
	}
	stat, err := file.Stat()
	if err != nil {
		_ = file.Close()
		return nil, err
	}

	return &port.ArtifactObject{
		Key:         localPath,
		Filename:    cleanName,
		ContentType: "video/mp4",
		Size:        stat.Size(),
		Body:        file,
	}, nil
}

func (service *ClipService) UpdateJobProgress(
	ctx context.Context,
	jobID string,
	token string,
	progress int,
	stage string,
) error {
	if service.progressCallbackToken == "" || token != service.progressCallbackToken {
		return ErrUnauthorized
	}

	job, err := service.jobs.FindClipJobByID(ctx, jobID)
	if err != nil {
		return err
	}
	if job.Status != domain.ClipJobStatusRunning && job.Status != domain.ClipJobStatusQueued {
		return nil
	}

	job.UpdateProgress(time.Now().UTC(), progress, strings.TrimSpace(stage))
	if err := service.jobs.UpdateClipJob(ctx, job); err != nil {
		return err
	}

	service.logger.Info(
		"clip job progress",
		"job_id", job.ID,
		"progress", job.Progress,
		"stage", job.ProgressStage,
	)
	return nil
}

func (service *ClipService) StoreRenderedClip(ctx context.Context, input StoreRenderedClipInput) error {
	if service.progressCallbackToken == "" || input.Token != service.progressCallbackToken {
		return ErrUnauthorized
	}
	if input.JobID == "" || len(input.Clip) == 0 {
		return ErrInvalidInput
	}

	job, err := service.jobs.FindClipJobByID(ctx, input.JobID)
	if err != nil {
		return err
	}
	if job.Status != domain.ClipJobStatusRunning && job.Status != domain.ClipJobStatusQueued {
		return nil
	}

	var clip map[string]any
	if err := json.Unmarshal(input.Clip, &clip); err != nil {
		return ErrInvalidInput
	}

	runDir := strings.TrimSpace(input.RunDir)
	if runDir == "" {
		runDir = job.RunDir
	}
	if runDir == "" {
		if rawRunDir, ok := clip["run_dir"].(string); ok {
			runDir = strings.TrimSpace(rawRunDir)
		}
	}
	if runDir == "" {
		return ErrInvalidInput
	}

	if service.artifacts != nil {
		if err := service.storeClipArtifact(ctx, job.ID, runDir, clip, "video_path", "video_object_key", "clips"); err != nil {
			return err
		}
		if err := service.storeClipArtifact(ctx, job.ID, runDir, clip, "subtitle_path", "subtitle_object_key", "subtitles"); err != nil {
			return err
		}
		if err := service.storeClipArtifact(ctx, job.ID, runDir, clip, "metadata_path", "metadata_object_key", "metadata"); err != nil {
			return err
		}
		if err := service.storeClipArtifact(ctx, job.ID, runDir, clip, "upload_text_path", "upload_text_object_key", "captions"); err != nil {
			return err
		}
	}

	manifest, err := mergeRenderedClipManifest(job.Manifest, runDir, clip, input.Done, input.Total)
	if err != nil {
		return err
	}
	now := time.Now().UTC()
	job.RunDir = runDir
	job.Manifest = manifest
	job.UpdateProgress(
		now,
		68+roundProgress(input.Done, input.Total, 20),
		renderedClipStage(input.Done, input.Total),
	)
	if err := service.jobs.UpdateClipJob(ctx, job); err != nil {
		return err
	}

	service.logger.Info(
		"rendered clip stored",
		"job_id", job.ID,
		"done", input.Done,
		"total", input.Total,
		"run_dir", runDir,
		"progress", job.Progress,
	)
	return nil
}

func (service *ClipService) processJob(ctx context.Context, jobID string) {
	job, err := service.jobs.FindClipJobByID(ctx, jobID)
	if err != nil {
		service.logger.Error("find clip job", "job_id", jobID, "error", err)
		return
	}

	if !service.acquireWorkerSlot(ctx, job.ID) {
		return
	}
	defer service.releaseWorkerSlot(job.ID)

	job, err = service.jobs.FindClipJobByID(ctx, jobID)
	if err != nil {
		service.logger.Error("find clip job after worker wait", "job_id", jobID, "error", err)
		return
	}
	if job.Status != domain.ClipJobStatusQueued && job.Status != domain.ClipJobStatusRunning {
		service.logger.Info("clip job skipped after worker wait", "job_id", job.ID, "status", job.Status)
		return
	}

	now := time.Now().UTC()
	job.MarkRunning(now)
	if err := service.jobs.UpdateClipJob(ctx, job); err != nil {
		service.logger.Error("mark clip job running", "job_id", jobID, "error", err)
		return
	}

	service.logger.Info(
		"clip job started",
		"job_id", job.ID,
		"user_id", job.UserID,
		"url", job.YouTubeURL,
		"progress", job.Progress,
		"stage", job.ProgressStage,
	)

	startedAt := time.Now()
	result, err := service.runner.RunClipper(ctx, port.ClipRequest{
		JobID:                 job.ID,
		YouTubeURL:            job.YouTubeURL,
		ProgressCallbackURL:   service.progressCallbackURL(job.ID),
		ProgressCallbackToken: service.progressCallbackToken,
		ArtifactCallbackURL:   service.artifactCallbackURL(job.ID),
		ArtifactCallbackToken: service.progressCallbackToken,
	})
	now = time.Now().UTC()
	if err != nil {
		if latest, findErr := service.jobs.FindClipJobByID(ctx, job.ID); findErr == nil {
			job.Manifest = latest.Manifest
			job.RunDir = latest.RunDir
			job.Progress = latest.Progress
			job.ProgressStage = latest.ProgressStage
		}
		job.MarkFailed(now, err)
		service.logger.Error(
			"clip job ai failed",
			"job_id", job.ID,
			"duration", time.Since(startedAt).String(),
			"error", err,
		)
	} else {
		service.logger.Info(
			"clip job ai completed",
			"job_id", job.ID,
			"run_dir", result.RunDir,
			"duration", time.Since(startedAt).String(),
		)
		manifest := result.Manifest
		if !json.Valid(manifest) {
			manifest = json.RawMessage("{}")
		}
		artifactStage := "Finalisasi hasil"
		if service.artifacts != nil {
			artifactStage = "Menyimpan output ke MinIO"
		}
		job.UpdateProgress(now, 90, artifactStage)
		if err := service.jobs.UpdateClipJob(ctx, job); err != nil {
			service.logger.Error("update clip job artifact progress", "job_id", jobID, "error", err)
		}
		service.logger.Info(
			"clip job finalizing",
			"job_id", job.ID,
			"progress", job.Progress,
			"stage", job.ProgressStage,
		)

		uploadedManifest, uploadErr := service.storeArtifacts(ctx, job.ID, result.RunDir, manifest)
		if uploadErr != nil {
			job.MarkFailed(time.Now().UTC(), uploadErr)
			service.logger.Error("clip job artifact upload failed", "job_id", job.ID, "error", uploadErr)
		} else {
			job.MarkSucceeded(time.Now().UTC(), result.RunDir, uploadedManifest)
			service.logger.Info(
				"clip job succeeded",
				"job_id", job.ID,
				"run_dir", job.RunDir,
				"progress", job.Progress,
				"duration", time.Since(startedAt).String(),
			)
		}
	}

	if updateErr := service.jobs.UpdateClipJob(ctx, job); updateErr != nil {
		service.logger.Error("finish clip job", "job_id", jobID, "error", updateErr)
	}
}

func (service *ClipService) acquireWorkerSlot(ctx context.Context, jobID string) bool {
	if service.workerSlots == nil {
		return true
	}

	select {
	case service.workerSlots <- struct{}{}:
		service.logger.Info("clip job acquired ai worker", "job_id", jobID)
		return true
	default:
		service.markJobWaitingForWorker(ctx, jobID)
		service.logger.Info("clip job waiting for ai worker", "job_id", jobID)
	}

	select {
	case service.workerSlots <- struct{}{}:
		service.logger.Info("clip job acquired ai worker", "job_id", jobID, "after_wait", true)
		return true
	case <-ctx.Done():
		service.logger.Warn("clip job worker wait canceled", "job_id", jobID, "error", ctx.Err())
		return false
	}
}

func (service *ClipService) releaseWorkerSlot(jobID string) {
	if service.workerSlots == nil {
		return
	}

	select {
	case <-service.workerSlots:
		service.logger.Info("clip job released ai worker", "job_id", jobID)
	default:
	}
}

func (service *ClipService) markJobWaitingForWorker(ctx context.Context, jobID string) {
	job, err := service.jobs.FindClipJobByID(ctx, jobID)
	if err != nil {
		service.logger.Error("find waiting clip job", "job_id", jobID, "error", err)
		return
	}
	if job.Status != domain.ClipJobStatusQueued && job.Status != domain.ClipJobStatusRunning {
		return
	}

	job.Status = domain.ClipJobStatusQueued
	job.UpdateProgress(time.Now().UTC(), 1, "Menunggu worker AI tersedia")
	if err := service.jobs.UpdateClipJob(ctx, job); err != nil {
		service.logger.Error("update waiting clip job", "job_id", jobID, "error", err)
	}
}

func (service *ClipService) progressCallbackURL(jobID string) string {
	if service.progressCallbackBaseURL == "" || service.progressCallbackToken == "" {
		return ""
	}
	return service.progressCallbackBaseURL + "/internal/clip-progress/" + jobID
}

func (service *ClipService) artifactCallbackURL(jobID string) string {
	if service.progressCallbackBaseURL == "" || service.progressCallbackToken == "" {
		return ""
	}
	return service.progressCallbackBaseURL + "/internal/clip-artifacts/" + jobID
}

func (service *ClipService) storeArtifacts(
	ctx context.Context,
	jobID string,
	runDir string,
	manifest json.RawMessage,
) (json.RawMessage, error) {
	if service.artifacts == nil || len(manifest) == 0 {
		service.logger.Info("artifact storage skipped", "job_id", jobID)
		return manifest, nil
	}

	var payload map[string]any
	if err := json.Unmarshal(manifest, &payload); err != nil {
		return nil, err
	}

	clips, ok := payload["clips"].([]any)
	if !ok {
		return manifest, nil
	}

	for _, item := range clips {
		clip, ok := item.(map[string]any)
		if !ok {
			continue
		}
		service.logger.Info("uploading clip artifacts", "job_id", jobID)
		if err := service.storeClipArtifact(ctx, jobID, runDir, clip, "video_path", "video_object_key", "clips"); err != nil {
			return nil, err
		}
		if err := service.storeClipArtifact(ctx, jobID, runDir, clip, "subtitle_path", "subtitle_object_key", "subtitles"); err != nil {
			return nil, err
		}
		if err := service.storeClipArtifact(ctx, jobID, runDir, clip, "metadata_path", "metadata_object_key", "metadata"); err != nil {
			return nil, err
		}
		if err := service.storeClipArtifact(ctx, jobID, runDir, clip, "upload_text_path", "upload_text_object_key", "captions"); err != nil {
			return nil, err
		}
	}

	encoded, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}
	return json.RawMessage(encoded), nil
}

func (service *ClipService) storeClipArtifact(
	ctx context.Context,
	jobID string,
	runDir string,
	clip map[string]any,
	pathField string,
	keyField string,
	folder string,
) error {
	rawPath, _ := clip[pathField].(string)
	rawPath = strings.TrimSpace(rawPath)
	if rawPath == "" {
		return nil
	}

	localPath := rawPath
	if !filepath.IsAbs(localPath) {
		localPath = filepath.Join(runDir, localPath)
	}

	filename := filepath.Base(localPath)
	key := path.Join("jobs", jobID, folder, filename)
	stored, err := service.artifacts.SaveFile(ctx, key, localPath, contentTypeByFilename(filename))
	if err != nil {
		return err
	}

	service.logger.Info(
		"artifact uploaded",
		"job_id", jobID,
		"field", pathField,
		"file", filename,
		"key", stored.Key,
		"size", stored.Size,
		"content_type", stored.ContentType,
	)

	clip[pathField+"_source"] = rawPath
	clip[pathField] = stored.Key
	clip[keyField] = stored.Key
	clip[keyField+"_size"] = stored.Size
	clip[keyField+"_content_type"] = stored.ContentType
	return nil
}

func mergeRenderedClipManifest(
	current json.RawMessage,
	runDir string,
	clip map[string]any,
	done int,
	total int,
) (json.RawMessage, error) {
	payload := map[string]any{}
	if len(current) > 0 {
		if err := json.Unmarshal(current, &payload); err != nil {
			payload = map[string]any{}
		}
	}

	payload["run_dir"] = runDir
	payload["clips_ready"] = max(done, existingReadyClipCount(payload))
	if total > 0 {
		payload["clips_total"] = total
	}

	clips := existingClipItems(payload)
	key := clipIdentity(clip)
	replaced := false
	for index, existing := range clips {
		if clipIdentity(existing) == key {
			clips[index] = clip
			replaced = true
			break
		}
	}
	if !replaced {
		clips = append(clips, clip)
	}
	payload["clips"] = clips

	encoded, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}
	return json.RawMessage(encoded), nil
}

func existingClipItems(payload map[string]any) []map[string]any {
	rawItems, ok := payload["clips"].([]any)
	if !ok {
		return []map[string]any{}
	}
	clips := make([]map[string]any, 0, len(rawItems))
	for _, rawItem := range rawItems {
		item, ok := rawItem.(map[string]any)
		if ok {
			clips = append(clips, item)
		}
	}
	return clips
}

func existingReadyClipCount(payload map[string]any) int {
	if value, ok := payload["clips_ready"].(float64); ok {
		return int(value)
	}
	return len(existingClipItems(payload))
}

func clipIdentity(clip map[string]any) string {
	if candidate, ok := clip["candidate"].(map[string]any); ok {
		if id, ok := candidate["id"].(string); ok && strings.TrimSpace(id) != "" {
			return "candidate:" + strings.TrimSpace(id)
		}
	}
	for _, field := range []string{"video_object_key", "video_path", "video_path_source"} {
		if value, ok := clip[field].(string); ok && strings.TrimSpace(value) != "" {
			return field + ":" + path.Base(strings.ReplaceAll(value, "\\", "/"))
		}
	}
	return "clip:" + time.Now().UTC().Format(time.RFC3339Nano)
}

func roundProgress(done int, total int, width int) int {
	if done <= 0 || total <= 0 || width <= 0 {
		return 0
	}
	if done > total {
		done = total
	}
	return int((float64(done) / float64(total)) * float64(width))
}

func renderedClipStage(done int, total int) string {
	if done <= 0 || total <= 0 {
		return "Clip selesai dan tersimpan ke MinIO"
	}
	return "Clip " + strconv.Itoa(done) + "/" + strconv.Itoa(total) + " siap di MinIO"
}

func isYouTubeURL(rawURL string) bool {
	parsed, err := url.ParseRequestURI(rawURL)
	if err != nil {
		return false
	}
	if parsed.Scheme != "http" && parsed.Scheme != "https" {
		return false
	}

	host := strings.ToLower(parsed.Hostname())
	if host == "youtu.be" || host == "youtube.com" || strings.HasSuffix(host, ".youtube.com") {
		return true
	}
	return false
}

func cleanVideoFilename(filename string) (string, error) {
	cleanName := filepath.Base(filename)
	if cleanName == "." || cleanName == string(filepath.Separator) || cleanName != filename {
		return "", ErrInvalidInput
	}
	if strings.ToLower(filepath.Ext(cleanName)) != ".mp4" {
		return "", ErrInvalidInput
	}
	return cleanName, nil
}

func findVideoObjectKey(manifest json.RawMessage, filename string) (string, bool) {
	if len(manifest) == 0 {
		return "", false
	}

	var payload struct {
		Clips []struct {
			VideoPath      string `json:"video_path"`
			VideoObjectKey string `json:"video_object_key"`
		} `json:"clips"`
	}
	if err := json.Unmarshal(manifest, &payload); err != nil {
		return "", false
	}

	for _, clip := range payload.Clips {
		key := strings.TrimSpace(clip.VideoObjectKey)
		if key == "" {
			key = strings.TrimSpace(clip.VideoPath)
		}
		if key == "" {
			continue
		}
		if path.Base(strings.ReplaceAll(key, "\\", "/")) == filename {
			return key, true
		}
	}
	return "", false
}

func contentTypeByFilename(filename string) string {
	if value := mime.TypeByExtension(strings.ToLower(filepath.Ext(filename))); value != "" {
		return value
	}
	switch strings.ToLower(filepath.Ext(filename)) {
	case ".mp4":
		return "video/mp4"
	case ".ass":
		return "text/plain; charset=utf-8"
	case ".txt":
		return "text/plain; charset=utf-8"
	case ".json":
		return "application/json"
	default:
		return "application/octet-stream"
	}
}

func ToHTTPStatus(err error) int {
	switch {
	case errors.Is(err, ErrInvalidInput):
		return 400
	case errors.Is(err, ErrInvalidCredential), errors.Is(err, ErrUnauthorized):
		return 401
	case errors.Is(err, ErrForbidden):
		return 403
	case errors.Is(err, port.ErrNotFound):
		return 404
	case errors.Is(err, port.ErrConflict):
		return 409
	default:
		return 500
	}
}
