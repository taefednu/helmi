import { copy } from '../../copy'
import { join, mainPage, type PageSpec } from './page'

/** S21 (glasses-ux-v3): дневной лимит. Картинка «Почтальон спит» — после pixel-artist, пока только текст. */
export function restingScreen(): PageSpec {
  return mainPage(join(copy.resting.now, '', copy.resting.limit, copy.resting.bot))
}
