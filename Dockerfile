FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/tsconfig.json ./
COPY web/public ./public
COPY web/src ./src
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv
COPY requirements-index.lock .
RUN pip install --no-cache-dir -r requirements-index.lock
COPY app ./app
COPY reports/catalogue.json ./reports/catalogue.json
COPY sources.json .
COPY data/disclosure-rules.json data/disclosure-observations.json ./data/
COPY reports/disclosures.json ./reports/disclosures.json
COPY --from=frontend /build/dist ./web/dist
RUN chmod 0755 reports && chmod 0444 reports/*.json app/answers/calibration.json \
    && useradd --system --create-home facts && mkdir /state && chown facts /state
USER facts
ENV SQLITE_PATH=/state/catalogue.db PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
CMD ["python","-m","app.serve"]
