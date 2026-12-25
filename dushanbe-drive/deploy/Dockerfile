FROM node:22-alpine
WORKDIR /app/server
COPY server/package.json server/package-lock.json ./
RUN npm ci --omit=dev
COPY server/*.js server/*.sql server/*.html ./
COPY map-preview /app/map-preview
USER node
EXPOSE 8080
CMD ["node", "server.js"]
