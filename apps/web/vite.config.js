import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { viteSingleFile } from 'vite-plugin-singlefile'

// `npm run build` -> normal multi-file build
// `npm run build:single` -> one self-contained index.html (for sharing a preview)
export default defineConfig(({ mode }) => ({
  plugins: [react(), ...(mode === 'single' ? [viteSingleFile()] : [])],
  test: { environment: 'jsdom', setupFiles: ['./src/test/setup.js'], css: false },
}))
