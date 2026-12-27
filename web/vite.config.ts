import tailwindcss from '@tailwindcss/vite';
import { rmSync } from 'node:fs';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react(), tailwindcss(), {
    // The mock worker is for development only.
    name: 'drop-mock-worker',
    apply: 'build',
    closeBundle: () => rmSync('dist/mockServiceWorker.js', { force: true }),
  }],
  server: { proxy: { '/api': 'http://localhost:8000' } },
  test: { environment: 'jsdom', setupFiles: './src/test/setup.ts', environmentOptions: { jsdom: { url: 'http://localhost/' } } },
});
