import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Fail loudly if the port is taken instead of moving to another one.
    strictPort: true,
    // Forward API calls to FastAPI, so the browser sees one origin and needs no CORS.
    proxy: {
      '/api': { target: 'http://localhost:8100', ws: true },
    },
  },
})
