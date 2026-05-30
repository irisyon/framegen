import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Two build targets:
//  - default (local): served by the FastAPI backend at '/', output to ../server/static
//  - pages (GitHub Pages): served from a repo subpath, output to ./dist
// VITE_BASE lets the Pages workflow inject "/<repo-name>/" (or "/" for a custom domain).
const pages = process.env.DEPLOY_TARGET === 'pages'

export default defineConfig({
  plugins: [react()],
  base: pages ? (process.env.VITE_BASE || '/framegen/') : '/',
  server: {
    port: 5174,
    proxy: {
      '/api': 'http://localhost:8765',
      '/ws': { target: 'ws://localhost:8765', ws: true },
    },
  },
  build: {
    outDir: pages ? 'dist' : '../server/static',
    emptyOutDir: true,
  },
})
