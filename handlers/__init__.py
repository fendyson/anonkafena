from aiogram import Router

from . import admin, chat, user

# Порядок важен: команды пользователя → админ-команды → пересылка сообщений
routers: list[Router] = [user.router, admin.router, chat.router]
