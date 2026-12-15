// Service worker mínimo: só existe para o Chrome aceitar instalar o painel como app.
// Não guarda nada em cache — os dados são sempre ao vivo.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
