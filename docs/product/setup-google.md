# Настройка Google Cloud для Helmi

Займёт около 15 минут. Нужен браузер и твой Gmail. Консоль Google на английском, поэтому названия кнопок ниже даны так, как они написаны в консоли.

Что получится в конце: проект в Google Cloud, включённые Calendar и Drive, экран согласия в режиме Testing и OAuth-клиент. Его Client ID и Client secret ты сам впишешь в `backend/.env`.

> Client ID и Client secret в чат не вставляй, ни мне, ни кому-то ещё. Они живут только в `backend/.env`.

## 1. Создать проект

1. Открой https://console.cloud.google.com и войди под своим Gmail.
2. Меню (☰) → **IAM & Admin** → **Create a Project**.
3. **Project Name**: `Helmi`. Поле **Location** оставь как есть.
4. Нажми **Create** и подожди минуту.

Что увидишь: Dashboard проекта, вверху в выборе проекта написано `Helmi`. Дальше все шаги делаются в этом проекте, проверь это перед каждым шагом.

## 2. Включить два API

1. Меню → **APIs & Services** → **Library**.
2. В поиске набери `Google Calendar API`, открой его и нажми **Enable**.
3. Вернись в **Library**, найди `Google Drive API` и тоже нажми **Enable**.
4. Так же включи `Gmail API` (с 29.11: письма читаются и отправляются через неё).

Что увидишь: после каждого **Enable** откроется страница API с кнопкой **Disable** или **Manage**. Значит, включено.

## 3. Экран согласия (Google Auth Platform)

Старой страницы «OAuth consent screen» больше нет. Теперь это раздел **Google Auth Platform** с пунктами **Branding**, **Audience**, **Clients**, **Data access**.

1. Меню → **Google Auth Platform** → **Branding**.
2. Появится «Google Auth platform not configured yet». Нажми **Get Started**.
3. **App Information**: **App name** `Helmi`, **User support email** твой Gmail, затем **Next**.
4. **Audience**: выбери **External**, затем **Next**.
5. **Contact Information**: твой Gmail, затем **Next**.
6. **Finish**: отметь «I agree to the Google API Services: User Data Policy», нажми **Continue**, потом **Create**.

Что увидишь: страницу Google Auth Platform с меню слева.

## 4. Добавить себя в тестеры

1. Слева **Audience**. Проверь, что **Publishing status** = **Testing**. Кнопку **Publish app** не нажимай.
2. Ниже, в блоке **Test users**, нажми **Add users**, впиши свой Gmail и нажми **Save**.

Что увидишь: твой адрес в списке Test users.

Что значит режим Testing:
- войти могут только люди из списка, максимум 100;
- доступ, который ты выдашь Helmi, живёт **7 дней**, после этого Google его отзывает. Тогда просто подключаешь Google в Helmi заново (на демо это не повлияет, если подключиться за 1–2 дня до сдачи);
- при входе Google покажет предупреждение, что приложение не проверено. Это нормально: нажимай **Continue** (надпись на кнопке не подтверждена в документации; если её нет, нажми **Advanced**, затем «Go to Helmi»).

## 5. Разрешения (scopes)

1. Слева **Data access** → **Add or remove scopes**.
2. Добавь ровно пять scope. Найди их в списке через фильтр или вставь вручную в поле внизу окна (поле ручного ввода не подтверждено в документации):
   - `https://www.googleapis.com/auth/calendar.events`: смотреть и менять события в календарях;
   - `https://www.googleapis.com/auth/calendar.readonly`: читать календари;
   - `https://www.googleapis.com/auth/drive.file`: только файлы, которые создал сам Helmi или которые ты сам ему выбрал. Остальной Диск Helmi не видит;
   - `https://www.googleapis.com/auth/gmail.readonly`: читать новые письма во «Входящих»;
   - `https://www.googleapis.com/auth/gmail.send`: отправить ответ, только после твоего тапа.
3. Подтверди выбор кнопкой внизу окна (название кнопки не подтверждено в документации), потом нажми **Save**.

