FROM node:24-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

ARG VITE_API_BASE_URL=http://127.0.0.1:8000
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN npm run test \
    && npm run typecheck \
    && npm run build \
    && CSP="$(sed -n 's/^ *Content-Security-Policy: //p' dist/_headers)" \
    && test -n "$CSP" \
    && sed "s|__CSP__|$CSP|" nginx-security.conf > /tmp/nexus-security.conf

FROM nginx:1.28-alpine AS runtime

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /tmp/nexus-security.conf /etc/nginx/snippets/nexus-security.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -q -O - http://127.0.0.1/health || exit 1
