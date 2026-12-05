# Firebase Auth emulator (Identity Platform w wersji lokalnej).
# Projekt "demo-vaglio": prefiks demo- oznacza, że emulator nie łączy się z prawdziwym projektem Google.
FROM node:22-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends wget \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g firebase-tools@15.37.0 \
 && npm cache clean --force
WORKDIR /emulator
COPY firebase.json .firebaserc ./
RUN mkdir -p /data && chown -R node:node /data /emulator
USER node
# Interfejs emulatora pobrany przy budowie, żeby start nie zależał od sieci
RUN firebase setup:emulators:ui
EXPOSE 9099 4000
CMD ["firebase", "emulators:start", "--only", "auth", "--project", "demo-vaglio", "--import=/data", "--export-on-exit=/data"]
