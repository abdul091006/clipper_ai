package security

import (
	"context"
	"errors"
	"time"

	"github.com/golang-jwt/jwt/v5"

	"clipper_ai/backend/internal/port"
)

var ErrInvalidToken = errors.New("invalid token")

type JWTTokenManager struct {
	secret []byte
	ttl    time.Duration
}

type jwtClaims struct {
	UserID string `json:"user_id"`
	jwt.RegisteredClaims
}

func NewJWTTokenManager(secret string, ttl time.Duration) *JWTTokenManager {
	return &JWTTokenManager{secret: []byte(secret), ttl: ttl}
}

func (manager *JWTTokenManager) Generate(_ context.Context, claims port.TokenClaims) (string, error) {
	now := time.Now().UTC()
	token := jwt.NewWithClaims(jwt.SigningMethodHS256, jwtClaims{
		UserID: claims.UserID,
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   claims.UserID,
			IssuedAt:  jwt.NewNumericDate(now),
			ExpiresAt: jwt.NewNumericDate(now.Add(manager.ttl)),
		},
	})

	return token.SignedString(manager.secret)
}

func (manager *JWTTokenManager) Parse(_ context.Context, rawToken string) (port.TokenClaims, error) {
	parsed, err := jwt.ParseWithClaims(rawToken, &jwtClaims{}, func(token *jwt.Token) (any, error) {
		if token.Method != jwt.SigningMethodHS256 {
			return nil, ErrInvalidToken
		}
		return manager.secret, nil
	})
	if err != nil || !parsed.Valid {
		return port.TokenClaims{}, ErrInvalidToken
	}

	claims, ok := parsed.Claims.(*jwtClaims)
	if !ok || claims.UserID == "" {
		return port.TokenClaims{}, ErrInvalidToken
	}

	return port.TokenClaims{UserID: claims.UserID}, nil
}
