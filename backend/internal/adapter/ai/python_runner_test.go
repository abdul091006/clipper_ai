package ai

import (
	"path/filepath"
	"testing"
	"time"

	"clipper_ai/backend/internal/config"
)

func TestExtractRunDir(t *testing.T) {
	t.Parallel()

	runDir, err := extractRunDir("Done: runs/clipper-20260611-120000\nSelected clips: 3\n")
	if err != nil {
		t.Fatalf("extract run dir: %v", err)
	}
	if runDir != "runs/clipper-20260611-120000" {
		t.Fatalf("unexpected run dir %q", runDir)
	}
}

func TestResolveRunDir(t *testing.T) {
	t.Parallel()

	runner := NewPythonRunner(config.AIConfig{
		ProjectDir: "../ai",
		Timeout:    time.Minute,
	}, nil)

	got := runner.resolveRunDir("runs/test")
	want := filepath.Clean("../ai/runs/test")
	if got != want {
		t.Fatalf("expected %q, got %q", want, got)
	}
}
