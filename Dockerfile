FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy project files
COPY pyproject.toml .
COPY src/ src/
COPY skills/ skills/
COPY config/ config/

# Install Atlas OS (note: skillengine must be available as a package for Docker builds)
# For production, publish skillengine to PyPI or use a git reference
RUN pip install --no-cache-dir -e ".[web]"

# Data directory
RUN mkdir -p /data
VOLUME /data

# Environment
ENV ATLAS_DATA_DIR=/data
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["atlas", "run", "--config", "config/atlas.yaml"]
