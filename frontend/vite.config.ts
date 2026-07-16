import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      // local dev: FastAPI runs on :8000 (uvicorn index:app --app-dir api)
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
