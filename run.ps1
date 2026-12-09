# Запуск бота на Windows: .\run.ps1
$ErrorActionPreference = "Stop"

if (-not (Test-Path ".env")) {
    Write-Host "Нет файла .env. Создайте его из .env.example и укажите BOT_TOKEN." -ForegroundColor Yellow
    Copy-Item ".env.example" ".env"
    Write-Host "Файл .env создан — откройте его и заполните BOT_TOKEN, затем запустите снова." -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path ".venv")) {
    Write-Host "Создаю виртуальное окружение..." -ForegroundColor Cyan
    python -m venv .venv
}

Write-Host "Устанавливаю зависимости..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
& .\.venv\Scripts\python.exe -m pip install --quiet -r requirements.txt

Write-Host "Проверяю доступ к Telegram API..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe check_net.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "Включите VPN или укажите PROXY_URL в .env и запустите снова." -ForegroundColor Yellow
    exit 1
}

Write-Host "Запускаю бота..." -ForegroundColor Green
& .\.venv\Scripts\python.exe bot.py