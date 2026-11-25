import { copy } from '../../copy'
import { join, mainPage, type PageSpec } from './page'

export function offlineScreen(): PageSpec {
  return mainPage(join(copy.offline.title, copy.offline.retrying))
}
