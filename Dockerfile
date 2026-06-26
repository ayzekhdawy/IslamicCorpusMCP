# Dockerfile — Islamic Corpus MCP (streamable-http, Railway-uyumlu)
# Güvenli uzak dağıtım. MCP_PUBLIC_URL runtime'da ZORUNLU (ChatGPT OAuth).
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

# streamable-http transport (ChatGPT bunu gerektirir; --sse eski istemciler içindir).
# Railway `PORT` env'ini kullanır (yoksa 8080).
# MCP_PUBLIC_URL = public Railway domaini (ZORUNLU, OAuth issuer/resource için).
# MCP_AUTH_TOKEN = opsiyonel (Claude Desktop/Cline gibi statik-bearer istemciler için).
CMD ["sh", "-c", "islamic-corpus-mcp --http --host 0.0.0.0 --port ${PORT:-8080}"]