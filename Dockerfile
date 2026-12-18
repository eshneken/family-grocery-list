# syntax=docker/dockerfile:1.7

FROM node:22.24.0-alpine AS base
RUN apk upgrade --no-cache && apk add --no-cache ca-certificates openssl
# Node uses its own CA bundle by default; verify it as well as Debian's store.
RUN node -e 'const {X509Certificate}=require("node:crypto"), fs=require("node:fs"); const bundles=[require("node:tls").rootCertificates,fs.readFileSync("/etc/ssl/certs/ca-certificates.crt","utf8").match(/-----BEGIN CERTIFICATE-----[\s\S]*?-----END CERTIFICATE-----/g)]; for(const certs of bundles) { if(!certs?.length) throw Error("Empty CA bundle"); for(const cert of certs) if(new X509Certificate(cert).fingerprint256.replaceAll(":","").toLowerCase()==="86a1ecba089c4a8d3bbe2734c612ba341d813e043cf9e8a862cd5c57a36bbe6b") throw Error("Compromised emSign G3 root is still trusted"); }'

FROM base AS dependencies
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci
COPY prisma ./prisma
RUN npm run db:generate

FROM dependencies AS builder
ENV NEXT_OUTPUT_STANDALONE=true
COPY . .
RUN npm run build

# Next.js minifies JavaScript and CSS during `next build`. Verify those compact assets and
# boot the standalone output before allowing the final production image to consume it.
FROM builder AS production-verifier
ENV HOSTNAME=127.0.0.1 \
  NODE_ENV=production \
  PORT=3100
RUN npm run verify:production-build

FROM base AS production-dependencies
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
COPY prisma ./prisma
RUN npm ci --omit=dev \
  && npm run db:generate \
  && npm cache clean --force

FROM base AS runner
WORKDIR /app
ENV NODE_ENV=production \
  NEXT_TELEMETRY_DISABLED=1 \
  HOSTNAME=0.0.0.0 \
  PORT=3000

# Production jobs invoke the installed tools directly. Exclude npm and Yarn.
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx /opt/yarn-* /usr/local/bin/yarn* \
  && addgroup -S -g 1001 nodejs \
  && adduser -S -D -u 1001 -G nodejs nextjs

COPY --from=production-verifier --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=production-verifier --chown=nextjs:nodejs /app/.next/static ./.next/static
COPY --from=production-dependencies --chown=nextjs:nodejs /app/node_modules ./node_modules
COPY --from=production-dependencies --chown=nextjs:nodejs /app/package.json /app/package-lock.json ./
COPY --from=builder --chown=nextjs:nodejs /app/prisma ./prisma
COPY --from=builder --chown=nextjs:nodejs /app/src ./src
COPY --from=builder --chown=nextjs:nodejs /app/scripts/check-deployment-database.mjs ./scripts/check-deployment-database.mjs
COPY --from=builder --chown=nextjs:nodejs /app/tsconfig.json ./tsconfig.json

# Replace BusyBox and its wget client with standalone runtime tools.
RUN apk add --no-cache oils-for-unix-binsh coreutils grep sed \
 && apk del busybox busybox-binsh ssl_client \
 && ! apk info -e busybox
USER 1001:1001
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/api/health/live').then((response) => { if (!response.ok) process.exit(1) }).catch(() => process.exit(1))"

CMD ["node", "server.js"]
