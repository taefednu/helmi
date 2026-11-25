---
name: nod-demo
description: Как готовить сдачу хакатона — replay-сценарий, съёмка видео ≤3 мин, README с «что было до 23.11» и feature requests, описание для DoraHacks, упаковка .ehpk. Используй в фазах 5–6 и когда Илиан спрашивает про сдачу.
---
# Демо и сдача

Требования — `docs/product/hackathon.md` §«Что сдаём». Сценарий видео — `docs/product/demo-script.md`.

1. **Replay**: записать живой прогон демо-пути (`tools/replay/demo.jsonl`: входящие, шаги агента, ответы моделей, время), проигрывать детерминированно; `/demo 10` → 10/10.
2. **Видео**: слева симулятор (крупно, `--glow` по вкусу), справа телефон второго аккаунта. Англ. озвучка + субтитры, ≤ 3:00. Для склейки и титров — скиллы из videostudio, если найдены при настройке; иначе `ffmpeg`. Ни ключей, ни номеров телефонов в кадре.
3. **README.md** (на английском): одна фраза + гифка/видео, проблема, как работает (схема), треки (Messaging основной, AI второй) и спецприз Telegram, запуск (`mock` без ключей → `replay` → `live` с `setup-manual`), безопасность (approve-before-send), **что существовало до 23.11** (харнесс агентов, официальный шаблон `evenhub-templates`, open-source библиотеки), ограничения, feature requests к API (до 5).
4. **Описание для DoraHacks**: проблема, для кого, как работает, трек — коротко, по-английски, в `docs/kb/submission.md` для копирования.
5. **.ehpk** (опционально): `pnpm -C glasses build && evenhub pack glasses/app.json glasses/dist -o nod.ehpk --sdk-ver <версия SDK из package.json>`.
6. Сдачу (кнопка Submit Build) делает **Илиан**. Репозиторий публичный — проверь перед этим, что в истории git нет секретов (`git log -p | grep` по шаблонам из `guard-secrets`).

## ffmpeg-рецепты (из videostudio, tools/encode.py и tools/qa_video.py)
- Финальный экспорт: `ffmpeg -y -i in.mp4 -c:v libx264 -preset slow -crf 18 -profile:v high -pix_fmt yuv420p -c:a aac -b:a 192k -ar 48000 -movflags +faststart nod-demo.mp4`.
- Длительность и параметры — только `ffprobe -v error -print_format json -show_format -show_streams nod-demo.mp4`, не «по сценарию»: прикидка по тексту уже ошибалась вдвое (videostudio, knowledge/06_editing.md). Лимит хакатона — ≤ 3:00.
- Перед сдачей: длительность ≤ 180 с, 1920×1080, 30 fps, есть звук, громкость около −14 LUFS (`ffmpeg -i nod-demo.mp4 -af loudnorm=print_format=summary -f null -`).
- Субтитры: `.srt` рядом и вшить `-vf subtitles=nod.srt` (нужен ffmpeg с libass).
- Озвучка без ключа — локальный Kokoro (`~/ai-tools/kokoro`, обёртка `videostudio/tools/tts_kokoro.py`), если он есть у Илиана; иначе живой голос.
