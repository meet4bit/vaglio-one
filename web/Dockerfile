FROM node:22-alpine
WORKDIR /srv/web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund && chown -R node:node /srv/web
COPY --chown=node:node . .
USER node
EXPOSE 5173
CMD ["npm", "run", "dev"]
