import { defineConfig } from 'vitest/config'

export default defineConfig({
  server: { host: true, port: 5173, strictPort: true },
  build: { target: 'esnext' },
  test: { include: ['src/**/*.test.ts'] },
})
