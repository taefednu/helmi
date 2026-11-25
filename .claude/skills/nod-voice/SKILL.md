---
name: nod-voice
description: Голос в Nod — захват PCM с микрофона очков, стрим по WebSocket, сборка WAV, распознавание через провайдера STT, голосовые Telegram (OGG/Opus), бюджет задержки. Используй для задач в glasses/src/audio и backend/nod/stt.
---
# Голос

- Очки: `audioControl(true, AudioInputSource.Glasses)` → `event.audioEvent.audioPcm` (Uint8Array, PCM 16 кГц, s16le, моно, 100 мс = 3200 байт) → бинарные кадры в WS между `audio.start` и `audio.end`. Стоп — `audioControl(false)`. Индикатор уровня — RMS кадра → `▁▂▃▅▆`, обновление не чаще 5 раз/с.
- Таймаут записи 20 с; пустая запись (RMS ниже порога всё время) → «Didn't catch that».
- Бэкенд: склеить кадры → WAV-заголовок в памяти → `SttProvider.transcribe(audio, mime, lang_hint)`.
- Голосовые Telegram: OGG/Opus — большинство провайдеров принимают как есть; если нет — `ffmpeg` в WAV 16 кГц моно.
- Провайдер выбирается в `.env` (`STT_PROVIDER`). Сравнение и выбор — фаза 3, результат в `docs/kb/decisions.md` и задержки в `docs/kb/numbers.md`.
- Подсказка языка: `ru` по умолчанию, `uz` и `en` допустимы; если провайдер умеет автоопределение — использовать.
- Аудио не хранить. Расшифровки — только в памяти/карточке, в логи не писать.
