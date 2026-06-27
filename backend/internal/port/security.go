package port

import "context"

type PasswordHasher interface {
	Hash(password string) (string, error)
	Compare(password string, encodedHash string) error
}

type TokenClaims struct {
	UserID string
}

type TokenManager interface {
	Generate(ctx context.Context, claims TokenClaims) (string, error)
	Parse(ctx context.Context, token string) (TokenClaims, error)
}
