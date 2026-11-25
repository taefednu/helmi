import { copy } from '../../copy'

/** Корневой экран: один текстовый контейнер, он же ловит ввод. */
export const rootScreen = {
  container: {
    xPosition: 0,
    yPosition: 0,
    width: 576,
    height: 288,
    borderWidth: 0,
    borderColor: 5,
    paddingLength: 8,
    containerID: 1,
    containerName: 'root',
    content: `${copy.root.title}\n\n${copy.root.hint}`,
    isEventCapture: 1,
  },
} as const
