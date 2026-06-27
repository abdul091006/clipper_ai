package artifact

import (
	"context"
	"errors"
	"net/url"
	"path"
	"strings"

	"github.com/minio/minio-go/v7"
	"github.com/minio/minio-go/v7/pkg/credentials"

	"clipper_ai/backend/internal/port"
)

type MinIOConfig struct {
	Endpoint  string
	AccessKey string
	SecretKey string
	Bucket    string
	Region    string
	UseSSL    bool
}

type MinIOStorage struct {
	client *minio.Client
	bucket string
	region string
}

func NewMinIOStorage(config MinIOConfig) (*MinIOStorage, error) {
	endpoint, useSSL, err := normalizeEndpoint(config.Endpoint, config.UseSSL)
	if err != nil {
		return nil, err
	}
	if endpoint == "" || config.AccessKey == "" || config.SecretKey == "" || config.Bucket == "" {
		return nil, errors.New("minio endpoint, access key, secret key, and bucket are required")
	}

	client, err := minio.New(endpoint, &minio.Options{
		Creds:  credentials.NewStaticV4(config.AccessKey, config.SecretKey, ""),
		Secure: useSSL,
		Region: config.Region,
	})
	if err != nil {
		return nil, err
	}

	return &MinIOStorage{
		client: client,
		bucket: config.Bucket,
		region: config.Region,
	}, nil
}

func (storage *MinIOStorage) EnsureBucket(ctx context.Context) error {
	exists, err := storage.client.BucketExists(ctx, storage.bucket)
	if err != nil {
		return err
	}
	if exists {
		return nil
	}
	return storage.client.MakeBucket(ctx, storage.bucket, minio.MakeBucketOptions{
		Region: storage.region,
	})
}

func (storage *MinIOStorage) SaveFile(
	ctx context.Context,
	key string,
	localPath string,
	contentType string,
) (*port.StoredArtifact, error) {
	info, err := storage.client.FPutObject(
		ctx,
		storage.bucket,
		normalizeObjectKey(key),
		localPath,
		minio.PutObjectOptions{ContentType: contentType},
	)
	if err != nil {
		return nil, err
	}

	return &port.StoredArtifact{
		Key:         info.Key,
		Filename:    path.Base(info.Key),
		ContentType: contentType,
		Size:        info.Size,
	}, nil
}

func (storage *MinIOStorage) Open(ctx context.Context, key string) (*port.ArtifactObject, error) {
	normalizedKey := normalizeObjectKey(key)
	object, err := storage.client.GetObject(ctx, storage.bucket, normalizedKey, minio.GetObjectOptions{})
	if err != nil {
		return nil, err
	}

	stat, err := object.Stat()
	if err != nil {
		_ = object.Close()
		return nil, err
	}

	return &port.ArtifactObject{
		Key:         normalizedKey,
		Filename:    path.Base(normalizedKey),
		ContentType: stat.ContentType,
		Size:        stat.Size,
		Body:        object,
	}, nil
}

func normalizeEndpoint(rawEndpoint string, fallbackUseSSL bool) (string, bool, error) {
	value := strings.TrimSpace(rawEndpoint)
	if value == "" {
		return "", fallbackUseSSL, nil
	}
	if !strings.Contains(value, "://") {
		return value, fallbackUseSSL, nil
	}

	parsed, err := url.Parse(value)
	if err != nil {
		return "", false, err
	}
	if parsed.Scheme == "" {
		return value, fallbackUseSSL, nil
	}
	if parsed.Scheme != "http" && parsed.Scheme != "https" {
		return "", false, errors.New("minio endpoint scheme must be http or https")
	}
	return parsed.Host, parsed.Scheme == "https", nil
}

func normalizeObjectKey(key string) string {
	return strings.TrimLeft(strings.ReplaceAll(key, "\\", "/"), "/")
}
