# syntax=docker/dockerfile:1
#
# Two stages. The first builds the Angular SPA; the second is the image that
# actually ships, and has no Node in it at all -- the browser bundle is the
# only thing that crosses between them.
#
# ---------------------------------------------------------------------------
# Stage 1: the SPA
# ---------------------------------------------------------------------------
# Same layering trick as requirements.txt below, for the same reason: the
# manifests are copied and installed BEFORE the source tree, so editing a
# component reuses the whole npm install layer. Without the split, one
# changed .ts file re-installs ~1,100 packages.
FROM node:22-alpine AS frontend

WORKDIR /build

# package-lock.json, not just package.json: `npm ci` requires it and installs
# exactly what it pins. `npm install` would be free to resolve something
# newer at build time, which is how a container ends up running a dependency
# tree nobody has tested.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2: the runtime image
# ---------------------------------------------------------------------------
#
# Single image, shared by both the bot and admin-ui services in
# docker-compose.yml (they just run different commands against it).
#
# Build-speed notes:
#   - requirements.txt now pins every package to an exact version instead
#     of a ">=" floor, so pip/uv's resolver has exactly one candidate per
#     package and never needs to backtrack across releases to find a
#     compatible set -- that backtracking (plus a metadata round-trip per
#     candidate it considers) was the single biggest cost on a cold build.
#   - Installs run through `uv` (astral's pip-compatible installer)
#     instead of plain pip: it resolves and downloads packages in
#     parallel rather than pip's one-at-a-time fetch, so even a fully
#     cold build (no cache at all) finishes faster. It's a drop-in CLI
#     (`uv pip install`), so nothing else about this Dockerfile changes.
#   - `--mount=type=cache,target=/root/.cache/uv` persists uv's package
#     cache in a BuildKit cache volume that lives OUTSIDE the image layer
#     (so it doesn't bloat the final image size) but survives between
#     builds -- a rebuild after only touching source files, or after
#     bumping one package's pin, reuses every already-downloaded wheel
#     instead of re-fetching from PyPI. Requires BuildKit, which is the
#     default for `docker build`/`docker compose build` on any reasonably
#     current Docker install; nothing extra needs enabling.
#   - No system-level build tools needed: every package in requirements.txt
#     ships pre-built binary wheels for Python 3.11 on linux/amd64 and
#     linux/arm64. --prefer-binary tells the installer to ALWAYS take the
#     wheel over a source distribution, so nothing ever compiles from
#     C/Fortran.
#   - requirements.txt is copied and installed BEFORE the source tree so
#     Docker's layer cache reuses this whole layer on every
#     `docker compose up --build` where only source files changed (the
#     common case) -- on top of uv's own cache mount above.
#   - The image is built ONCE and tagged; docker-compose.yml references it
#     by tag for the admin service instead of triggering a second build.
FROM python:3.11-slim

WORKDIR /app

# Cap glibc malloc at two arenas. Its default is 8 per vCPU (16 on the VM),
# and the admin's 16 gunicorn threads each got one: on 2026-12-15 the worker
# held ~1 GB RSS against its 1100m limit while its live Python heap was
# ~230 MB, the rest freed memory stranded in 13 arena heaps (v264's resource
# watch fired "Resource WARNING" daily). Set in the image so the bot, the
# refresher and one-off `docker compose run`s get it too.
ENV MALLOC_ARENA_MAX=2

# curl: used by the HEALTHCHECK in docker-compose.yml (admin service) and
# handy for ad-hoc debugging inside a running container. Installed before
# the Python deps so it's in its own cached layer -- a requirements.txt
# bump doesn't re-run apt.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# uv itself is tiny and rarely changes -- installing it in its own layer
# (before requirements.txt is even copied in) means it's cached
# independently of every dependency-pin bump below.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --prefer-binary uv

COPY requirements.txt .
# uv has no --prefer-binary flag (unlike pip) -- it already prefers
# prebuilt wheels over source distributions by default, so there's
# nothing to opt into here.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system -r requirements.txt

COPY . .

# The built SPA, from stage 1. Copied AFTER the source tree, so `COPY . .`
# above cannot land on top of it.
#
# An earlier version of this comment claimed static/app/ was "gitignored and
# absent from the context". Only the first half was true: .gitignore has no
# say in what the build context contains -- .dockerignore does, and it did not
# mention the directory. So a developer's locally-built bundle was being
# copied in by `COPY . .`, and this line overwrote only the files whose names
# collided, leaving stale hashed chunks behind. Now excluded there, which is
# what makes this stage the only source of the bundle.
#
# Nothing from stage 1 but this directory crosses the boundary: no Node, no
# npm, no package cache. `docker compose exec admin-ui which node` finding
# nothing is the test.
COPY --from=frontend /build/dist/frontend/browser /app/swingbot/admin/static/app

# Default command runs the bot; docker-compose.yml overrides this to
# `python admin_ui.py` for the admin service, from the same image.
CMD ["python", "bot.py"]
