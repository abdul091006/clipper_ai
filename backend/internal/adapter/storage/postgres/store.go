package postgres

import (
	"context"
	"encoding/json"
	"errors"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgxpool"

	"clipper_ai/backend/internal/domain"
	"clipper_ai/backend/internal/port"
)

type Store struct {
	pool *pgxpool.Pool
}

func NewStore(pool *pgxpool.Pool) *Store {
	return &Store{pool: pool}
}

func (store *Store) CreateUser(ctx context.Context, user *domain.User) error {
	_, err := store.pool.Exec(
		ctx,
		`
		INSERT INTO users (id, name, email, password_hash, created_at, updated_at)
		VALUES ($1, $2, $3, $4, $5, $6)
		`,
		user.ID,
		user.Name,
		user.Email,
		user.PasswordHash,
		user.CreatedAt,
		user.UpdatedAt,
	)
	return mapPostgresError(err)
}

func (store *Store) FindUserByEmail(ctx context.Context, email string) (*domain.User, error) {
	return store.scanUser(
		store.pool.QueryRow(
			ctx,
			`
			SELECT id, name, email, password_hash, created_at, updated_at
			FROM users
			WHERE email = $1
			`,
			email,
		),
	)
}

func (store *Store) FindUserByID(ctx context.Context, id string) (*domain.User, error) {
	return store.scanUser(
		store.pool.QueryRow(
			ctx,
			`
			SELECT id, name, email, password_hash, created_at, updated_at
			FROM users
			WHERE id = $1
			`,
			id,
		),
	)
}

func (store *Store) CreateClipJob(ctx context.Context, job *domain.ClipJob) error {
	_, err := store.pool.Exec(
		ctx,
		`
		INSERT INTO clip_jobs (
			id, user_id, youtube_url, max_clips, skip_render, status, error,
			run_dir, manifest, progress_percent, progress_stage,
			created_at, updated_at, started_at, completed_at
		)
		VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
		`,
		job.ID,
		job.UserID,
		job.YouTubeURL,
		job.MaxClips,
		job.SkipRender,
		job.Status,
		job.Error,
		job.RunDir,
		nullableJSON(job.Manifest),
		job.Progress,
		job.ProgressStage,
		job.CreatedAt,
		job.UpdatedAt,
		job.StartedAt,
		job.CompletedAt,
	)
	return mapPostgresError(err)
}

func (store *Store) FindClipJobByID(ctx context.Context, id string) (*domain.ClipJob, error) {
	return store.scanClipJob(
		store.pool.QueryRow(
			ctx,
			`
			SELECT id, user_id, youtube_url, max_clips, skip_render, status, error,
				run_dir, manifest, progress_percent, progress_stage,
				created_at, updated_at, started_at, completed_at
			FROM clip_jobs
			WHERE id = $1
			`,
			id,
		),
	)
}

func (store *Store) ListClipJobsByUserID(
	ctx context.Context,
	userID string,
	limit int,
	offset int,
) ([]*domain.ClipJob, error) {
	rows, err := store.pool.Query(
		ctx,
		`
		SELECT id, user_id, youtube_url, max_clips, skip_render, status, error,
			run_dir, manifest, progress_percent, progress_stage,
			created_at, updated_at, started_at, completed_at
		FROM clip_jobs
		WHERE user_id = $1
		ORDER BY created_at DESC
		LIMIT $2 OFFSET $3
		`,
		userID,
		limit,
		offset,
	)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	jobs := make([]*domain.ClipJob, 0)
	for rows.Next() {
		job, err := store.scanClipJob(rows)
		if err != nil {
			return nil, err
		}
		jobs = append(jobs, job)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return jobs, nil
}

func (store *Store) ListActiveClipJobs(ctx context.Context, limit int) ([]*domain.ClipJob, error) {
	if limit <= 0 {
		limit = 50
	}

	rows, err := store.pool.Query(
		ctx,
		`
		SELECT id, user_id, youtube_url, max_clips, skip_render, status, error,
			run_dir, manifest, progress_percent, progress_stage,
			created_at, updated_at, started_at, completed_at
		FROM clip_jobs
		WHERE status IN ($1, $2)
		ORDER BY created_at ASC
		LIMIT $3
		`,
		domain.ClipJobStatusQueued,
		domain.ClipJobStatusRunning,
		limit,
	)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	jobs := make([]*domain.ClipJob, 0)
	for rows.Next() {
		job, err := store.scanClipJob(rows)
		if err != nil {
			return nil, err
		}
		jobs = append(jobs, job)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return jobs, nil
}

func (store *Store) UpdateClipJob(ctx context.Context, job *domain.ClipJob) error {
	commandTag, err := store.pool.Exec(
		ctx,
		`
		UPDATE clip_jobs
		SET status = $2,
			error = $3,
			run_dir = $4,
			manifest = $5,
			progress_percent = $6,
			progress_stage = $7,
			updated_at = $8,
			started_at = $9,
			completed_at = $10
		WHERE id = $1
		`,
		job.ID,
		job.Status,
		job.Error,
		job.RunDir,
		nullableJSON(job.Manifest),
		job.Progress,
		job.ProgressStage,
		job.UpdatedAt,
		job.StartedAt,
		job.CompletedAt,
	)
	if err != nil {
		return mapPostgresError(err)
	}
	if commandTag.RowsAffected() == 0 {
		return port.ErrNotFound
	}
	return nil
}

type rowScanner interface {
	Scan(dest ...any) error
}

func (store *Store) scanUser(row rowScanner) (*domain.User, error) {
	user := &domain.User{}
	if err := row.Scan(
		&user.ID,
		&user.Name,
		&user.Email,
		&user.PasswordHash,
		&user.CreatedAt,
		&user.UpdatedAt,
	); err != nil {
		return nil, mapPostgresError(err)
	}
	return user, nil
}

func (store *Store) scanClipJob(row rowScanner) (*domain.ClipJob, error) {
	job := &domain.ClipJob{}
	var status string
	var manifest []byte
	if err := row.Scan(
		&job.ID,
		&job.UserID,
		&job.YouTubeURL,
		&job.MaxClips,
		&job.SkipRender,
		&status,
		&job.Error,
		&job.RunDir,
		&manifest,
		&job.Progress,
		&job.ProgressStage,
		&job.CreatedAt,
		&job.UpdatedAt,
		&job.StartedAt,
		&job.CompletedAt,
	); err != nil {
		return nil, mapPostgresError(err)
	}

	job.Status = domain.ClipJobStatus(status)
	if len(manifest) > 0 {
		job.Manifest = json.RawMessage(append([]byte(nil), manifest...))
	}
	return job, nil
}

func mapPostgresError(err error) error {
	if err == nil {
		return nil
	}
	if errors.Is(err, pgx.ErrNoRows) {
		return port.ErrNotFound
	}

	var pgErr *pgconn.PgError
	if errors.As(err, &pgErr) && pgErr.Code == "23505" {
		return port.ErrConflict
	}

	return err
}

func nullableJSON(payload json.RawMessage) any {
	if len(payload) == 0 {
		return nil
	}
	return []byte(payload)
}
