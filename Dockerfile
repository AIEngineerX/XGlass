# XGlass runs fine from pip. This image exists for two cases: you would rather
# not install Python, or you want the web interface running continuously.
#
#   docker build -t xglass .
#   docker run --rm -p 127.0.0.1:8000:8000 xglass          # web interface
#   docker run --rm xglass python -m xglass yourhandle      # one-off scan
#
# Note the 127.0.0.1: prefix on the port mapping. Without it Docker publishes to
# every interface, and XGlass has no authentication. See SECURITY.md.
FROM python:3.12-slim AS base

# Pillow ships manylinux wheels, so no build toolchain is needed. Keeping the
# image free of compilers is worth more than the few seconds it would save.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml README.md LICENSE ./
COPY xglass ./xglass
RUN pip install --no-cache-dir --no-deps .

# The tool handles untrusted images from the internet. It has no reason to be
# root and no reason to write anywhere.
RUN useradd --create-home --uid 10001 xglass
USER xglass

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status==200 else 1)"

# Binds 0.0.0.0 because a container's loopback is not reachable from the host.
# Publish it to 127.0.0.1 on the host side, not to 0.0.0.0.
CMD ["python", "-m", "xglass", "serve", "--host", "0.0.0.0", "--port", "8000"]
