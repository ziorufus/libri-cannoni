
FROM node:22-bookworm-slim AS node


FROM python:3.12-slim

WORKDIR /app

# Node.js (serve alla CLI di Claude Code) e git (per clonare vinted-lister)
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Installa Claude Code (comando `claude`)
RUN npm install -g @anthropic-ai/claude-code && npm cache clean --force

# Crea un virtual environment Python
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Installa le dipendenze
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Installa vinted-lister: il clone deve restare al suo posto
# (config/ e data/ vengono letti da lì)
ARG VINTED_LISTER_REF=main
RUN git clone https://github.com/ziorufus/vinted-lister /opt/vinted-lister \
    && git -C /opt/vinted-lister checkout "$VINTED_LISTER_REF" \
    && pip install --no-cache-dir -e /opt/vinted-lister

# Copia il codice
COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY app/ ./app/

EXPOSE 8000

CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000"]
