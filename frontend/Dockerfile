FROM nginx:1.28-alpine
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} PORT=80 INTERNAL_KEY="" NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
ENV PRODUCT_URL=http://product:8000
ENV PRODUCTION_URL=http://production:8000
ENV MACHINE_URL=http://machine:8000
ENV QUALITY_URL=http://quality:8000
ENV INVENTORY_URL=http://inventory:8000
ENV SCHEDULING_URL=http://scheduling:8000
COPY default.conf.template /etc/nginx/templates/
COPY index.html app.js styles.css /usr/share/nginx/html/
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD wget -qO /dev/null http://127.0.0.1:${PORT}/version
