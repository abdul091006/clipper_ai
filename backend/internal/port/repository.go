package port

import (
	"context"

	"clipper_ai/backend/internal/domain"
)

type UserRepository interface {
	CreateUser(ctx context.Context, user *domain.User) error
	FindUserByEmail(ctx context.Context, email string) (*domain.User, error)
	FindUserByID(ctx context.Context, id string) (*domain.User, error)
}

type ClipJobRepository interface {
	CreateClipJob(ctx context.Context, job *domain.ClipJob) error
	FindClipJobByID(ctx context.Context, id string) (*domain.ClipJob, error)
	ListClipJobsByUserID(ctx context.Context, userID string, limit int, offset int) ([]*domain.ClipJob, error)
	ListActiveClipJobs(ctx context.Context, limit int) ([]*domain.ClipJob, error)
	UpdateClipJob(ctx context.Context, job *domain.ClipJob) error
}
