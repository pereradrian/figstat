FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY figstat ./figstat
RUN pip install --no-cache-dir .
ENV FIGSTAT_DATA=/data FIGSTAT_HOST=0.0.0.0 FIGSTAT_PORT=8780 MPLBACKEND=Agg
RUN mkdir -p /data && chown 10001:10001 /data
VOLUME /data
USER 10001
EXPOSE 8780
# Put a TLS-terminating reverse proxy in front (see docs/server.md) and set FIGSTAT_SECURE=1.
HEALTHCHECK --interval=30s --timeout=6s --start-period=20s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8780/',timeout=4)"
CMD ["python", "-m", "figstat", "serve"]
