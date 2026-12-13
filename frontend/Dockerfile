
FROM node:22-alpine AS build

WORKDIR /app

# Installa le dipendenze
COPY package*.json ./
RUN npm ci

# Copia il progetto
COPY . .

# Compila il frontend (VITE_API_URL viene inserito nel codice qui)
ARG VITE_API_URL=
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build


# Immagine finale
FROM node:22-alpine

WORKDIR /app

# Gira come utente non privilegiato (già presente nell'immagine). /app deve essere
# suo: Vite scrive la configurazione compilata in node_modules/.vite-temp
RUN chown node:node /app
USER node

# Installa Vite per servire il build
COPY --chown=node:node package*.json ./
RUN npm ci --include=dev

COPY --chown=node:node --from=build /app/dist ./dist
COPY --chown=node:node --from=build /app/vite.config.js ./vite.config.js

EXPOSE 4173

CMD ["npx", "vite", "preview", \
     "--host", "0.0.0.0", \
     "--port", "4173", \
     "--strictPort"]
