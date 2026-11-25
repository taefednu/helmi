import { AudioInputSource, type EvenAppBridge } from '@evenrealities/even_hub_sdk'

export type MicBridge = Pick<EvenAppBridge, 'audioControl' | 'onEvenHubEvent'>

/** Минимум между обновлениями уровня: ≤ 5 в секунду (glasses-ux, LISTENING). */
const LEVEL_INTERVAL_MS = 200
const INT16_MAX = 32768

/** RMS s16le-кадра, 0..1. Нечётный хвостовой байт и пустой кадр игнорируются. */
export function rms(pcm: Uint8Array): number {
  const n = pcm.length >> 1
  if (n === 0) return 0
  const view = new DataView(pcm.buffer, pcm.byteOffset, n * 2)
  let sum = 0
  for (let i = 0; i < n; i++) {
    const s = view.getInt16(i * 2, true)
    sum += s * s
  }
  return Math.min(1, Math.sqrt(sum / n) / INT16_MAX)
}

export function createMic(
  bridge: MicBridge,
  onFrame: (pcm: Uint8Array) => void,
  onLevel: (level: number) => void,
) {
  let unsubscribe: (() => void) | null = null
  let lastLevelAt = -Infinity

  const detach = () => {
    unsubscribe?.()
    unsubscribe = null
  }

  async function start(): Promise<boolean> {
    if (unsubscribe) return true
    lastLevelAt = -Infinity
    // подписка до audioControl, чтобы не потерять первый кадр
    unsubscribe = bridge.onEvenHubEvent((event) => {
      const pcm = event.audioEvent?.audioPcm
      if (!unsubscribe || !pcm || pcm.length === 0) return
      onFrame(pcm)
      const now = Date.now()
      if (now - lastLevelAt >= LEVEL_INTERVAL_MS) {
        lastLevelAt = now
        onLevel(rms(pcm))
      }
    })
    let ok: boolean
    try {
      ok = await bridge.audioControl(true, AudioInputSource.Glasses)
    } catch {
      ok = false
    }
    if (!ok) {
      detach()
      onLevel(0)
    }
    return ok
  }

  async function stop(): Promise<void> {
    if (!unsubscribe) return
    detach()
    try {
      await bridge.audioControl(false)
    } catch {
      // микрофон уже закрыт хостом; кадры мы и так не принимаем
    }
  }

  return { start, stop }
}
