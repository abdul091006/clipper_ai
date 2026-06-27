package http

import (
	"net/http"

	"clipper_ai/backend/internal/usecase"
)

type AuthHandler struct {
	auth *usecase.AuthService
}

type registerRequest struct {
	Name     string `json:"name"`
	Email    string `json:"email"`
	Password string `json:"password"`
}

type loginRequest struct {
	Email    string `json:"email"`
	Password string `json:"password"`
}

func NewAuthHandler(auth *usecase.AuthService) *AuthHandler {
	return &AuthHandler{auth: auth}
}

func (handler *AuthHandler) Register(w http.ResponseWriter, r *http.Request) {
	var request registerRequest
	if err := decodeJSON(r, &request); err != nil {
		writeError(w, usecase.ErrInvalidInput)
		return
	}

	result, err := handler.auth.Register(r.Context(), usecase.RegisterInput{
		Name:     request.Name,
		Email:    request.Email,
		Password: request.Password,
	})
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusCreated, toAuthResponse(result.User, result.AccessToken))
}

func (handler *AuthHandler) Login(w http.ResponseWriter, r *http.Request) {
	var request loginRequest
	if err := decodeJSON(r, &request); err != nil {
		writeError(w, usecase.ErrInvalidCredential)
		return
	}

	result, err := handler.auth.Login(r.Context(), usecase.LoginInput{
		Email:    request.Email,
		Password: request.Password,
	})
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusOK, toAuthResponse(result.User, result.AccessToken))
}

func (handler *AuthHandler) Me(w http.ResponseWriter, r *http.Request) {
	user, err := handler.auth.GetProfile(r.Context(), userIDFromContext(r.Context()))
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusOK, toUserResponse(user))
}
