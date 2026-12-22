#!/usr/bin/env bash
# v276: run Maven for the alert dispatcher in a Temurin 25 container.
# This Windows host's JDK is 8, so every local Java build goes through here; CI uses
# actions/setup-java instead. Usage: bash services/alert-dispatcher/mvn-docker.sh <mvn args>
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) repo="$(cd "$repo" && pwd -W)"; export MSYS_NO_PATHCONV=1 ;;
esac

exec docker run --rm \
  -v "$repo:/w" -w /w/services/alert-dispatcher \
  -v swing-alert-dispatcher-m2:/root/.m2 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -e TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal \
  --add-host=host.docker.internal:host-gateway \
  "${MVN_IMAGE:-maven:3.9.16-eclipse-temurin-25}" mvn -B "$@"
