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


FROM nginx:stable-alpine-slim AS production-stage

# The value changes on each commit, so the upgrade never comes from the cache
ARG GIT_SHA=local
RUN echo "$GIT_SHA" > /dev/null && apk upgrade --no-cache

COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build-stage /app/vueSrc/dist /app
EXPOSE 80 8080

CMD ["nginx", "-g", "daemon off;"]
