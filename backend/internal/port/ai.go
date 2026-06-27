package port

import (
	"context"
	"encoding/json"
)

type ClipRequest struct {
	JobID                 string
	YouTubeURL            string
	ProgressCallbackURL   string
	ProgressCallbackToken string
	ArtifactCallbackURL   string
	ArtifactCallbackToken string
}

type ClipResult struct {
	RunDir   string
	Manifest json.RawMessage
	Stdout   string
}

type AIRunner interface {
	RunClipper(ctx context.Context, request ClipRequest) (*ClipResult, error)
}
