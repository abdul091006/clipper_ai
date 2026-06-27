package http

import (
	"log/slog"
	nethttp "net/http"

	"github.com/go-chi/chi/v5"
	chimiddleware "github.com/go-chi/chi/v5/middleware"

	"clipper_ai/backend/internal/port"
	"clipper_ai/backend/internal/usecase"
)

type RouterConfig struct {
	Auth               *usecase.AuthService
	Clips              *usecase.ClipService
	TokenManager       port.TokenManager
	Logger             *slog.Logger
	CORSAllowedOrigins []string
}

func NewRouter(config RouterConfig) nethttp.Handler {
	router := chi.NewRouter()
	router.Use(chimiddleware.RequestID)
	router.Use(chimiddleware.RealIP)
	router.Use(recoverMiddleware)
	router.Use(corsMiddleware(config.CORSAllowedOrigins))

	authHandler := NewAuthHandler(config.Auth)
	clipHandler := NewClipHandler(config.Clips)

	router.Get("/health", func(w nethttp.ResponseWriter, r *nethttp.Request) {
		writeData(w, nethttp.StatusOK, envelope{"status": "ok"})
	})
	router.Post("/internal/clip-progress/{id}", clipHandler.UpdateProgress)
	router.Post("/internal/clip-artifacts/{id}", clipHandler.StoreRenderedClip)

	router.Route("/api/v1", func(api chi.Router) {
		api.Post("/auth/register", authHandler.Register)
		api.Post("/auth/login", authHandler.Login)

		api.Group(func(protected chi.Router) {
			protected.Use(authMiddleware(config.TokenManager))
			protected.Get("/me", authHandler.Me)
			protected.Post("/clips/jobs", clipHandler.CreateJob)
			protected.Get("/clips/jobs", clipHandler.ListJobs)
			protected.Get("/clips/jobs/{id}", clipHandler.GetJob)
			protected.Get("/clips/jobs/{id}/files/{filename}", clipHandler.ServeJobFile)
		})
	})

	return router
}
