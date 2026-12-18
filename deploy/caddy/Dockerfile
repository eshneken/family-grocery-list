FROM golang:1.27.5-alpine AS builder
WORKDIR /src
RUN go mod init grocery && go get github.com/caddyserver/caddy/v2/cmd/caddy@v2.11.9 golang.org/x/net@v0.64.0 github.com/klauspost/compress@v1.20.2
RUN go get github.com/smallstep/certificates/acme@v0.31.0 go.step.sm/crypto@v0.96.1 && CGO_ENABLED=0 go build -mod=mod -o /caddy github.com/caddyserver/caddy/v2/cmd/caddy
FROM alpine:3.25
RUN apk upgrade --no-cache && apk add --no-cache ca-certificates
COPY --from=builder /caddy /usr/bin/caddy
ENV XDG_CONFIG_HOME=/config XDG_DATA_HOME=/data
