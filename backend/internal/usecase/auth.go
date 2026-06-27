package usecase

import (
	"context"
	"errors"
	"net/mail"
	"strings"
	"time"

	"clipper_ai/backend/internal/domain"
	"clipper_ai/backend/internal/port"
	"clipper_ai/backend/internal/shared/id"
)

type AuthServiceConfig struct {
	Users          port.UserRepository
	PasswordHasher port.PasswordHasher
	TokenManager   port.TokenManager
}

type AuthService struct {
	users          port.UserRepository
	passwordHasher port.PasswordHasher
	tokenManager   port.TokenManager
}

type RegisterInput struct {
	Name     string
	Email    string
	Password string
}

type LoginInput struct {
	Email    string
	Password string
}

type AuthResult struct {
	User        *domain.User
	AccessToken string
}

func NewAuthService(config AuthServiceConfig) *AuthService {
	return &AuthService{
		users:          config.Users,
		passwordHasher: config.PasswordHasher,
		tokenManager:   config.TokenManager,
	}
}

func (service *AuthService) Register(ctx context.Context, input RegisterInput) (*AuthResult, error) {
	name := strings.TrimSpace(input.Name)
	email := normalizeEmail(input.Email)
	if name == "" || !isValidEmail(email) || len(input.Password) < 8 {
		return nil, ErrInvalidInput
	}

	passwordHash, err := service.passwordHasher.Hash(input.Password)
	if err != nil {
		return nil, err
	}

	now := time.Now().UTC()
	user := &domain.User{
		ID:           id.New(),
		Name:         name,
		Email:        email,
		PasswordHash: passwordHash,
		CreatedAt:    now,
		UpdatedAt:    now,
	}

	if err := service.users.CreateUser(ctx, user); err != nil {
		return nil, err
	}

	token, err := service.tokenManager.Generate(ctx, port.TokenClaims{UserID: user.ID})
	if err != nil {
		return nil, err
	}

	return &AuthResult{User: user, AccessToken: token}, nil
}

func (service *AuthService) Login(ctx context.Context, input LoginInput) (*AuthResult, error) {
	email := normalizeEmail(input.Email)
	if !isValidEmail(email) || input.Password == "" {
		return nil, ErrInvalidCredential
	}

	user, err := service.users.FindUserByEmail(ctx, email)
	if err != nil {
		if errors.Is(err, port.ErrNotFound) {
			return nil, ErrInvalidCredential
		}
		return nil, err
	}

	if err := service.passwordHasher.Compare(input.Password, user.PasswordHash); err != nil {
		return nil, ErrInvalidCredential
	}

	token, err := service.tokenManager.Generate(ctx, port.TokenClaims{UserID: user.ID})
	if err != nil {
		return nil, err
	}

	return &AuthResult{User: user, AccessToken: token}, nil
}

func (service *AuthService) GetProfile(ctx context.Context, userID string) (*domain.User, error) {
	if userID == "" {
		return nil, ErrUnauthorized
	}
	return service.users.FindUserByID(ctx, userID)
}

func normalizeEmail(email string) string {
	return strings.ToLower(strings.TrimSpace(email))
}

func isValidEmail(email string) bool {
	if email == "" {
		return false
	}
	_, err := mail.ParseAddress(email)
	return err == nil
}
