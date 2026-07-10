/**
 * Web Push service worker (Plan 5 Task 8). Served at `/sw.js` (Vite serves `public/` at root).
 * Kept minimal/vanilla — no build step touches this file, so it must run as-is in the browser.
 *
 * Payload shape (Task 7 report, `app/notify/transport.py`):
 *   critical: {"title": "...", "body": "...", "severity": "critical", "alert_id": N, "branch_id": N}
 *   warning batch: {"title": "יש לך N התראות חדשות", "body": "...", "severity": "warning", "count": N, "alert_ids": [...]}
 */

self.addEventListener("push", (event) => {
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch {
    payload = {};
  }

  const title = payload.title || "התראה חדשה";
  const options = {
    body: payload.body || "",
    dir: "rtl",
    lang: "he",
    data: payload,
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then((clientList) => {
        for (const client of clientList) {
          if ("focus" in client) {
            if ("navigate" in client) {
              client.navigate("/alerts");
            }
            return client.focus();
          }
        }
        if (self.clients.openWindow) {
          return self.clients.openWindow("/alerts");
        }
      }),
  );
});
