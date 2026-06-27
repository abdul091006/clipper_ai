package main

import (
	"context"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"clipper_ai/backend/internal/adapter/ai"
	"clipper_ai/backend/internal/adapter/artifact"
	httpadapter "clipper_ai/backend/internal/adapter/http"
	"clipper_ai/backend/internal/adapter/security"
	"clipper_ai/backend/internal/adapter/storage/memory"
	"clipper_ai/backend/internal/adapter/storage/postgres"
	"clipper_ai/backend/internal/config"
	"clipper_ai/backend/internal/port"
	"clipper_ai/backend/internal/usecase"
)

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{}))

	cfg, err := config.Load()
	if err != nil {
		logger.Error("load config", "error", err)
		os.Exit(1)
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	repositories, closeStorage, err := buildRepositories(ctx, cfg, logger)
	if err != nil {
		logger.Error("init storage", "error", err)
		os.Exit(1)
	}
	defer closeStorage()

	passwordHasher := security.NewBcryptPasswordHasher(security.DefaultBcryptCost)
	tokenManager := security.NewJWTTokenManager(cfg.Auth.JWTSecret, cfg.Auth.AccessTokenTTL)
	aiRunner := buildAIRunner(cfg, logger)
	artifactStorage, err := buildArtifactStorage(ctx, cfg, logger)
	if err != nil {
		logger.Error("init artifact storage", "error", err)
		os.Exit(1)
	}

	authService := usecase.NewAuthService(usecase.AuthServiceConfig{
		Users:          repositories.Users,
		PasswordHasher: passwordHasher,
		TokenManager:   tokenManager,
	})
	clipService := usecase.NewClipService(usecase.ClipServiceConfig{
		Jobs:                    repositories.ClipJobs,
		Runner:                  aiRunner,
		Artifacts:               artifactStorage,
		Logger:                  logger,
		MaxConcurrentJobs:       cfg.AI.MaxConcurrentJobs,
		ProgressCallbackBaseURL: cfg.AI.ProgressCallbackBaseURL,
		ProgressCallbackToken:   cfg.AI.ProgressCallbackToken,
	})
	if err := clipService.RecoverActiveJobs(ctx); err != nil {
		logger.Error("recover active clip jobs", "error", err)
	}

	router := httpadapter.NewRouter(httpadapter.RouterConfig{
		Auth:               authService,
		Clips:              clipService,
		TokenManager:       tokenManager,
		Logger:             logger,
		CORSAllowedOrigins: cfg.HTTP.CORSAllowedOrigins,
	})

	server := &http.Server{
		Addr:              cfg.HTTP.Addr,
		Handler:           router,
		ReadHeaderTimeout: 10 * time.Second,
	}

	go func() {
		logger.Info("backend started", "addr", cfg.HTTP.Addr, "env", cfg.AppEnv)
		if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			logger.Error("http server failed", "error", err)
			stop()
		}
	}()

	<-ctx.Done()

	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := server.Shutdown(shutdownCtx); err != nil {
		logger.Error("http shutdown failed", "error", err)
	}
}

func buildAIRunner(cfg config.Config, logger *slog.Logger) port.AIRunner {
	if cfg.AI.ServiceURL != "" {
		logger.Info("using ai http service", "url", cfg.AI.ServiceURL)
		return ai.NewHTTPRunner(cfg.AI)
	}

	logger.Info("using local python ai runner", "project_dir", cfg.AI.ProjectDir)
	return ai.NewPythonRunner(cfg.AI, logger)
}

func buildArtifactStorage(
	ctx context.Context,
	cfg config.Config,
	logger *slog.Logger,
) (port.ArtifactStorage, error) {
	if cfg.Artifacts.Endpoint == "" {
		logger.Info("artifact storage disabled")
		return nil, nil
	}

	store, err := artifact.NewMinIOStorage(artifact.MinIOConfig{
		Endpoint:  cfg.Artifacts.Endpoint,
		AccessKey: cfg.Artifacts.AccessKey,
		SecretKey: cfg.Artifacts.SecretKey,
		Bucket:    cfg.Artifacts.Bucket,
		Region:    cfg.Artifacts.Region,
		UseSSL:    cfg.Artifacts.UseSSL,
	})
	if err != nil {
		return nil, err
	}
	if err := store.EnsureBucket(ctx); err != nil {
		return nil, err
	}

	logger.Info("using minio artifact storage", "endpoint", cfg.Artifacts.Endpoint, "bucket", cfg.Artifacts.Bucket)
	return store, nil
}

type repositories struct {
	Users    port.UserRepository
	ClipJobs port.ClipJobRepository
}

func buildRepositories(
	ctx context.Context,
	cfg config.Config,
	logger *slog.Logger,
) (repositories, func(), error) {
	if cfg.Storage.DatabaseURL == "" {
		store := memory.NewStore()
		logger.Info("using in-memory storage")
		return repositories{Users: store, ClipJobs: store}, func() {}, nil
	}

	pool, err := postgres.Open(ctx, cfg.Storage.DatabaseURL)
	if err != nil {
		return repositories{}, nil, err
	}

	if cfg.Storage.RunMigrations {
		if err := postgres.RunMigrations(ctx, pool); err != nil {
			pool.Close()
			return repositories{}, nil, err
		}
	}

	store := postgres.NewStore(pool)
	logger.Info("using postgres storage")
	return repositories{Users: store, ClipJobs: store}, pool.Close, nil
}
