import react, { reactCompilerPreset } from '@vitejs/plugin-react';
import babel from '@rolldown/plugin-babel';
import { defineConfig } from 'vite';

// https://vite.dev/config/
const proxy = {
  '/api': process.env.BACKEND_URL || 'http://127.0.0.1:8000',
  '/health': process.env.BACKEND_URL || 'http://127.0.0.1:8000',
};
export default defineConfig({
  server: { proxy },
  preview: { proxy },
  devtools: {
    // Remove this `apply` property to enable devtools for build as well
    apply: 'serve',
  },
  plugins: [react(), babel({ presets: [reactCompilerPreset()] })],
});
