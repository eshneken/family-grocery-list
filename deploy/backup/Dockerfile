FROM golang:1.27.5-alpine AS age
RUN CGO_ENABLED=0 go install filippo.io/age/cmd/age@v1.4.0

FROM python:3.14-alpine3.25@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193 AS sdk
COPY check-trust.py /opt/check-trust.py
RUN python -m venv /opt/backup \
    && /opt/backup/bin/python -m pip install --no-cache-dir --upgrade pip==26.3.1 \
    && /opt/backup/bin/python -m pip install --no-cache-dir oci==2.195.0 'certifi>=2026.10.19' 'cryptography>=50' 'urllib3>=2.8' 'msgpack>=1.2.3' \
    && /opt/backup/bin/python -m pip check \
    && /opt/backup/bin/python /opt/check-trust.py \
    && /opt/backup/bin/python -m pip uninstall -y pip \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.14/ensurepip /usr/local/lib/python3.14/sqlite3 \
    && rm /usr/local/lib/python3.14/lib-dynload/_sqlite3*.so

# Keep the matching PostgreSQL 16 client tools and no package installer.
FROM docker.io/library/postgres@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93
RUN apk upgrade --no-cache && rm /usr/local/bin/gosu \
    && apk add --no-cache ca-certificates libffi libbz2 xz-libs expat gdbm readline ncurses-libs
COPY --from=age /go/bin/age /usr/local/bin/age
COPY --from=sdk /usr/local/ /usr/local/
COPY --from=sdk /opt/backup /opt/backup
COPY check-trust.py backup.py /opt/backup/
# Replace BusyBox and its wget client with standalone runtime tools.
RUN apk add --no-cache oils-for-unix-binsh coreutils grep sed \
 && apk del busybox busybox-binsh ssl_client \
 && ! apk info -e busybox
USER 999:999
RUN /opt/backup/bin/python /opt/backup/check-trust.py --runtime \
    && /opt/backup/bin/python -c 'import oci, ssl, subprocess; print(oci.__version__)' \
    && pg_dump --version && pg_restore --version && age --version
ENTRYPOINT ["/opt/backup/bin/python", "/opt/backup/backup.py"]
