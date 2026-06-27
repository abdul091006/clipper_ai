package artifact

import "testing"

func TestNormalizeEndpointAcceptsDockerHostPort(t *testing.T) {
	t.Parallel()

	endpoint, useSSL, err := normalizeEndpoint("minio:9000", false)
	if err != nil {
		t.Fatalf("normalize endpoint: %v", err)
	}
	if endpoint != "minio:9000" {
		t.Fatalf("expected minio:9000, got %q", endpoint)
	}
	if useSSL {
		t.Fatal("expected ssl disabled")
	}
}

func TestNormalizeEndpointAcceptsHTTPURL(t *testing.T) {
	t.Parallel()

	endpoint, useSSL, err := normalizeEndpoint("http://localhost:9000", true)
	if err != nil {
		t.Fatalf("normalize endpoint: %v", err)
	}
	if endpoint != "localhost:9000" {
		t.Fatalf("expected localhost:9000, got %q", endpoint)
	}
	if useSSL {
		t.Fatal("expected ssl disabled for http url")
	}
}
