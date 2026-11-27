import { defineConfig } from 'vitest/config'

export default defineConfig({
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    // e2e: no reload on source edits mid-run (tools/e2e_replay.py); null turns the watcher off
    watch: process.env.NOD_VITE_NO_WATCH ? null : undefined,
  },
  build: { target: 'esnext' },
  test: { include: ['src/**/*.test.ts'] },
})
