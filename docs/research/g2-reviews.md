# Что пишут про Even G2 (ресерч 25.11.2026)

Пересказ своими словами. Reddit напрямую прочитать не удалось (недоступен из инструментов), поэтому опора на обзоры, Trustpilot, X и базу поддержки Even. Агентам: при необходимости дополнить через `scout` (WebSearch/WebFetch).

## Сводка

| Тема | Что пишут | Источник |
|---|---|---|
| Bluetooth | Главная боль. Очки и кольцо отваливаются от приложения; на старте — так часто, что обозреватель чуть не бросил; после апдейтов заметно лучше. У поддержки отдельные статьи под каждый вид отвала | Gizmodo, TechCrunch (июль 2026), Tom's Guide, Engadget, support.evenrealities.com |
| Уведомления | Теряются SMS, Slack, почта; на iPhone 17 / iOS 26 SMS не показывались; Instagram работал и пропадал до сброса. Нет глубокой интеграции с телефоном | TechRadar, Gizmodo |
| Ответить нельзя | Очки только показывают уведомления, ответить на сообщение нельзя | Gizmodo |
| Управление | Жесты капризные, промахи; функции запускаются без подтверждения; кольцо: двойной тап приходится повторять, скролл проскакивает | TechRadar, Gizmodo, Engadget, Tom's Guide |
| Встроенный ИИ | Часто не понимает запрос, ответ только текстом; транскрипция путает имена | TechRadar, Gizmodo |
| Перевод | Не определяет язык сам | TechRadar |
| Цена | $599 + кольцо $249; есть дешевле (Ray-Ban Meta 2 за $379, RayNeo Air 3S за $269) | Tom's Guide, TechRadar |
| Поддержка | Trustpilot: общий рейтинг скрыт за нарушения (удалены фейковые отзывы), 43% — одна звезда; отказы в возврате, платная «инспекция» до гарантии | Trustpilot |
| Плюсы | Выглядят как обычные очки, лёгкие (~36 г), без камеры (приватность), батарея до 2 дней, Even Hub быстро растёт, Terminal Mode для кодинг-агентов | Wareable, Tom's Guide, X |

## Вывод для Nod

Самая громкая боль, которую закрывает софт, — **прочитать и сразу ответить**. Nod делает именно это, и делает действие безопасным (подтверждение). Bluetooth мы не починим — значит, плагин должен переживать обрывы (очередь в localStorage, переподключение).

## Ссылки

- https://www.techradar.com/computing/virtual-reality-augmented-reality/even-realities-g2-review
- https://gizmodo.com/even-realities-even-g2-review-2000687632
- https://www.engadget.com/mobile/even-realities-g2-first-look-this-years-best-looking-new-smart-glasses-still-need-work-151500132.html
- https://www.tomsguide.com/computing/smart-glasses/even-realities-g2-smart-glasses-review
- https://techcrunch.com/2026/07/11/smart-glasses-without-a-camera-even-realities-bets-productivity-beats-recording-everyone/
- https://www.wareable.com/wearable-tech/even-realities-g2-r1-review
- https://www.trustpilot.com/review/www.evenrealities.com
- https://support.evenrealities.com/hc/en-us/articles/13499349578255-G2-And-R1-Connection-Failure
- https://x.com/EvenRealities/status/2048702198297829684 (Terminal Mode, v2.2.0)
