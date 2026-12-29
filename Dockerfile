# syntax=docker/dockerfile:1.7
# Targets from one build: `app` (portals, workers, monitor, eval), `oracle` (adds the golden catalogue) and `hosted`
# (opt-in Foundry hosted agent for A1/A2/A5, ADR-I08: same code as `app`, no golden catalogue, contract on port 8088).
# The golden expectations never enter the app image, so generating agents cannot read them (US-06, PRD 14.4).
# azd remote builds (ACR) do not pass azure.yaml `docker.target` and build the last stage, so that stage selects the
# requested target from this build argument (azure.yaml `buildArgs`). The default is the image without the catalogue.
ARG FACTORY_TARGET=app
FROM python:3.13-slim-bookworm AS base
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gnupg ca-certificates \
 && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
 && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" > /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 unixodbc \
 && apt-get purge -y gnupg && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
# The domain-neutral oracle toolkit is a workspace member the app depends on (ADR-I11); its packs are data only.
COPY accelerator/pyproject.toml accelerator/README.md ./accelerator/
COPY accelerator/src ./accelerator/src
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY .github/agents ./.github/agents
COPY .github/skills ./.github/skills
COPY .github/harness ./.github/harness
COPY .github/mcp.json ./.github/mcp.json
# Opt-in extras from the lockfile, e.g. FACTORY_EXTRAS="sandbox" for DRILL_HOST=aca-sandbox (ADR-I09). Default: none.
ARG FACTORY_EXTRAS=""
# Word splitting of the generated `--extra` flags is intended.
# hadolint ignore=SC2046
RUN uv sync --frozen --no-dev $(for e in $FACTORY_EXTRAS; do printf -- '--extra %s ' "$e"; done)
RUN /app/.venv/bin/factory harness prepare-runtime
COPY kit ./kit
# Official ISO 20022 XSDs are downloaded at build time and verified against the pinned SHA-256 (not redistributed in git).
RUN /app/.venv/bin/factory kit fetch-schemas
COPY banks ./banks
COPY synthetic ./synthetic
RUN useradd --uid 10001 --create-home app && chown -R app /app
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
ENTRYPOINT ["factory"]
CMD ["serve"]

FROM base AS app
USER 10001

FROM base AS oracle
COPY --chown=10001 golden ./golden
USER 10001

FROM base AS hosted
# Session uploads land in $HOME; never load user site-packages from there (Foundry hosted-agent guidance).
ENV PYTHONNOUSERSITE=1 PORT=8088
EXPOSE 8088
USER 10001
CMD ["hosted", "serve"]

# hadolint ignore=DL3006
FROM ${FACTORY_TARGET}
