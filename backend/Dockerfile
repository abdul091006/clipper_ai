FROM golang:1.21-bookworm AS builder

WORKDIR /src

COPY go.mod go.sum ./
RUN go mod download

COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -o /out/clipper-api ./cmd/api

FROM debian:bookworm-slim

WORKDIR /app

RUN useradd -r -u 10001 appuser

COPY --from=builder /out/clipper-api /app/clipper-api

USER appuser
EXPOSE 8080

CMD ["/app/clipper-api"]
