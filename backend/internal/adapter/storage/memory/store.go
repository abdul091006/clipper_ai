package memory

import (
	"context"
	"sort"
	"sync"

	"clipper_ai/backend/internal/domain"
	"clipper_ai/backend/internal/port"
)

type Store struct {
	mu            sync.RWMutex
	usersByID     map[string]*domain.User
	userIDByEmail map[string]string
	jobsByID      map[string]*domain.ClipJob
}

func NewStore() *Store {
	return &Store{
		usersByID:     make(map[string]*domain.User),
		userIDByEmail: make(map[string]string),
		jobsByID:      make(map[string]*domain.ClipJob),
	}
}

func (store *Store) CreateUser(_ context.Context, user *domain.User) error {
	store.mu.Lock()
	defer store.mu.Unlock()

	if _, exists := store.userIDByEmail[user.Email]; exists {
		return port.ErrConflict
	}

	store.usersByID[user.ID] = cloneUser(user)
	store.userIDByEmail[user.Email] = user.ID
	return nil
}

func (store *Store) FindUserByEmail(_ context.Context, email string) (*domain.User, error) {
	store.mu.RLock()
	defer store.mu.RUnlock()

	userID, exists := store.userIDByEmail[email]
	if !exists {
		return nil, port.ErrNotFound
	}
	return cloneUser(store.usersByID[userID]), nil
}

func (store *Store) FindUserByID(_ context.Context, id string) (*domain.User, error) {
	store.mu.RLock()
	defer store.mu.RUnlock()

	user, exists := store.usersByID[id]
	if !exists {
		return nil, port.ErrNotFound
	}
	return cloneUser(user), nil
}

func (store *Store) CreateClipJob(_ context.Context, job *domain.ClipJob) error {
	store.mu.Lock()
	defer store.mu.Unlock()

	if _, exists := store.jobsByID[job.ID]; exists {
		return port.ErrConflict
	}

	store.jobsByID[job.ID] = cloneClipJob(job)
	return nil
}

func (store *Store) FindClipJobByID(_ context.Context, id string) (*domain.ClipJob, error) {
	store.mu.RLock()
	defer store.mu.RUnlock()

	job, exists := store.jobsByID[id]
	if !exists {
		return nil, port.ErrNotFound
	}
	return cloneClipJob(job), nil
}

func (store *Store) ListClipJobsByUserID(
	_ context.Context,
	userID string,
	limit int,
	offset int,
) ([]*domain.ClipJob, error) {
	store.mu.RLock()
	defer store.mu.RUnlock()

	jobs := make([]*domain.ClipJob, 0)
	for _, job := range store.jobsByID {
		if job.UserID == userID {
			jobs = append(jobs, cloneClipJob(job))
		}
	}

	sort.Slice(jobs, func(i int, j int) bool {
		return jobs[i].CreatedAt.After(jobs[j].CreatedAt)
	})

	if offset >= len(jobs) {
		return []*domain.ClipJob{}, nil
	}

	end := offset + limit
	if end > len(jobs) {
		end = len(jobs)
	}
	return jobs[offset:end], nil
}

func (store *Store) ListActiveClipJobs(
	_ context.Context,
	limit int,
) ([]*domain.ClipJob, error) {
	store.mu.RLock()
	defer store.mu.RUnlock()

	if limit <= 0 {
		limit = 50
	}

	jobs := make([]*domain.ClipJob, 0)
	for _, job := range store.jobsByID {
		if job.Status == domain.ClipJobStatusQueued || job.Status == domain.ClipJobStatusRunning {
			jobs = append(jobs, cloneClipJob(job))
		}
	}

	sort.Slice(jobs, func(i int, j int) bool {
		return jobs[i].CreatedAt.Before(jobs[j].CreatedAt)
	})

	if len(jobs) > limit {
		return jobs[:limit], nil
	}
	return jobs, nil
}

func (store *Store) UpdateClipJob(_ context.Context, job *domain.ClipJob) error {
	store.mu.Lock()
	defer store.mu.Unlock()

	if _, exists := store.jobsByID[job.ID]; !exists {
		return port.ErrNotFound
	}

	store.jobsByID[job.ID] = cloneClipJob(job)
	return nil
}

func cloneUser(user *domain.User) *domain.User {
	if user == nil {
		return nil
	}
	clone := *user
	return &clone
}

func cloneClipJob(job *domain.ClipJob) *domain.ClipJob {
	if job == nil {
		return nil
	}

	clone := *job
	if job.Manifest != nil {
		clone.Manifest = append([]byte(nil), job.Manifest...)
	}
	if job.StartedAt != nil {
		startedAt := *job.StartedAt
		clone.StartedAt = &startedAt
	}
	if job.CompletedAt != nil {
		completedAt := *job.CompletedAt
		clone.CompletedAt = &completedAt
	}
	return &clone
}
