import { spawnSync } from 'node:child_process'
import { describe, expect, it } from 'vitest'

const dry = (vars: Record<string, string>) =>
  spawnSync('node', ['scripts/pack.mjs', '--dry'], {
    encoding: 'utf8',
    env: { PATH: process.env.PATH ?? '', ...vars },
  })

describe('store pack script', () => {
  it('derives urls and whitelist from https', () => {
    const r = dry({ HELMI_PUBLIC_URL: 'https://helmi.example.test/' })
    expect(r.status).toBe(0)
    expect(r.stdout).toContain('whitelist=["https://helmi.example.test"]')
    expect(r.stdout).toContain('ws=wss://helmi.example.test/ws')
  })
  it.each([
    [{}, 'HELMI_PUBLIC_URL is not set'],
    [{ HELMI_PUBLIC_URL: 'http://helmi.example.test' }, 'must be https'],
    [{ HELMI_PUBLIC_URL: 'https://localhost:8787' }, 'localhost'],
    [{ HELMI_PUBLIC_URL: 'https://127.0.0.1' }, 'localhost'],
    [{ HELMI_PUBLIC_URL: 'nonsense' }, 'not a URL'],
    [{ HELMI_PUBLIC_URL: 'https://helmi.example.test', VITE_NOD_MODE: 'mock' }, 'always live'],
  ])('refuses %j', (vars, msg) => {
    const r = dry(vars)
    expect(r.status).toBe(1)
    expect(r.stderr).toContain(msg)
  })
})
