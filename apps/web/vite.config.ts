import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const BACKEND = process.env.PVCFO_BACKEND_URL ?? 'http://127.0.0.1:8000';

// Local-only build: no CDN, no external fonts, no analytics. The dev server
// proxies the API (and /health) to the local FastAPI service so the browser
// only ever talks to its own origin.
export default defineConfig({
  base: '/',
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: false,
    proxy: {
      '/v1': { target: BACKEND, changeOrigin: true },
      '/health': { target: BACKEND, changeOrigin: true },
    },
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    target: 'es2022',
    sourcemap: false,
  },
});
