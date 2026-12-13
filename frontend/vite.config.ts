import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const backend = process.env.SMCS_API_ORIGIN || 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    proxy: { '/api': backend, '/media': backend },
  },
});
