import type { AppState } from '../../state/machine'
import { agentScreen } from './agent'
import { cardScreen } from './card'
import { doneScreen } from './done'
import { failedScreen } from './failed'
import { idleScreen } from './idle'
import { itemScreen } from './item'
import { listeningScreen } from './listening'
import { offlineScreen } from './offline'
import { bigPhrase, brand, messagePage } from './layout'
import type { PageSpec } from './page'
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

/** Тост из одной фразы (S5 «отменил», «не читаю чат»): крупно картинкой; пустой `lines` — контейнер, что ловит ввод. */
function toast(s: AppState, phrase: string): PageSpec {
  const lead = bigPhrase(phrase)
  return messagePage(
    { head: brand(), nowMs: s.nowMs },
    lead ? { lead, lines: '' } : { title: phrase },
  )
}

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
      return toast(s, copy.sending.undone)
    case 'stopped':
      return toast(s, copy.stopped)
    case 'created':
      return createdScreen(s)
    case 'newagent':
      return newAgentScreen(s)
    case 'remembered':
      return rememberedScreen(s)
  }
}

export const pageFor = build
