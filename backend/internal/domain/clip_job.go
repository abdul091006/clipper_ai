package domain

import (
	"encoding/json"
	"time"
)

type ClipJobStatus string

const (
	ClipJobStatusQueued    ClipJobStatus = "queued"
	ClipJobStatusRunning   ClipJobStatus = "running"
	ClipJobStatusSucceeded ClipJobStatus = "succeeded"
	ClipJobStatusFailed    ClipJobStatus = "failed"
)

type ClipJob struct {
	ID            string
	UserID        string
	YouTubeURL    string
	MaxClips      int
	SkipRender    bool
	Status        ClipJobStatus
	Error         string
	RunDir        string
	Manifest      json.RawMessage
	Progress      int
	ProgressStage string
	CreatedAt     time.Time
	UpdatedAt     time.Time
	StartedAt     *time.Time
	CompletedAt   *time.Time
}

func (job *ClipJob) MarkRunning(now time.Time) {
	job.Status = ClipJobStatusRunning
	job.Error = ""
	job.Progress = max(job.Progress, 8)
	if job.ProgressStage == "" || job.ProgressStage == "Masuk queue" {
		job.ProgressStage = "Menyiapkan pipeline AI"
	}
	job.StartedAt = &now
	job.UpdatedAt = now
}

func (job *ClipJob) MarkSucceeded(now time.Time, runDir string, manifest json.RawMessage) {
	job.Status = ClipJobStatusSucceeded
	job.Error = ""
	job.RunDir = runDir
	job.Manifest = manifest
	job.Progress = 100
	job.ProgressStage = "Selesai"
	job.CompletedAt = &now
	job.UpdatedAt = now
}

func (job *ClipJob) MarkFailed(now time.Time, err error) {
	job.Status = ClipJobStatusFailed
	if err != nil {
		job.Error = err.Error()
	}
	if job.ProgressStage == "" {
		job.ProgressStage = "Gagal"
	}
	job.CompletedAt = &now
	job.UpdatedAt = now
}

func (job *ClipJob) UpdateProgress(now time.Time, progress int, stage string) {
	if progress < 0 {
		progress = 0
	}
	if progress > 99 && job.Status != ClipJobStatusSucceeded {
		progress = 99
	}
	if progress > 100 {
		progress = 100
	}
	if progress >= job.Progress {
		job.Progress = progress
	}
	if stage != "" {
		job.ProgressStage = stage
	}
	job.UpdatedAt = now
}
