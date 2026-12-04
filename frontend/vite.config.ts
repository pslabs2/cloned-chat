import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // ws: live transcription streams audio over a WebSocket at /api/transcribe.
      '/api': { target: 'http://localhost:8000', ws: true },
    },
  },
})
