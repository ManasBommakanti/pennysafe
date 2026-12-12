import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The Flask API runs on :5000; the dev server proxies /api to it.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: '127.0.0.1',
    proxy: { '/api': process.env.API_URL || 'http://127.0.0.1:5000' },
  },
});
