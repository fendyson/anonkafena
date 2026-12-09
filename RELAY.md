# Релей Bot API (уже развёрнут)

```
Vercel-проект: anonka-relay
Адрес:         https://anonka-relay.vercel.app
Секрет:        хранится в .env (BOT_API_BASE), в git не попадает
```

Схема: `бот → Vercel → api.telegram.org`. Нужна потому, что провайдер блокирует
IP Telegram, а `PROXY_URL` с публичными прокси нестабилен.

## Почему секрет в URL

Без секрета функция отвечает `404`. Секрет — единственное, что защищает релей
от использования посторонними. Он лежит в `.env` (в `.gitignore`).

## Ротация секрета

1. Vercel → проект `anonka-relay` → Settings → Environment Variables →
   `PROXY_SECRET` → Edit → новое значение.
2. Deployments → Redeploy (последний деплой → ⋯ → Redeploy).
3. Обновите `BOT_API_BASE` в `.env`: `https://anonka-relay.vercel.app/<новый_секрет>`.
4. `python check_net.py` → `OK: @anonkafena_bot`, затем `python bot.py`.

## Если релей перестал отвечать

- Vercel → проект → **Logs**: видно ошибки функции.
- Проверьте `https://anonka-relay.vercel.app/<секрет>/bot<TOKEN>/getMe` в браузере.
- Если `404` — не совпадает секрет; если `401` — токен бота отозван в BotFather.
- Если адрес недоступен из сети — проверьте `python check_net.py`.

## Пересборка с нуля

```powershell
cd vercel-proxy
npx vercel login
npx vercel --prod
npx vercel env add PROXY_SECRET production
npx vercel --prod
```
