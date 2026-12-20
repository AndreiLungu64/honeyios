import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development the dashboard talks to the collector through Vite's proxy,
// so the browser only ever sees one origin.
const collector = process.env.COLLECTOR_ORIGIN ?? 'http://127.0.0.1:4000';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': collector,
      '/ws': { target: collector.replace(/^http/, 'ws'), ws: true },
    },
  },
});
