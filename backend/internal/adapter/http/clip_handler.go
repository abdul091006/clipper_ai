package http

import (
	"encoding/json"
	"io"
	"mime"
	"net/http"
	"strconv"

	"github.com/go-chi/chi/v5"

	"clipper_ai/backend/internal/usecase"
)

type ClipHandler struct {
	clips *usecase.ClipService
}

type createClipJobRequest struct {
	YouTubeURL string `json:"youtube_url"`
}

type updateClipProgressRequest struct {
	Percent int    `json:"percent"`
	Stage   string `json:"stage"`
}

type renderedClipCallbackRequest struct {
	RunDir string          `json:"run_dir"`
	Done   int             `json:"done"`
	Total  int             `json:"total"`
	Clip   json.RawMessage `json:"clip"`
}

func NewClipHandler(clips *usecase.ClipService) *ClipHandler {
	return &ClipHandler{clips: clips}
}

func (handler *ClipHandler) CreateJob(w http.ResponseWriter, r *http.Request) {
	var request createClipJobRequest
	if err := decodeJSON(r, &request); err != nil {
		writeError(w, usecase.ErrInvalidInput)
		return
	}

	job, err := handler.clips.CreateJob(r.Context(), usecase.CreateClipJobInput{
		UserID:     userIDFromContext(r.Context()),
		YouTubeURL: request.YouTubeURL,
	})
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusAccepted, toClipJobResponse(job))
}

func (handler *ClipHandler) ListJobs(w http.ResponseWriter, r *http.Request) {
	limit := parseQueryInt(r, "limit", 20)
	offset := parseQueryInt(r, "offset", 0)
	jobs, err := handler.clips.ListJobs(r.Context(), userIDFromContext(r.Context()), limit, offset)
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusOK, toClipJobResponses(jobs))
}

func (handler *ClipHandler) GetJob(w http.ResponseWriter, r *http.Request) {
	job, err := handler.clips.GetJob(
		r.Context(),
		userIDFromContext(r.Context()),
		chi.URLParam(r, "id"),
	)
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusOK, toClipJobResponse(job))
}

func (handler *ClipHandler) ServeJobFile(w http.ResponseWriter, r *http.Request) {
	artifact, err := handler.clips.OpenJobVideo(
		r.Context(),
		userIDFromContext(r.Context()),
		chi.URLParam(r, "id"),
		chi.URLParam(r, "filename"),
	)
	if err != nil {
		writeError(w, err)
		return
	}
	defer artifact.Body.Close()

	w.Header().Set("Content-Type", artifact.ContentType)
	w.Header().Set("Content-Disposition", mime.FormatMediaType("attachment", map[string]string{
		"filename": artifact.Filename,
	}))
	if artifact.Size > 0 {
		w.Header().Set("Content-Length", strconv.FormatInt(artifact.Size, 10))
	}
	w.WriteHeader(http.StatusOK)
	_, _ = io.Copy(w, artifact.Body)
}

func (handler *ClipHandler) UpdateProgress(w http.ResponseWriter, r *http.Request) {
	var request updateClipProgressRequest
	if err := decodeJSON(r, &request); err != nil {
		writeError(w, usecase.ErrInvalidInput)
		return
	}

	err := handler.clips.UpdateJobProgress(
		r.Context(),
		chi.URLParam(r, "id"),
		r.Header.Get("X-Clipper-Progress-Token"),
		request.Percent,
		request.Stage,
	)
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusOK, envelope{"updated": true})
}

func (handler *ClipHandler) StoreRenderedClip(w http.ResponseWriter, r *http.Request) {
	var request renderedClipCallbackRequest
	if err := decodeJSON(r, &request); err != nil {
		writeError(w, usecase.ErrInvalidInput)
		return
	}

	err := handler.clips.StoreRenderedClip(
		r.Context(),
		usecase.StoreRenderedClipInput{
			JobID:  chi.URLParam(r, "id"),
			Token:  r.Header.Get("X-Clipper-Progress-Token"),
			RunDir: request.RunDir,
			Done:   request.Done,
			Total:  request.Total,
			Clip:   request.Clip,
		},
	)
	if err != nil {
		writeError(w, err)
		return
	}

	writeData(w, http.StatusOK, envelope{"stored": true})
}

func parseQueryInt(r *http.Request, key string, fallback int) int {
	value := r.URL.Query().Get(key)
	if value == "" {
		return fallback
	}
	parsed, err := strconv.Atoi(value)
	if err != nil {
		return fallback
	}
	return parsed
}
