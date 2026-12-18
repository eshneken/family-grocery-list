FROM docker.io/library/postgres@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93
# Keep the existing volume and TLS key ownership. The pod starts as UID 999.
RUN apk upgrade --no-cache \
 && apk add --no-cache su-exec \
 && sed -i 's/^postgres:x:70:70:/postgres:x:999:999:/' /etc/passwd \
 && sed -i 's/^ping:x:999:/ping:x:998:/;s/^postgres:x:70:/postgres:x:999:/' /etc/group \
 && test "$(id -u postgres):$(id -g postgres)" = 999:999 \
 && chown postgres:postgres /var/lib/postgresql /var/run/postgresql \
 && sed -i 's/exec gosu postgres/exec su-exec postgres/' /usr/local/bin/docker-entrypoint.sh \
 && rm /usr/local/bin/gosu
ENV LANG=C.UTF-8
# Replace BusyBox and its wget client with standalone runtime tools.
RUN apk add --no-cache oils-for-unix-binsh coreutils grep sed findutils gzip \
 && apk del busybox busybox-binsh ssl_client \
 && ! apk info -e busybox
USER 999:999
