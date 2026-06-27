package http

import (
	"encoding/json"
	"time"

	"clipper_ai/backend/internal/domain"
)

type userResponse struct {
	ID        string    `json:"id"`
	Name      string    `json:"name"`
	Email     string    `json:"email"`
	CreatedAt time.Time `json:"created_at"`
}

type authResponse struct {
	AccessToken string       `json:"access_token"`
	TokenType   string       `json:"token_type"`
	User        userResponse `json:"user"`
}

type clipJobResponse struct {
	ID            string          `json:"id"`
	YouTubeURL    string          `json:"youtube_url"`
	Status        string          `json:"status"`
	Error         string          `json:"error,omitempty"`
	RunDir        string          `json:"run_dir,omitempty"`
	Manifest      json.RawMessage `json:"manifest,omitempty"`
	Progress      int             `json:"progress_percent"`
	ProgressStage string          `json:"progress_stage"`
	CreatedAt     time.Time       `json:"created_at"`
	UpdatedAt     time.Time       `json:"updated_at"`
	StartedAt     *time.Time      `json:"started_at,omitempty"`
	CompletedAt   *time.Time      `json:"completed_at,omitempty"`
}

func toUserResponse(user *domain.User) userResponse {
	return userResponse{
		ID:        user.ID,
		Name:      user.Name,
		Email:     user.Email,
		CreatedAt: user.CreatedAt,
	}
}

func toAuthResponse(result *domain.User, token string) authResponse {
	return authResponse{
		AccessToken: token,
		TokenType:   "Bearer",
		User:        toUserResponse(result),
	}
}

func toClipJobResponse(job *domain.ClipJob) clipJobResponse {
	return clipJobResponse{
		ID:            job.ID,
		YouTubeURL:    job.YouTubeURL,
		Status:        string(job.Status),
		Error:         job.Error,
		RunDir:        job.RunDir,
		Manifest:      job.Manifest,
		Progress:      job.Progress,
		ProgressStage: job.ProgressStage,
		CreatedAt:     job.CreatedAt,
		UpdatedAt:     job.UpdatedAt,
		StartedAt:     job.StartedAt,
		CompletedAt:   job.CompletedAt,
	}
}

func toClipJobResponses(jobs []*domain.ClipJob) []clipJobResponse {
	responses := make([]clipJobResponse, 0, len(jobs))
	for _, job := range jobs {
		responses = append(responses, toClipJobResponse(job))
	}
	return responses
}
