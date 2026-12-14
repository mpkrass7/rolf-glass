import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// BASE_PATH is "/rolf-glass/" on GitHub Pages and "/" everywhere else.
// In dev, /api calls are forwarded to the FastAPI backend on :8000.
export default defineConfig({
  base: process.env.BASE_PATH ?? '/',
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://localhost:8000' },
  },
})
