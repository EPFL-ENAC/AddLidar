FROM node:26-alpine AS build-stage
WORKDIR /app
COPY package.json npm-shrinkwrap.json ./
# No package of this project needs its install script
RUN npm ci --ignore-scripts
COPY . .
# Potree first: the Vue app serves its output as public files
RUN npm run build-potree \
    && mkdir -p vueSrc/public \
    && cp -r libs vueSrc/public/libs \
    && cp -r build vueSrc/public/build
RUN npm run build


# Runs as user 101 and listens on 8080. The digest pins the content of the tag.
FROM nginx/nginx-unprivileged:stable-alpine-slim@sha256:68069c02fe0c6c463c156022a2f082488504adef547c2423e94e01e1d92646fd AS production-stage

# The value changes on each commit, so the upgrade never comes from the cache
ARG GIT_SHA=local
USER root
RUN echo "$GIT_SHA" > /dev/null && apk upgrade --no-cache
USER 101

COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build-stage /app/vueSrc/dist /app
EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]
