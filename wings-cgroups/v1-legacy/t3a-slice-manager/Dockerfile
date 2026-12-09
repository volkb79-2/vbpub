FROM golang:1.25 AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -trimpath -ldflags '-s -w' -o /wings-slice-manager ./cmd/wings-slice-manager

# Resolved with `crane digest gcr.io/distroless/static:latest` on 2026-12-05.
# This tree has no CMRU or Run-Gate project, so the digest is unenforced.
FROM gcr.io/distroless/static:latest@sha256:4c2cd1dee442c9a99924a378c7c126fac8fef14771579ef567c3f2bdd7a5122a
COPY --from=build /wings-slice-manager /wings-slice-manager
# Containerized runs need the host control sockets:
#   -v /var/run/docker.sock:/var/run/docker.sock
#   -v /run/dbus/system_bus_socket:/run/dbus/system_bus_socket
# (or /run/systemd/private for the direct-systemd fallback)
ENTRYPOINT ["/wings-slice-manager"]
