# Helmi — словарь терминов ru / en (F33)

Один словарь для очков (`glasses/src/copy.ts`), телефона (`backend/nod/phone_text.py`) и бота (`t(lang, key)` бэкенда). Новый термин в UI — сначала строка здесь, потом ключи в обоих языках. Владелец — ведущий (orchestration-v3 §2).

## Продукт и действия
| ru | en | Где | Замечание |
|---|---|---|---|
| Helmi | Helmi | везде | не переводится; на очках только на главном |
| агент | agent | везде | |
| Входящие | Inbox | базовый агент | |
| Поручения | Errands | базовый агент | |
| поручение / дело | errand / task | экран агента | «дело» — любая строка агента (Item) |
| карточка | card | очки, бот | одно действие на одобрение |
| чек | receipt | очки, бот, телефон | «что ушло: кому, когда, текст» |
| обещание | promise | Поручения | «скину презу завтра» |
| пинок | nudge | внутреннее | в UI не пишем; в UI — «напоминание» / reminder |
| сводка группы | group digest | F28 | |
| передача дела | handoff | F23 | тост: «Входящие передали дело Поручениям» / «Inbox handed the task to Errands» |
| цепочка дела | task chain | F23, `Chain` | |
| Отправить | Send | кнопки | |
| Отменить | Undo | окно 5 с | |
| Пропустить | Skip | кнопки | |
| Изменить / Сказать иначе | Edit / Say it differently | бот / очки | |
| Больше не читать этот чат | Stop reading this chat | F27 | |
| Что Helmi прочитал | What Helmi read | F27, `Seen` | |
| пауза | pause | везде | «Helmi на паузе» / «Helmi is paused» |
| сопряжение, код сопряжения | pairing, pairing code | S20, телефон | |
| база знаний (Helmi Memory) | knowledge base (Helmi Memory) | Диск | имя папки не переводится |
| Подключения | Connections | телефон | |
| «скоро» | "soon" | неготовое | серым, не кликается как рабочее |
| (предположил) | (assumed) | S11, F30 | |
| Понял так | Here's what I got | S11 | |
| Запомнил | Got it | S12 | |
| Не расслышал, удерживай и говори | Didn't catch that, hold and speak | голос | |

## Режимы приватности (F27)
| ru | en |
|---|---|
| Без ограничений | Everything |
| Всё, кроме… | Everything except… |
| Только выбранное | Only what I choose |
| Отдельная папка «Helmi» | A separate "Helmi" folder |

## Персонажи (F31, `characters.md` §3)
| key | ru | en |
|---|---|---|
| `postman` | Почтальон | Postman |
| `negotiator` | Переговорщик | Negotiator |
| ⚠️ ПОПРАВКА (28.11) | на очках (ru) — «Дипломат» (не влезал в 120 px); ключ `negotiator` не меняется | — |
| `seller` | Продажник | Seller |
| `owl` | Сводчик | Digest Owl |
| `scout` | Разведчик | Scout |
| `rookie` | Новенький | Rookie |
| `secretary` | Секретарь | Secretary |
| `archivist` | Архивариус | Archivist |

## Характер агента (`temper`)
| key | ru | en |
|---|---|---|
| `business` | деловой | businesslike |
| `friendly` | дружелюбный | friendly |
| `grumpy` | ворчливый | grumpy |

## Тарифы (F29, только экран)
| ru | en |
|---|---|
| Бесплатно | Free |
| Helmi Pro | Helmi Pro |
| Бета — Pro бесплатно | Beta: Pro is free |
