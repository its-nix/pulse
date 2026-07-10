import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { registerServiceWorker } from './notifications/push.ts'

// Register the Web Push service worker on app start (Plan 5 Task 8) — a no-op in browsers
// without the API, and idempotent if the app is reloaded (the browser reuses the registration).
void registerServiceWorker()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
