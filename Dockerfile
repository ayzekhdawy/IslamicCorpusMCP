# Dockerfile — Islamic Corpus MCP (SSE, Railway-uyumlu)
# Güvenli uzak dağıtım. MCP_AUTH_TOKEN runtime'da ZORUNLU.
FROM python:3.12-slim

WORKDIR /app

# Bağımlılıkları önce kur (katman önbelleği).
COPY pyproject.toml README.md ./
COPY islamic_corpus_mcp ./islamic_corpus_mcp
RUN pip install --no-cache-dir .

# Non-root kullanıcı.
RUN useradd -m -u 1001 mcp && chown -R mcp:mcp /app
USER mcp

EXPOSE 8080

# SSE transport. Railway `PORT` env'ini kullanır (yoksa 8080).
# MCP_AUTH_TOKEN env zorunlu (auth). CORS varsayılan deny-all.
CMD ["sh", "-c", "islamic-corpus-mcp --sse --host 0.0.0.0 --port ${PORT:-8080}"]