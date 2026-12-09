// Vercel-функция: reverse-proxy для Telegram Bot API.
// Нужна, когда api.telegram.org заблокирован провайдером.
//
// vercel.json перенаправляет все пути на эту функцию, при этом req.url
// сохраняет исходный путь, поэтому разбираем его как есть:
//   /<PROXY_SECRET>/bot<token>/<method>?<query>
//
// Адрес для .env:  https://<проект>.vercel.app/<PROXY_SECRET>
// Переменная окружения PROXY_SECRET обязательна.

const SECRET = process.env.PROXY_SECRET || "";

module.exports = async (req, res) => {
  const url = new URL(req.url, "https://relay.local");
  const parts = url.pathname.split("/").filter(Boolean); // ['<secret>', 'bot..', 'getMe']

  if (!SECRET || parts[0] !== SECRET) {
    res.statusCode = 404;
    res.end("Not found");
    return;
  }

  const apiPath = "/" + parts.slice(1).join("/");
  if (!apiPath.startsWith("/bot")) {
    res.statusCode = 400;
    res.end("Bad path");
    return;
  }

  const target = "https://api.telegram.org" + apiPath + url.search;

  const headers = { ...req.headers };
  delete headers.host;
  delete headers.connection;
  delete headers["content-length"];

  const init = { method: req.method, headers, redirect: "follow" };
  if (req.method !== "GET" && req.method !== "HEAD") {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    init.body = Buffer.concat(chunks);
  }

  try {
    const upstream = await fetch(target, init);
    res.statusCode = upstream.status;
    const contentType = upstream.headers.get("content-type");
    if (contentType) res.setHeader("content-type", contentType);
    res.end(Buffer.from(await upstream.arrayBuffer()));
  } catch (err) {
    res.statusCode = 502;
    res.end("Upstream error: " + err.message);
  }
};

// Тело запроса (multipart/form-data от Telegram) читаем сами.
module.exports.config = { api: { bodyParser: false } };
