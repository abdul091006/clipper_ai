package port

import (
	"context"
	"io"
)

type StoredArtifact struct {
	Key         string
	Filename    string
	ContentType string
	Size        int64
}

type ArtifactObject struct {
	Key         string
	Filename    string
	ContentType string
	Size        int64
	Body        io.ReadCloser
}

type ArtifactStorage interface {
	SaveFile(ctx context.Context, key string, path string, contentType string) (*StoredArtifact, error)
	Open(ctx context.Context, key string) (*ArtifactObject, error)
}
