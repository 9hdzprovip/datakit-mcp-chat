# MCP server of one datakit dataset over Streamable HTTP for LibreChat. Build from the repo root (see compose.yaml);
# the DATASET variable selects the dataset.
FROM python:3.13-slim

WORKDIR /app
COPY datakit/requirements-serve.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY common/ common/
COPY datakit/ datakit/
COPY datasets/ datasets/

ENV MCP_HOST=0.0.0.0 MCP_PORT=8000 PYTHONUNBUFFERED=1 DATASET=thelook
EXPOSE 8000
USER nobody
CMD ["sh", "-c", "python -m datakit serve \"$DATASET\" --http"]
