package ai

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"

	"clipper_ai/backend/internal/config"
	"clipper_ai/backend/internal/port"
)

type HTTPRunner struct {
	client      *http.Client
	serviceURL  string
	scorer      string
	geminiModel string
	timeout     time.Duration
}

type httpClipRequest struct {
	JobID                 string `json:"job_id,omitempty"`
	YouTubeURL            string `json:"youtube_url"`
	Scorer                string `json:"scorer"`
	GeminiModel           string `json:"gemini_model"`
	ProgressCallbackURL   string `json:"progress_callback_url,omitempty"`
	ProgressCallbackToken string `json:"progress_callback_token,omitempty"`
	ArtifactCallbackURL   string `json:"artifact_callback_url,omitempty"`
	ArtifactCallbackToken string `json:"artifact_callback_token,omitempty"`
}

type httpClipResponse struct {
	RunDir   string          `json:"run_dir"`
	Manifest json.RawMessage `json:"manifest"`
}

func NewHTTPRunner(config config.AIConfig) *HTTPRunner {
	return &HTTPRunner{
		client:      &http.Client{Timeout: config.Timeout},
		serviceURL:  strings.TrimRight(config.ServiceURL, "/"),
		scorer:      config.Scorer,
		geminiModel: config.GeminiModel,
		timeout:     config.Timeout,
	}
}

func (runner *HTTPRunner) RunClipper(
	ctx context.Context,
	request port.ClipRequest,
) (*port.ClipResult, error) {
	payload := httpClipRequest{
		JobID:                 request.JobID,
		YouTubeURL:            request.YouTubeURL,
		Scorer:                runner.scorer,
		GeminiModel:           runner.geminiModel,
		ProgressCallbackURL:   request.ProgressCallbackURL,
		ProgressCallbackToken: request.ProgressCallbackToken,
		ArtifactCallbackURL:   request.ArtifactCallbackURL,
		ArtifactCallbackToken: request.ArtifactCallbackToken,
	}
	body, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}

	httpRequest, err := http.NewRequestWithContext(
		ctx,
		http.MethodPost,
		runner.serviceURL+"/clip",
		bytes.NewReader(body),
	)
	if err != nil {
		return nil, err
	}
	httpRequest.Header.Set("Content-Type", "application/json")

	response, err := runner.client.Do(httpRequest)
	if err != nil {
		return nil, fmt.Errorf("ai service request failed after %s: %w", runner.timeout, err)
	}
	defer response.Body.Close()

	responseBody, err := io.ReadAll(response.Body)
	if err != nil {
		return nil, err
	}
	if response.StatusCode < 200 || response.StatusCode >= 300 {
		return nil, fmt.Errorf("ai service returned %d: %s", response.StatusCode, strings.TrimSpace(string(responseBody)))
	}

	var clipResponse httpClipResponse
	if err := json.Unmarshal(responseBody, &clipResponse); err != nil {
		return nil, fmt.Errorf("decode ai service response: %w", err)
	}
	if clipResponse.RunDir == "" {
		return nil, fmt.Errorf("ai service response missing run_dir")
	}
	if !json.Valid(clipResponse.Manifest) {
		return nil, fmt.Errorf("ai service response manifest is invalid")
	}

	return &port.ClipResult{
		RunDir:   clipResponse.RunDir,
		Manifest: clipResponse.Manifest,
		Stdout:   string(responseBody),
	}, nil
}
