import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const backend = process.env.SMCS_API_ORIGIN || 'http://127.0.0.1:8000';
// Keep the browser's Host header, as deploy/nginx.conf does. Django's CSRF check compares the request's
// Origin with that host, so rewriting it (Vite's default for a plain target) would refuse every sign-in.
const proxy = { target: backend, changeOrigin: false };

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    proxy: { '/api': proxy, '/media': proxy },
  },
});
