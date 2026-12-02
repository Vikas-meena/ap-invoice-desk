import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run dev` serves the screens on :5173 and forwards /api (including the event stream) to FastAPI on :8000.
// `npm run build` writes the static files that FastAPI serves in production.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: '../backend/app/static', emptyOutDir: true },
  server: { proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: true } } },
})
