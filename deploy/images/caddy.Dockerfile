# reader-caddy:local — the edge with the built SPA and Storybook (OPS-DEPLOY FR-DEPLOY-2, FR-DEPLOY-5;
# V.OPS-DEPLOY-web; WEB-UI FR-UI-36). Build context: the repository root. Stage `web` builds web/dist and
# web/storybook-static from the committed sources and the vendored library tarball (WEB-UI FR-UI-1); the runtime stage
# is the pinned caddy image with the SPA at /srv/spa and Storybook at /srv/storybook.
FROM node:26-trixie-slim@sha256:e6bedef217677b276c591795e169840edd9096dbf13f29df8ef8d1856b8820bc AS web
WORKDIR /web
# Only what the build needs (FR-DEPLOY-2 allow-list); caddy.Dockerfile.dockerignore keeps node_modules, dist,
# storybook-static and any .env out of the context.
COPY web/package.json web/package-lock.json /web/
COPY web/vendor /web/vendor
# No package install scripts run in the build (supply-chain guard); the build needs none.
RUN npm ci --no-audit --no-fund --ignore-scripts
COPY web/index.html web/vite.config.ts web/tsconfig.json /web/
# The build plugin vite.config.ts imports (WEB-DIAGRAM's Excalidraw patch); the directory's tests and harness stay out.
COPY web/patch/excalidraw-patch.ts /web/patch/excalidraw-patch.ts
COPY web/src /web/src
RUN npx vite build
# Storybook (WEB-UI FR-UI-36): its configuration and the spec fixtures stories import from outside web/.
COPY web/.storybook /web/.storybook
COPY spec/fixtures/SRV-GOAL/web-bodies.json /spec/fixtures/SRV-GOAL/web-bodies.json
COPY spec/fixtures/WEB-DIAGRAM/lesson.json /spec/fixtures/WEB-DIAGRAM/lesson.json
COPY spec/fixtures/WEB-FRESH/bodies.json /spec/fixtures/WEB-FRESH/bodies.json
RUN STORYBOOK_DISABLE_TELEMETRY=1 npx storybook build --quiet -o /web/storybook-static

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY --from=web /web/dist /srv/spa
COPY --from=web /web/storybook-static /srv/storybook
