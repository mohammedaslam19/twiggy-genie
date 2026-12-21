import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development the FastAPI server runs on :8000; in production FastAPI serves the built files itself.
const backend = 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': backend,
      '/mcp': backend,
      '/healthz': backend,
    },
  },
})
