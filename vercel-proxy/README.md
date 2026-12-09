# Релей Bot API на Vercel

Нужен, если `api.telegram.org` заблокирован провайдером и нет VPN.
Проверено из вашей сети: `*.vercel.app` доступен, а `*.workers.dev` и
`dash.cloudflare.com` — нет.

```
ваш компьютер ──HTTPS──> Vercel ──HTTPS──> api.telegram.org
```

TLS до Telegram остаётся сквозным. Секрет нужен, чтобы релеем не пользовались
посторонние: без него функция отвечает 404.

## Деплой через сайт (без Node.js)

1. Создайте репозиторий на GitHub и загрузите в него содержимое папки
   `vercel-proxy` (`api/index.js`, `vercel.json`, `package.json`).
2. Откройте https://vercel.com/new → **Import** репозиторий → **Deploy**.
3. **Settings → Environment Variables** → добавьте `PROXY_SECRET`
   (длинная случайная строка, например 32 символа).
4. **Deployments → Redeploy**, чтобы переменная применилась.
5. Проверьте в браузере:
   `https://<проект>.vercel.app/<PROXY_SECRET>/bot<TOKEN>/getMe`
   Должен вернуться JSON `{"ok":true,...}`.

## Настройка бота

```ini
BOT_API_BASE=https://<проект>.vercel.app/<PROXY_SECRET>
PROXY_URL=
```

```powershell
python check_net.py   # OK: @ваш_бот
python bot.py
```

## Деплой через CLI (если есть Node.js)

```powershell
cd vercel-proxy
npx vercel login
npx vercel --prod
npx vercel env add PROXY_SECRET production
npx vercel --prod
```

## Важно

- Бесплатный тариф Vercel: 1 млн вызовов в месяц — с запасом.
- Лимит длительности функции — 10 секунд, поэтому бот в режиме релея
  опрашивает Telegram короткими запросами (`POLLING_TIMEOUT`, по умолчанию 5 с).
- Если релей не отвечает, смотрите Vercel → Project → Logs.
