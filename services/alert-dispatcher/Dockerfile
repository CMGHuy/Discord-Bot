# syntax=docker/dockerfile:1
#
# v276: the alert-dispatcher image. Build from the REPO ROOT, so that contracts/ is in the context:
#   docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local .
# BuildKit filters the context with Dockerfile.dockerignore beside this file, in place of the root
# .dockerignore (which excludes services/ from the bot image).
#
# JDK, not JRE: ReplayDlq.java runs through the source launcher (jdk.compiler), and the smoke test
# needs jcmd and jfr. The major version is pinned and the patch comes with the monthly rebuild. The
# AOT cache is trained below, inside this image, so it always matches its JDK.

FROM maven:3.9.16-eclipse-temurin-25 AS build
WORKDIR /w
COPY contracts/ contracts/
COPY services/alert-dispatcher/ services/alert-dispatcher/
WORKDIR /w/services/alert-dispatcher
# Tests and PMD gate the commit in CI's `mvn -B verify`; the image build only packages.
RUN --mount=type=cache,target=/root/.m2 mvn -B -q -pl app -am package -DskipTests -Dpmd.skip=true
# Extracted layered jar: /app/lib is a real directory of jars, the classpath the AOT cache is trained on.
RUN java -Djarmode=tools -jar app/target/alert-dispatcher.jar extract --layers --destination /extracted \
 && mkdir -p /extracted/dependencies /extracted/spring-boot-loader /extracted/snapshot-dependencies /extracted/application

FROM eclipse-temurin:25-jdk-noble AS base
WORKDIR /app
COPY --from=build /extracted/dependencies/ ./
COPY --from=build /extracted/spring-boot-loader/ ./
COPY --from=build /extracted/snapshot-dependencies/ ./
COPY --from=build /extracted/application/ ./
COPY services/alert-dispatcher/tools/ /app/tools/
COPY services/alert-dispatcher/entrypoint.sh /app/entrypoint.sh
# JEP 483/514/515: one training run writes app.aot (classes loaded and linked, method profiles).
RUN chmod 0755 /app/entrypoint.sh \
 && ALERT_SIGNING_SECRET=aot-training DISCORD_TOKEN=aot-training KAFKA_BOOTSTRAP=127.0.0.1:9092 \
    /app/entrypoint.sh train \
 && test -s /app/app.aot
EXPOSE 8080
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["run"]

# JEP 509 (experimental, Linux only): CPU-time sampling, for a dev machine. Build it with
# --target profiling. Never the production image, which is the last stage below.
FROM base AS profiling
ENV DISPATCHER_JFR_EXTRA="jdk.CPUTimeSample#enabled=true,jdk.CPUTimeSample#throttle=10ms"

FROM base AS runtime