Что увидишь: пять scope в таблицах на странице Data access. Drive попадёт в non-sensitive; Calendar, скорее всего, в sensitive (не подтверждено в документации).

## 6. Создать OAuth-клиент

1. Слева **Clients** → **Create Client**.
2. **Application type**: **Web application**.
3. **Name**: `Helmi local`.
4. В блоке **Authorized redirect URIs** нажми **Add URI** и вставь ровно эту строку:
   `http://localhost:8787/google/callback`
   Без пробелов и без `/` в конце. **Authorized JavaScript origins** не трогай.
5. Галочку «Use this client for an AI-powered agent», если она есть, не ставь.
6. Нажми **Create**.

Что увидишь: окно с **Client ID** и **Client secret**.

> Client secret Google показывает **один раз**. Потом его уже не посмотреть и не скачать. Не закрывай окно, пока не сделаешь шаг 7. Можно скачать JSON для запаса (название кнопки не подтверждено в документации), но файл положи вне папки проекта, например в «Документы», а не в `nod/`.

Позже, на этапе CP3, страница для телефона будет открываться через публичный HTTPS-адрес (туннель). Тогда Claude Code даст тебе второй redirect URI. Добавишь его здесь же: **Clients** → `Helmi local` → **Add URI** → **Save**.

## 7. Вписать ключи в `backend/.env`

Вариант А, через Блокнот в Windows:
1. В проводнике в адресной строке открой `\\wsl$\Ubuntu\home\taef\projects\nod\backend` (если дистрибутив называется иначе, замени `Ubuntu`).
2. Открой `.env` Блокнотом. Если файла нет, создай его и при сохранении выбери «Все файлы», чтобы не получился `.env.txt`.

Вариант Б, в терминале WSL:
```
cd ~/projects/nod && nano backend/.env
```
Сохранение: Ctrl+O, Enter, выход Ctrl+X.

Допиши в конец две строки, без кавычек и пробелов вокруг `=`:
```
GOOGLE_CLIENT_ID=вставь_сюда_Client_ID
GOOGLE_CLIENT_SECRET=вставь_сюда_Client_secret
```
Сохрани файл. Теперь окно с ключами в консоли можно закрыть.

## Проверка

- [ ] Проект `Helmi` выбран вверху консоли.
- [ ] Calendar API, Drive API и Gmail API в статусе Enabled.
- [ ] Audience: External, Testing, твой Gmail в Test users.
- [ ] Data access: ровно пять scope из шага 5. Вход Google, сделанный до 29.11, надо повторить: у старого токена нет прав Gmail, страница «Подключения» покажет «Переподключить Google».
- [ ] Clients: `Helmi local`, тип Web application, redirect `http://localhost:8787/google/callback`.
- [ ] В `backend/.env` две строки `GOOGLE_CLIENT_ID=` и `GOOGLE_CLIENT_SECRET=`.

Если всё отмечено, напиши Claude Code: **«Google готов»**. Ключи в сообщение не вставляй, бэкенд сам возьмёт их из `.env`.

## Официальные источники

- Создать проект: https://developers.google.com/workspace/guides/create-project
- Включить API: https://developers.google.com/workspace/guides/enable-apis
- Экран согласия (Branding, Audience, Data access): https://developers.google.com/workspace/guides/configure-oauth-consent
- Создать клиент (Clients → Create Client): https://developers.google.com/workspace/guides/create-credentials
- OAuth для веб-сервера (redirect на localhost, secret показывается один раз): https://developers.google.com/identity/protocols/oauth2/web-server
- Срок жизни refresh token в Testing (7 дней): https://developers.google.com/identity/protocols/oauth2
- Режим Testing, лимит 100 тестеров: https://support.google.com/cloud/answer/15549945
- Секрет клиента виден только при создании: https://support.google.com/cloud/answer/15549257
- Предупреждение о непроверенном приложении: https://support.google.com/cloud/answer/7454865
- Scopes Calendar: https://developers.google.com/workspace/calendar/api/auth
- Scope drive.file: https://developers.google.com/workspace/drive/api/guides/api-specific-auth
