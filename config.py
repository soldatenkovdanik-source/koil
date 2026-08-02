import os
import sys
sys.stderr = sys.stdout

# ============================================================
#  НАСТРОЙКИ ДЛЯ БОТА-МАГАЗИНА
# ============================================================

# ---------- Telegram Bot ----------
BOT_TOKEN = os.getenv("8918697735:AAF3QRk3kfLsfGjgApLbdy0e_cIl2yAkbdo")

# ---------- Platega ----------
PLATEGA_MERCHANT_ID = os.getenv("PLATEGA_MERCHANT_ID", "ваш_merchant_id")
PLATEGA_SECRET = os.getenv("PLATEGA_SECRET", "ваш_secret")
PLATEGA_CALLBACK_URL = os.getenv("PLATEGA_CALLBACK_URL", "https://ваш-бот.onrender.com/webhook/platega")

# ---------- База данных ----------
DB_PATH = os.getenv("DB_PATH", "shop.db")

# ---------- Админ-панель ----------
ADMIN_PASSWORD = "123r123"  # пароль для входа в админку

# ---------- Реферальная программа ----------
REFERRAL_BONUS_CLICK = 5      # звёзд за переход по ссылке
REFERRAL_BONUS_PURCHASE = 5   # звёзд за первую покупку реферала

# ---------- Цены (в рублях) ----------
STARS_PRICES = {
    50: 68.68,
    100: 137.36,
    250: 343.40,
    500: 686.80,
    1000: 1373.60,
}

PREMIUM_PRICES = {
    3: 1122.93,
    6: 1497.24,
    12: 2713.74,
}

# ---------- Настройки веб-сервера ----------
WEB_HOST = "0.0.0.0"
WEB_PORT = int(os.getenv("PORT", 8080))
