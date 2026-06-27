package usecase

import (
	"context"
	"errors"
	"testing"
	"time"

	"clipper_ai/backend/internal/adapter/security"
	"clipper_ai/backend/internal/adapter/storage/memory"
	"clipper_ai/backend/internal/port"
)

func TestAuthServiceRegisterAndLogin(t *testing.T) {
	t.Parallel()

	store := memory.NewStore()
	service := NewAuthService(AuthServiceConfig{
		Users:          store,
		PasswordHasher: security.NewBcryptPasswordHasher(4),
		TokenManager:   security.NewJWTTokenManager("test-secret", time.Hour),
	})

	ctx := context.Background()
	registered, err := service.Register(ctx, RegisterInput{
		Name:     "Creator",
		Email:    "Creator@Example.com",
		Password: "secret123",
	})
	if err != nil {
		t.Fatalf("register: %v", err)
	}
	if registered.User.Email != "creator@example.com" {
		t.Fatalf("expected normalized email, got %q", registered.User.Email)
	}
	if registered.AccessToken == "" {
		t.Fatal("expected access token")
	}

	loggedIn, err := service.Login(ctx, LoginInput{
		Email:    "creator@example.com",
		Password: "secret123",
	})
	if err != nil {
		t.Fatalf("login: %v", err)
	}
	if loggedIn.User.ID != registered.User.ID {
		t.Fatalf("expected same user id, got %q", loggedIn.User.ID)
	}

	_, err = service.Register(ctx, RegisterInput{
		Name:     "Creator",
		Email:    "creator@example.com",
		Password: "secret123",
	})
	if !errors.Is(err, port.ErrConflict) {
		t.Fatalf("expected conflict, got %v", err)
	}
}

func TestAuthServiceRejectsInvalidLogin(t *testing.T) {
	t.Parallel()

	store := memory.NewStore()
	service := NewAuthService(AuthServiceConfig{
		Users:          store,
		PasswordHasher: security.NewBcryptPasswordHasher(4),
		TokenManager:   security.NewJWTTokenManager("test-secret", time.Hour),
	})

	_, err := service.Login(context.Background(), LoginInput{
		Email:    "missing@example.com",
		Password: "secret123",
	})
	if !errors.Is(err, ErrInvalidCredential) {
		t.Fatalf("expected invalid credential, got %v", err)
	}
}
