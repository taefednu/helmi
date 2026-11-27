import type { AppState } from '../../state/machine'
import { agentScreen } from './agent'
import { cardScreen } from './card'
import { doneScreen } from './done'
import { failedScreen } from './failed'
import { idleScreen } from './idle'
import { itemScreen } from './item'
import { listeningScreen } from './listening'
import { offlineScreen } from './offline'
import { brand, messagePage } from './layout'
import { caps, type PageSpec } from './page'
import { copy } from '../../copy'
import { peopleScreen } from './people'
import { pairingScreen } from './pairing'
import { restingScreen } from './resting'
import { receiptScreen } from './receipt'
import { moreScreen } from './more'
import { createdScreen, newAgentScreen } from './newagent'
import { rememberedScreen } from './remembered'
import { sendingScreen } from './sending'
import { thinkingScreen } from './thinking'

export type { ContainerSpec, ImageSpec, PageSpec } from './page'

/** Экран по состоянию: единственная точка входа для render.ts. */
function build(s: AppState): PageSpec {
  switch (s.screen) {
    case 'idle':
      return s.status.agent === 'resting' ? restingScreen(s) : idleScreen(s)
    case 'card':
      return cardScreen(s)
    case 'sending':
      return sendingScreen(s)
    case 'listening':
      return listeningScreen(s)
    case 'thinking':
      return thinkingScreen(s)
    case 'done':
      return doneScreen(s)
    case 'failed':
      return failedScreen(s)
    case 'offline':
      return offlineScreen(s)
    case 'pairing':
      return pairingScreen(s)
    case 'agent':
      return agentScreen(s)
    case 'item':
      return itemScreen(s)
    case 'people':
      return peopleScreen(s)
    case 'more':
      return moreScreen(s)
    case 'receipt':
      return receiptScreen(s)
    case 'undone':
      return messagePage({ head: brand(), nowMs: s.nowMs }, { title: copy.sending.undone })
    case 'stopped':
      return messagePage({ head: brand(), nowMs: s.nowMs }, { title: copy.stopped })
    case 'created':
      return createdScreen(s)
    case 'newagent':
      return newAgentScreen(s)
    case 'remembered':
      return rememberedScreen(s)
  }
}

/** Шапка (`hdr`) выводится ЗАГЛАВНЫМИ: ширину под неё меряют сами экраны, строки copy.ts не меняются. */
export function pageFor(s: AppState): PageSpec {
  const p = build(s)
  return {
    ...p,
    containers: p.containers.map((c) =>
      c.name === 'hdr' ? { ...c, content: caps(c.content) } : c,
    ),
  }
}
