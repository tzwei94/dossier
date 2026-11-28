# syntax=docker/dockerfile:1
ARG DOSSIER_IMAGE=ghcr.io/aientech/dossier:v1.12.0@sha256:6aba5e09eaad059f4f11a0b62a6b06deb97c743a62df94a9c89c7d07cf267bfb
FROM ${DOSSIER_IMAGE} AS deps
USER root
WORKDIR /build
COPY --from=upstream package.json yarn.lock .yarnrc.yml ./
RUN yarn install --immutable

FROM deps AS source
COPY --from=upstream . .

# Keep the patched fetcher private to the New Application action. BusyBox
# supplies patch, and the pinned-source hunks fail if upstream changes.
FROM busybox:1.37.0@sha256:a7dbc319b1438115a207e11930dc4bb3e643dcb3ec0bdd694bb36cd8fad289ec AS posting-source
WORKDIR /src
COPY --from=upstream /src/lib/posting-fetch.ts ./src/lib/posting-fetch.ts
COPY --from=upstream ["/src/app/(app)/new/actions.ts", "./src/app/(app)/new/actions.ts"]
COPY posting/*.patch /patches/
RUN patch -p1 < /patches/guards.patch \
    && patch -p1 < /patches/linkedin-posting.patch \
    && patch -p1 < /patches/json.patch \
    && patch -p1 < /patches/action.patch

FROM source AS web-build
COPY --from=posting-source /src/src/lib/posting-fetch.ts ./src/lib/local-posting/posting-fetch.ts
COPY --from=posting-source ["/src/src/app/(app)/new/actions.ts", "./src/app/(app)/new/actions.ts"]
COPY posting/index.ts ./src/lib/local-posting/index.ts
COPY posting/*-check.cjs ./local-checks/
RUN touch empty.cjs \
    && node_modules/.bin/esbuild src/lib/local-posting/index.ts src/lib/local-posting/posting-fetch.ts --bundle --platform=node \
       --format=cjs --target=node24 --alias:server-only=./empty.cjs --out-extension:.js=.cjs --outdir=/checks \
    && node local-checks/guards-check.cjs /checks/posting-fetch.cjs \
    && node local-checks/linkedin-check.cjs /checks/posting-fetch.cjs \
    && node local-checks/mcf-check.cjs /checks/index.cjs \
    && yarn generate && NEXT_TELEMETRY_DISABLED=1 yarn build

FROM ${DOSSIER_IMAGE} AS web
USER root
RUN rm -rf /app/.next
COPY --from=web-build /build/.next/standalone/ /app/
COPY --from=web-build /build/.next/static/ /app/.next/static/
RUN mkdir -p /app/.next/cache && chown node:node /app/.next/cache
USER node
