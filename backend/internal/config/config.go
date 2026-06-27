package config

import (
	"errors"
	"os"
	"strconv"
	"strings"
	"time"
)

type Config struct {
	AppEnv    string
	HTTP      HTTPConfig
	Storage   StorageConfig
	Artifacts ArtifactStorageConfig
	Auth      AuthConfig
	AI        AIConfig
}

type HTTPConfig struct {
	Addr               string
	CORSAllowedOrigins []string
}

type StorageConfig struct {
	DatabaseURL   string
	RunMigrations bool
}

type ArtifactStorageConfig struct {
	Endpoint  string
	AccessKey string
	SecretKey string
	Bucket    string
	Region    string
	UseSSL    bool
}

type AuthConfig struct {
	JWTSecret      string
	AccessTokenTTL time.Duration
}

type AIConfig struct {
	ServiceURL              string
	PythonBin               string
	ProjectDir              string
	WorkDir                 string
	Scorer                  string
	GeminiModel             string
	Timeout                 time.Duration
	MaxConcurrentJobs       int
	ProgressCallbackBaseURL string
	ProgressCallbackToken   string
}

func Load() (Config, error) {
	cfg := Config{
		AppEnv: getEnv("APP_ENV", "development"),
		HTTP: HTTPConfig{
			Addr:               getEnv("HTTP_ADDR", ":8080"),
			CORSAllowedOrigins: getListEnv("CORS_ALLOWED_ORIGINS", []string{"http://localhost:3000"}),
		},
		Storage: StorageConfig{
			DatabaseURL:   os.Getenv("DATABASE_URL"),
			RunMigrations: getBoolEnv("RUN_MIGRATIONS", true),
		},
		Artifacts: ArtifactStorageConfig{
			Endpoint:  os.Getenv("MINIO_ENDPOINT"),
			AccessKey: getEnv("MINIO_ACCESS_KEY", "minioadmin"),
			SecretKey: getEnv("MINIO_SECRET_KEY", "minioadmin123"),
			Bucket:    getEnv("MINIO_BUCKET", "clipper-artifacts"),
			Region:    getEnv("MINIO_REGION", "us-east-1"),
			UseSSL:    getBoolEnv("MINIO_USE_SSL", false),
		},
		Auth: AuthConfig{
			JWTSecret:      getEnv("JWT_SECRET", "dev-secret-change-me"),
			AccessTokenTTL: getDurationEnv("ACCESS_TOKEN_TTL", 24*time.Hour),
		},
		AI: AIConfig{
			ServiceURL:  os.Getenv("AI_SERVICE_URL"),
			PythonBin:   getEnv("AI_PYTHON_BIN", "python"),
			ProjectDir:  getEnv("AI_PROJECT_DIR", "../ai"),
			WorkDir:     getEnv("AI_WORK_DIR", "runs"),
			Scorer:      getEnv("AI_SCORER", "auto"),
			GeminiModel: getEnv("AI_GEMINI_MODEL", "gemini-3.5-flash"),
			Timeout:     getDurationEnv("AI_TIMEOUT", 12*time.Hour),
			MaxConcurrentJobs: getIntEnv(
				"AI_MAX_CONCURRENT_JOBS",
				1,
			),
			ProgressCallbackBaseURL: strings.TrimRight(
				getEnv("PROGRESS_CALLBACK_BASE_URL", "http://localhost:8080"),
				"/",
			),
			ProgressCallbackToken: getEnv("PROGRESS_CALLBACK_TOKEN", "local-progress-token"),
		},
	}

	if cfg.Auth.JWTSecret == "" {
		return Config{}, errors.New("JWT_SECRET cannot be empty")
	}
	if cfg.AI.Timeout <= 0 {
		return Config{}, errors.New("AI_TIMEOUT must be positive")
	}
	if cfg.AI.MaxConcurrentJobs <= 0 {
		return Config{}, errors.New("AI_MAX_CONCURRENT_JOBS must be positive")
	}

	return cfg, nil
}

func getEnv(key string, fallback string) string {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}
	return value
}

func getBoolEnv(key string, fallback bool) bool {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}

	parsed, err := strconv.ParseBool(value)
	if err != nil {
		return fallback
	}
	return parsed
}

func getDurationEnv(key string, fallback time.Duration) time.Duration {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}

	parsed, err := time.ParseDuration(value)
	if err != nil {
		return fallback
	}
	return parsed
}

func getIntEnv(key string, fallback int) int {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}

	parsed, err := strconv.Atoi(value)
	if err != nil {
		return fallback
	}
	return parsed
}

func getListEnv(key string, fallback []string) []string {
	value := os.Getenv(key)
	if value == "" {
		return fallback
	}

	parts := strings.Split(value, ",")
	result := make([]string, 0, len(parts))
	for _, part := range parts {
		item := strings.TrimSpace(part)
		if item != "" {
			result = append(result, item)
		}
	}
	if len(result) == 0 {
		return fallback
	}
	return result
}
