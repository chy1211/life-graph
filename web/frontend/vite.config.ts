import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  base: '/',
  build: {
    outDir: resolve(__dirname, '../dist'),
    emptyOutDir: true,
    rollupOptions: {
      input: {
        v2: resolve(__dirname, 'v2.html'),
        friend: resolve(__dirname, 'friend.html'),
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8099',
      '/gmaps': 'http://127.0.0.1:8099',
      '/login': 'http://127.0.0.1:8099',
    },
  },
});
