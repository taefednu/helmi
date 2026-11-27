// Store build: `pnpm run pack` (HELMI_PUBLIC_URL, https only). The simulator build is `pnpm run pack:dev`.
// `--dry` validates and prints the plan without building.
import { execSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import console from 'node:console'
import process from 'node:process'
import { URL } from 'node:url'

function storeConfig(vars) {
  const raw = vars.HELMI_PUBLIC_URL?.trim()
  if (!raw)
    throw new Error(
      'HELMI_PUBLIC_URL is not set. Example: HELMI_PUBLIC_URL=https://helmi.example.com pnpm run pack',
    )
  if (vars.VITE_NOD_MODE && vars.VITE_NOD_MODE !== 'live')
    throw new Error(
      `VITE_NOD_MODE=${vars.VITE_NOD_MODE}: the store build is always live (unset it)`,
    )
  let url
  try {
    url = new URL(raw)
  } catch {
    throw new Error(`HELMI_PUBLIC_URL is not a URL: ${raw}`)
  }
  if (url.protocol !== 'https:')
    throw new Error(`HELMI_PUBLIC_URL must be https, got ${url.protocol}//`)
  if (
    /^(localhost|127\.|\[::1\]|0\.0\.0\.0)/.test(url.hostname) ||
    url.hostname.endsWith('.localhost')
  )
    throw new Error(`HELMI_PUBLIC_URL must not point at localhost: ${url.host}`)
  return { origin: url.origin, apiUrl: url.origin, wsUrl: `wss://${url.host}/ws` }
}

try {
  const cfg = storeConfig(process.env)
  const manifest = JSON.parse(readFileSync('app.json', 'utf8'))
  for (const p of manifest.permissions) if (p.name === 'network') p.whitelist = [cfg.origin]
  const plan = `whitelist=${JSON.stringify([cfg.origin])} api=${cfg.apiUrl} ws=${cfg.wsUrl}`
  if (process.argv.includes('--dry')) {
    console.log(plan)
  } else {
    const file = join(mkdtempSync(join(tmpdir(), 'helmi-pack-')), 'app.json')
    writeFileSync(file, JSON.stringify(manifest, null, 2))
    const buildEnv = {
      ...process.env,
      VITE_NOD_MODE: 'live',
      VITE_NOD_API_URL: cfg.apiUrl,
      VITE_NOD_WS_URL: cfg.wsUrl,
    }
    execSync('pnpm build', { stdio: 'inherit', env: buildEnv })
    execSync(`evenhub pack ${file} dist -o helmi.ehpk --sdk-ver 0.0.16`, { stdio: 'inherit' })
    console.log(`${plan} manifest=${file}`)
  }
} catch (e) {
  console.error(`pack: ${e instanceof Error ? e.message : e}`)
  process.exit(1)
}
