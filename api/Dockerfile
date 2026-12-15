FROM python:3.11-slim

# WeasyPrint needs Pango to write the freeze-list PDF.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
ENV PYTHONUNBUFFERED=1 ALEMBIC_CONFIG=api/alembic.ini

COPY pyproject.toml README.md ./
COPY mulegraph ./mulegraph
COPY api ./api
RUN pip install --no-cache-dir -e ".[api]"

EXPOSE 8000
CMD ["uvicorn", "api.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
