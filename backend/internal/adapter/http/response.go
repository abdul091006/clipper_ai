package http

import (
	"encoding/json"
	"errors"
	nethttp "net/http"

	"clipper_ai/backend/internal/port"
	"clipper_ai/backend/internal/usecase"
)

type envelope map[string]any

func writeJSON(w nethttp.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(payload)
}

func writeData(w nethttp.ResponseWriter, status int, data any) {
	writeJSON(w, status, envelope{"data": data})
}

func writeError(w nethttp.ResponseWriter, err error) {
	status := usecase.ToHTTPStatus(err)
	code := "internal_error"
	message := "internal server error"

	switch {
	case errors.Is(err, usecase.ErrInvalidInput):
		code = "invalid_input"
		message = "invalid request input"
	case errors.Is(err, usecase.ErrInvalidCredential):
		code = "invalid_credentials"
		message = "invalid email or password"
	case errors.Is(err, usecase.ErrUnauthorized):
		code = "unauthorized"
		message = "authentication required"
	case errors.Is(err, usecase.ErrForbidden):
		code = "forbidden"
		message = "forbidden"
	case errors.Is(err, port.ErrNotFound):
		code = "not_found"
		message = "resource not found"
	case errors.Is(err, port.ErrConflict):
		code = "conflict"
		message = "resource already exists"
	}

	writeJSON(w, status, envelope{
		"error": envelope{
			"code":    code,
			"message": message,
		},
	})
}

func decodeJSON(r *nethttp.Request, target any) error {
	decoder := json.NewDecoder(r.Body)
	decoder.DisallowUnknownFields()
	return decoder.Decode(target)
}
