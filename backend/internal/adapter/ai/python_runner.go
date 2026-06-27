package ai

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"

	"clipper_ai/backend/internal/config"
	"clipper_ai/backend/internal/port"
)

type PythonRunner struct {
	config config.AIConfig
	logger *slog.Logger
}

func NewPythonRunner(config config.AIConfig, logger *slog.Logger) *PythonRunner {
	if logger == nil {
		logger = slog.Default()
	}
	return &PythonRunner{config: config, logger: logger}
}

func (runner *PythonRunner) RunClipper(
	parentCtx context.Context,
	request port.ClipRequest,
) (*port.ClipResult, error) {
	ctx, cancel := context.WithTimeout(parentCtx, runner.config.Timeout)
	defer cancel()

	args := []string{
		"-m", "clipper_ai",
		"run", request.YouTubeURL,
		"--work-dir", runner.config.WorkDir,
		"--scorer", runner.config.Scorer,
		"--gemini-model", runner.config.GeminiModel,
	}
	command := exec.CommandContext(ctx, runner.config.PythonBin, args...)
	command.Dir = runner.config.ProjectDir
	command.Env = append(os.Environ(), "PYTHONPATH=src")

	var stdout bytes.Buffer
	var stderr bytes.Buffer
	command.Stdout = &stdout
	command.Stderr = &stderr

	runner.logger.Info("running ai clipper", "url", request.YouTubeURL)
	if err := command.Run(); err != nil {
		if errors.Is(ctx.Err(), context.DeadlineExceeded) {
			return nil, fmt.Errorf("ai runner timeout after %s", runner.config.Timeout)
		}
		return nil, fmt.Errorf(
			"ai runner failed: %w: %s",
			err,
			strings.TrimSpace(stderr.String()),
		)
	}

	runDir, err := extractRunDir(stdout.String())
	if err != nil {
		return nil, err
	}

	resolvedRunDir := runner.resolveRunDir(runDir)
	manifestPath := filepath.Join(resolvedRunDir, "manifest.json")
	manifest, err := os.ReadFile(manifestPath)
	if err != nil {
		return nil, fmt.Errorf("read ai manifest: %w", err)
	}
	if !json.Valid(manifest) {
		return nil, fmt.Errorf("ai manifest is not valid JSON: %s", manifestPath)
	}

	return &port.ClipResult{
		RunDir:   resolvedRunDir,
		Manifest: json.RawMessage(manifest),
		Stdout:   stdout.String(),
	}, nil
}

func (runner *PythonRunner) resolveRunDir(runDir string) string {
	if filepath.IsAbs(runDir) {
		return filepath.Clean(runDir)
	}
	return filepath.Clean(filepath.Join(runner.config.ProjectDir, runDir))
}

var doneLinePattern = regexp.MustCompile(`(?m)^Done:\s*(.+?)\s*$`)

func extractRunDir(stdout string) (string, error) {
	match := doneLinePattern.FindStringSubmatch(stdout)
	if len(match) != 2 {
		return "", fmt.Errorf("ai runner did not report run directory")
	}
	return strings.TrimSpace(match[1]), nil
}
