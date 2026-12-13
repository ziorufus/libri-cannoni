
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

# Installa Vite per servire il build
COPY package*.json ./
RUN npm ci --include=dev

COPY --from=build /app/dist ./dist
COPY --from=build /app/vite.config.js ./vite.config.js

EXPOSE 4173

CMD ["npx", "vite", "preview", \
     "--host", "0.0.0.0", \
     "--port", "4173", \
     "--strictPort"]
