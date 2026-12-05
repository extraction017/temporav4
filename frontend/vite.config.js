import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: { license: true },
  server: {
    host: 'localhost',
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:5000' },
  },
  preview: {
    host: 'localhost',
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:5000' },
  },
})
