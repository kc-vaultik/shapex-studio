FROM node:22-slim

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ENV AIPOS_API_URL=http://api:8000
RUN npm run build
EXPOSE 3000
CMD ["npm", "start"]
