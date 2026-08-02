import os

BOT_TOKEN = os.getenv("8918697735:AAGHYzOXDHzMCrpvORRUSKFiBLaKzeRD7ZE")
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не задан в переменных окружения! Добавьте BOT_TOKEN в Environment Variables на Render.")

DB_PATH = os.getenv("DB_PATH", "shop.db")

REFERRAL_BONUS_CLICK = 5
REFERRAL_BONUS_PURCHASE = 5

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

WEB_HOST = "0.0.0.0"
WEB_PORT = int(os.getenv("PORT", 8080))
