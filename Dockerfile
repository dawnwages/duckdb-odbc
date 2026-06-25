# Use an official Python runtime as a parent image
FROM python:3.12-slim

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIPX_HOME=/opt/pipx \
    PIPX_BIN_DIR=/usr/local/bin \
    PATH="/usr/local/bin:$PATH"

# Install system dependencies, pipx, and poetry
# ODBC dependencies
# PostgreSQL and MySQL (MariaDB needed for Debian) ODBC drivers
# Create a symlink for libodbc.so.2 to ensure it's found by ODBC drivers
RUN apt-get update && apt-get install -y --no-install-recommends \
    unixodbc \
    unixodbc-dev \
    odbc-postgresql \
    odbc-mariadb \
    curl \
    gcc \
    python3-dev \
    libpq-dev \
    default-libmysqlclient-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/* \
    && ODBC_LIB_PATH=$(find /lib /usr/lib -name "libodbc.so.2" | head -n 1) \
    && ln -s "$ODBC_LIB_PATH" /usr/lib/libodbc.so.2 \
    && pip install --no-cache-dir pipx \
    && pipx install poetry

# Set the working directory in the container
WORKDIR /app

COPY pyproject.toml poetry.lock* ./

# Configure Poetry to install system-wide (no separate virtualenv needed in a single-stage container)
# and install only production dependencies
RUN poetry config virtualenvs.create false \
    && poetry install --no-root --only main -vvv

# Keep the container running or insert your app startup script here
CMD ["python", "-c", "import time; print('API Running...'); time.sleep(999999)"]