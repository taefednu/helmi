import {
  CreateStartUpPageContainer,
  OsEventTypeList,
  TextContainerProperty,
  waitForEvenAppBridge,
} from '@evenrealities/even_hub_sdk'
import { rootScreen } from './ui/screens/root'

const bridge = await waitForEvenAppBridge()

const created = await bridge.createStartUpPageContainer(
  new CreateStartUpPageContainer({
    containerTotalNum: 1,
    textObject: [new TextContainerProperty(rootScreen.container)],
  }),
)
if (created !== 0) console.error('[nod] createStartUpPageContainer failed', created)

bridge.onEvenHubEvent((event) => {
  const type = (event.sysEvent ?? event.textEvent)?.eventType
  // Корневой экран: двойной тап = выход с системным диалогом.
  if (type === OsEventTypeList.DOUBLE_CLICK_EVENT) void bridge.shutDownPageContainer(1)
})

console.log('[nod] ready')
