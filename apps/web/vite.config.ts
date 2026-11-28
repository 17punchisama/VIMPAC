/// <reference types="vitest/config" />
import { defineConfig } from 'vite';

// Static build only: the API serves dist/ (no Node on the Pi at runtime).
// JSX uses esbuild's automatic runtime so no extra React plugin dependency is needed.
export default defineConfig({
  base: './',
  esbuild: { jsx: 'automatic' },
  build: { outDir: 'dist', sourcemap: false, target: 'es2020' },
  server: {
    proxy: {
      // Only used with `npm run dev:real` (VITE_API_MODE=real).
      '/api': { target: 'http://localhost:8000', ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['src/test/setup.ts'],
    css: false,
  },
});
