# =============================================================================
# Custom Airflow image with Java 17
# Extends the official Airflow image so Talend jobs can run inside the worker.
#
# Build:   docker compose build
# =============================================================================

FROM apache/airflow:3.0.1

# Install Java 17 as root, then switch back to the airflow user
USER root

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jdk \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Set JAVA_HOME so Talend run scripts can find the JVM
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
ENV PATH="${JAVA_HOME}/bin:${PATH}"

# Switch back to the default airflow user — never run Airflow as root
USER airflow
