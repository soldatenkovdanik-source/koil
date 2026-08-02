# Самый первый вывод, чтобы убедиться, что файл запускается
import sys
print("=== БОТ ЗАПУСКАЕТСЯ ===", file=sys.stdout)
sys.stdout.flush()

# Перенаправляем stderr в stdout как можно раньше
sys.stderr = sys.stdout

import traceback
import logging
import asyncio
import sqlite3
from contextlib import closing

# Настраиваем логирование
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)

try:
    import config as cfg
except Exception as e:
    logging.error(f"❌ Ошибка импорта config.py: {e}")
    logging.error(traceback.format_exc())
    sys.exit(1)

# Проверяем токен
if not cfg.BOT_TOKEN or cfg.BOT_TOKEN == "ваш_токен_бота":
    logging.error("❌ BOT_TOKEN не задан! Установите переменную окружения BOT_TOKEN.")
    logging.error("Сделайте это в панели Render: Environment Variables → BOT_TOKEN = ваш_токен")
    sys.exit(1)

logging.info("🚀 Запуск бота...")
logging.info(f"База данных: {cfg.DB_PATH}")

# Импортируем aiogram только после проверки токена
try:
    from aiogram import Bot, Dispatcher, types
    from aiogram.filters import Command
    from aiogram.fsm.context import FSMContext
    from aiogram.fsm.state import State, StatesGroup
    from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
    from aiohttp import web
except Exception as e:
    logging.error(f"❌ Ошибка импорта aiogram или aiohttp: {e}")
    logging.error(traceback.format_exc())
    sys.exit(1)

# ==================== КОНСТАНТЫ ====================
BOT_TOKEN = cfg.BOT_TOKEN
DB_PATH = cfg.DB_PATH
REFERRAL_BONUS_CLICK = cfg.REFERRAL_BONUS_CLICK
REFERRAL_BONUS_PURCHASE = cfg.REFERRAL_BONUS_PURCHASE
STARS_PRICES = cfg.STARS_PRICES
PREMIUM_PRICES = cfg.PREMIUM_PRICES
WEB_HOST = cfg.WEB_HOST
WEB_PORT = cfg.WEB_PORT

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# ==================== БАЗА ДАННЫХ ====================
def init_db():
    try:
        with closing(sqlite3.connect(DB_PATH)) as conn:
            with conn:
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS users (
                        user_id INTEGER PRIMARY KEY,
                        username TEXT,
                        referrer_id INTEGER,
                        referral_balance INTEGER DEFAULT 0,
                        total_stars_purchased INTEGER DEFAULT 0,
                        joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS referrals (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        referrer_id INTEGER,
                        referred_id INTEGER,
                        bonus_click INTEGER DEFAULT 0,
                        bonus_purchase INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS orders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        order_type TEXT,
                        receiver_id INTEGER,
                        amount INTEGER,
                        price_rub REAL,
                        status TEXT DEFAULT 'pending',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        paid_at TIMESTAMP
                    )
                ''')
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS promocodes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        code TEXT UNIQUE,
                        discount_percent INTEGER,
                        used_by INTEGER,
                        used_at TIMESTAMP,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS tickets (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        subject TEXT,
                        message TEXT,
                        status TEXT DEFAULT 'open',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        closed_at TIMESTAMP
                    )
                ''')
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value TEXT
                    )
                ''')
                defaults = {
                    'menu_text': 'Добро пожаловать!\n\nЗдесь можно приобрести Премиум и Telegram звёзды без верификации КУС и дешевле чем в приложении.',
                    'profile_text': 'Ваш профиль\n\nID: {user_id}\nРеферальный баланс: {balance}🌟\nКуплено звёзд: {total}',
                    'referral_text': 'Реферальная программа\n\nВаша ссылка: {link}\nПриглашено: {count}\nВаш баланс: {balance}🌟',
                    'top_text': 'Топ покупателей звёзд:\n{top}',
                    'support_text': 'Техническая поддержка\n\nАктивных тикетов: {tickets}\n\nСоздать новый тикет — нажмите кнопку.',
                    'rules_text': 'Правила сервиса (можно отредактировать)'
                }
                for key, val in defaults.items():
                    conn.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', (key, val))
                conn.commit()
        logging.info("✅ База данных инициализирована успешно.")
    except Exception as e:
        logging.error(f"❌ Ошибка инициализации БД: {e}")
        raise

def get_setting(key: str) -> str:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute('SELECT value FROM settings WHERE key = ?', (key,))
        row = cursor.fetchone()
        return row[0] if row else None

def get_user(user_id: int) -> dict:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def create_user(user_id: int, username: str = None, referrer_id: int = None):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            conn.execute(
                'INSERT OR IGNORE INTO users (user_id, username, referrer_id) VALUES (?, ?, ?)',
                (user_id, username, referrer_id)
            )
            if referrer_id:
                conn.execute(
                    'UPDATE users SET referral_balance = referral_balance + ? WHERE user_id = ?',
                    (REFERRAL_BONUS_CLICK, referrer_id)
                )
                conn.execute(
                    'INSERT INTO referrals (referrer_id, referred_id, bonus_click) VALUES (?, ?, ?)',
                    (referrer_id, user_id, REFERRAL_BONUS_CLICK)
                )

async def get_referral_link(user_id: int) -> str:
    bot_username = (await bot.get_me()).username
    return f"https://t.me/{bot_username}?start=ref{user_id}"

def get_referral_count(user_id: int) -> int:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute('SELECT COUNT(*) FROM referrals WHERE referrer_id = ?', (user_id,))
        return cursor.fetchone()[0]

def get_top_buyers(limit: int = 10) -> list:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute(
            'SELECT u.username, u.total_stars_purchased FROM users u ORDER BY u.total_stars_purchased DESC LIMIT ?',
            (limit,)
        )
        return cursor.fetchall()

def add_order(user_id: int, order_type: str, receiver_id: int, amount: int, price_rub: float) -> int:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            cursor = conn.execute(
                'INSERT INTO orders (user_id, order_type, receiver_id, amount, price_rub) VALUES (?, ?, ?, ?, ?)',
                (user_id, order_type, receiver_id, amount, price_rub)
            )
            return cursor.lastrowid

def update_order_status(order_id: int, status: str):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            conn.execute(
                'UPDATE orders SET status = ?, paid_at = CURRENT_TIMESTAMP WHERE id = ?',
                (status, order_id)
            )

def get_order(order_id: int) -> dict:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute('SELECT * FROM orders WHERE id = ?', (order_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def get_user_orders(user_id: int) -> list:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute('SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC', (user_id,))
        return [dict(row) for row in cursor.fetchall()]

def get_tickets(user_id: int = None) -> list:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        if user_id:
            cursor = conn.execute('SELECT * FROM tickets WHERE user_id = ? ORDER BY created_at DESC', (user_id,))
        else:
            cursor = conn.execute('SELECT * FROM tickets ORDER BY created_at DESC')
        return [dict(row) for row in cursor.fetchall()]

def create_ticket(user_id: int, subject: str, message: str) -> int:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            cursor = conn.execute(
                'INSERT INTO tickets (user_id, subject, message) VALUES (?, ?, ?)',
                (user_id, subject, message)
            )
            return cursor.lastrowid

def apply_promocode(code: str, user_id: int) -> int:
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            cursor = conn.execute('SELECT discount_percent FROM promocodes WHERE code = ? AND used_by IS NULL', (code,))
            row = cursor.fetchone()
            if not row:
                return 0
            discount = row[0]
            conn.execute('UPDATE promocodes SET used_by = ?, used_at = CURRENT_TIMESTAMP WHERE code = ?', (user_id, code))
            return discount

def add_referral_bonus_purchase(referrer_id: int):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            conn.execute(
                'UPDATE users SET referral_balance = referral_balance + ? WHERE user_id = ?',
                (REFERRAL_BONUS_PURCHASE, referrer_id)
            )

# ==================== FSM ====================
class ShopStates(StatesGroup):
    choosing_stars_amount = State()
    choosing_premium_months = State()
    entering_username = State()
    entering_promocode = State()
    entering_ticket = State()

# ==================== КЛАВИАТУРЫ (2 столбца) ====================
def main_menu_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐ Купить звёзды", callback_data="buy_stars"),
         InlineKeyboardButton(text="💎 Премиум", callback_data="buy_premium")],
        [InlineKeyboardButton(text="🎟 Промокод", callback_data="promocode"),
         InlineKeyboardButton(text="👥 Реферальная программа", callback_data="referral")],
        [InlineKeyboardButton(text="👤 Мой профиль", callback_data="profile"),
         InlineKeyboardButton(text="🏆 Топ покупателей", callback_data="top")],
        [InlineKeyboardButton(text="🛟 Поддержка", callback_data="support")]
    ])

def back_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")]
    ])

def stars_amount_keyboard():
    keyboard = []
    row = []
    for amount, price in STARS_PRICES.items():
        row.append(InlineKeyboardButton(text=f"{amount}⭐ {price}₽", callback_data=f"stars_{amount}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def premium_months_keyboard():
    keyboard = []
    row = []
    for months, price in PREMIUM_PRICES.items():
        row.append(InlineKeyboardButton(text=f"{months} мес {price}₽", callback_data=f"premium_{months}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def payment_methods_keyboard(order_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 CryptoBot", callback_data=f"pay_demo_{order_id}"),
         InlineKeyboardButton(text="📈 СБП", callback_data=f"pay_demo_{order_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")]
    ])

# ==================== ОБРАБОТЧИКИ ====================
@dp.message(Command("start"))
async def start_command(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    username = message.from_user.username
    args = message.text.split()
    ref_param = args[1] if len(args) > 1 else None

    referrer_id = None
    if ref_param and ref_param.startswith("ref"):
        try:
            referrer_id = int(ref_param[3:])
        except:
            pass

    create_user(user_id, username, referrer_id if referrer_id else None)

    menu_text = get_setting('menu_text') or "Добро пожаловать!\n\nЗдесь можно приобрести Премиум и Telegram звёзды без верификации КУС и дешевле чем в приложении."
    await message.answer(menu_text, reply_markup=main_menu_keyboard())

@dp.callback_query(lambda c: c.data == "back_to_menu")
async def back_to_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    menu_text = get_setting('menu_text') or "Добро пожаловать!"
    await callback.message.edit_text(menu_text, reply_markup=main_menu_keyboard())
    await callback.answer()

# ---------- ПОКУПКА ЗВЁЗД ----------
@dp.callback_query(lambda c: c.data == "buy_stars")
async def buy_stars(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "Отправьте юзернейм пользователя, которому будем дарить Звёзды\n\n1. Проверьте, что аккаунт существует.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Покупка себе", callback_data="buy_self_stars")],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")]
        ])
    )
    await state.set_state(ShopStates.entering_username)
    await callback.answer()

@dp.callback_query(lambda c: c.data == "buy_self_stars")
async def buy_self_stars(callback: CallbackQuery, state: FSMContext):
    await state.update_data(receiver_username=None)
    await callback.message.edit_text(
        "Укажите количество звёзд:",
        reply_markup=stars_amount_keyboard()
    )
    await state.set_state(ShopStates.choosing_stars_amount)
    await callback.answer()

@dp.message(ShopStates.entering_username)
async def process_username(message: Message, state: FSMContext):
    username = message.text.strip()
    if not username.startswith('@'):
        username = '@' + username
    await state.update_data(receiver_username=username)
    await message.answer(
        f"Получатель: {username}\nУкажите количество звёзд:",
        reply_markup=stars_amount_keyboard()
    )
    await state.set_state(ShopStates.choosing_stars_amount)

@dp.callback_query(ShopStates.choosing_stars_amount, lambda c: c.data.startswith("stars_"))
async def choose_stars_amount(callback: CallbackQuery, state: FSMContext):
    amount = int(callback.data.split("_")[1])
    price = STARS_PRICES.get(amount)
    if not price:
        await callback.answer("Неверное количество.")
        return
    data = await state.get_data()
    receiver_username = data.get('receiver_username')
    user_id = callback.from_user.id
    order_id = add_order(
        user_id=user_id,
        order_type='stars',
        receiver_id=0,
        amount=amount,
        price_rub=price
    )
    await state.update_data(order_id=order_id, amount=amount, price=price, receiver_username=receiver_username)
    await callback.message.edit_text(
        f"Номер заказа: {order_id}\n"
        f"Получатель: {receiver_username if receiver_username else 'себе'}\n"
        f"Количество звёзд: {amount}\n"
        f"Сумма к оплате: {price:.2f}₽\n\n"
        "Выберите способ оплаты:",
        reply_markup=payment_methods_keyboard(order_id)
    )
    await callback.answer()

# ---------- ПОКУПКА PREMIUM ----------
@dp.callback_query(lambda c: c.data == "buy_premium")
async def buy_premium(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "Отправьте юзернейм пользователя, которому будем дарить Премиум\n\n1. Проверьте, что аккаунт существует.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Покупка себе", callback_data="buy_self_premium")],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")]
        ])
    )
    await state.set_state(ShopStates.entering_username)
    await callback.answer()

@dp.callback_query(lambda c: c.data == "buy_self_premium")
async def buy_self_premium(callback: CallbackQuery, state: FSMContext):
    await state.update_data(receiver_username=None)
    await callback.message.edit_text(
        "Выберите кол-во месяцев:",
        reply_markup=premium_months_keyboard()
    )
    await state.set_state(ShopStates.choosing_premium_months)
    await callback.answer()

@dp.callback_query(ShopStates.choosing_premium_months, lambda c: c.data.startswith("premium_"))
async def choose_premium_months(callback: CallbackQuery, state: FSMContext):
    months = int(callback.data.split("_")[1])
    price = PREMIUM_PRICES.get(months)
    if not price:
        await callback.answer("Неверный срок.")
        return
    data = await state.get_data()
    receiver_username = data.get('receiver_username')
    user_id = callback.from_user.id
    order_id = add_order(
        user_id=user_id,
        order_type='premium',
        receiver_id=0,
        amount=months,
        price_rub=price
    )
    await state.update_data(order_id=order_id, months=months, price=price, receiver_username=receiver_username)
    await callback.message.edit_text(
        f"Номер заказа: {order_id}\n"
        f"Получатель: {receiver_username if receiver_username else 'себе'}\n"
        f"Подписка на: {months} мес.\n"
        f"Сумма к оплате: {price:.2f}₽\n\n"
        "Выберите способ оплаты:",
        reply_markup=payment_methods_keyboard(order_id)
    )
    await callback.answer()

# ---------- ОПЛАТА (ДЕМО) ----------
@dp.callback_query(lambda c: c.data.startswith("pay_demo_"))
async def pay_demo(callback: CallbackQuery, state: FSMContext):
    order_id = int(callback.data.split("_")[2])
    order = get_order(order_id)
    if not order:
        await callback.answer("Заказ не найден.")
        return
    if order['status'] == 'paid':
        await callback.answer("Этот заказ уже оплачен.")
        return

    await deliver_order(order_id)
    await callback.answer("✅ Оплата прошла успешно! Товар зачислен.", show_alert=True)
    await back_to_menu(callback)

async def deliver_order(order_id: int):
    order = get_order(order_id)
    if not order or order['status'] == 'paid':
        return
    update_order_status(order_id, 'paid')
    if order['order_type'] == 'stars':
        with closing(sqlite3.connect(DB_PATH)) as conn:
            with conn:
                conn.execute('UPDATE users SET total_stars_purchased = total_stars_purchased + ? WHERE user_id = ?',
                             (order['amount'], order['receiver_id'] if order['receiver_id'] else order['user_id']))
                referrer = conn.execute('SELECT referrer_id FROM users WHERE user_id = ?', (order['user_id'],)).fetchone()
                if referrer:
                    add_referral_bonus_purchase(referrer[0])
    elif order['order_type'] == 'premium':
        pass

# ---------- ПРОМОКОД ----------
@dp.callback_query(lambda c: c.data == "promocode")
async def promocode_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "Введите промокод\n\nЕсли у вас есть промокод — введите его ниже для получения скидки на следующую покупку.\n\nПромокоды не суммируются.",
        reply_markup=back_keyboard()
    )
    await state.set_state(ShopStates.entering_promocode)
    await callback.answer()

@dp.message(ShopStates.entering_promocode)
async def process_promocode(message: Message, state: FSMContext):
    code = message.text.strip()
    discount = apply_promocode(code, message.from_user.id)
    if discount:
        await message.answer(f"✅ Промокод активирован! Скидка {discount}% на следующую покупку.")
    else:
        await message.answer("❌ Неверный или уже использованный промокод.")
    await state.clear()

# ---------- РЕФЕРАЛКА ----------
@dp.callback_query(lambda c: c.data == "referral")
async def referral_menu(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = get_user(user_id)
    if not user:
        await callback.answer("Сначала зарегистрируйтесь через /start")
        return
    link = await get_referral_link(user_id)
    count = get_referral_count(user_id)
    balance = user['referral_balance']
    text = get_setting('referral_text').format(link=link, count=count, balance=balance)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Поделиться ссылкой", url=f"https://t.me/share/url?url={link}"),
         InlineKeyboardButton(text="💸 Вывод звёзд", callback_data="withdraw_referral")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()

@dp.callback_query(lambda c: c.data == "withdraw_referral")
async def withdraw_referral(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = get_user(user_id)
    if user['referral_balance'] <= 0:
        await callback.answer("У вас нет звёзд для вывода.", show_alert=True)
        return
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            conn.execute('UPDATE users SET referral_balance = 0 WHERE user_id = ?', (user_id,))
    await callback.answer("✅ Запрос на вывод принят. Звёзды будут зачислены в ближайшее время.", show_alert=True)
    await referral_menu(callback)

# ---------- ПРОФИЛЬ ----------
@dp.callback_query(lambda c: c.data == "profile")
async def profile_menu(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = get_user(user_id)
    if not user:
        await callback.answer("Сначала зарегистрируйтесь через /start")
        return
    text = get_setting('profile_text').format(
        user_id=user_id,
        balance=user['referral_balance'],
        total=user['total_stars_purchased']
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 Правила", callback_data="rules"),
         InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()

@dp.callback_query(lambda c: c.data == "rules")
async def show_rules(callback: CallbackQuery):
    rules = get_setting('rules_text') or "Правила сервиса"
    await callback.message.answer(rules, reply_markup=back_keyboard())
    await callback.answer()

# ---------- ТОП ----------
@dp.callback_query(lambda c: c.data == "top")
async def top_buyers(callback: CallbackQuery):
    top = get_top_buyers(10)
    if not top:
        text = "Пока нет покупателей."
    else:
        lines = []
        for username, total in top:
            lines.append(f"@{username or 'anon'} — {total}⭐")
        text = get_setting('top_text').format(top="\n".join(lines))
    await callback.message.edit_text(text, reply_markup=back_keyboard())
    await callback.answer()

# ---------- ПОДДЕРЖКА ----------
@dp.callback_query(lambda c: c.data == "support")
async def support_menu(callback: CallbackQuery):
    user_id = callback.from_user.id
    tickets = get_tickets(user_id)
    open_tickets = [t for t in tickets if t['status'] == 'open']
    text = get_setting('support_text').format(tickets=len(open_tickets))
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📝 Создать тикет", callback_data="create_ticket"),
         InlineKeyboardButton(text="📋 Мои тикеты", callback_data="my_tickets")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_menu")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()

@dp.callback_query(lambda c: c.data == "create_ticket")
async def create_ticket_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Опишите вашу проблему или вопрос. Напишите текст сообщения.",
        reply_markup=back_keyboard()
    )
    await state.set_state(ShopStates.entering_ticket)
    await callback.answer()

@dp.message(ShopStates.entering_ticket)
async def process_ticket(message: Message, state: FSMContext):
    ticket_id = create_ticket(message.from_user.id, "Обращение", message.text)
    await message.answer(f"✅ Тикет #{ticket_id} создан. Мы ответим вам в ближайшее время.")
    await state.clear()

@dp.callback_query(lambda c: c.data == "my_tickets")
async def my_tickets(callback: CallbackQuery):
    user_id = callback.from_user.id
    tickets = get_tickets(user_id)
    if not tickets:
        await callback.message.answer("У вас нет тикетов.", reply_markup=back_keyboard())
        return
    text = "Ваши тикеты:\n"
    for t in tickets:
        status = "🟢 открыт" if t['status'] == 'open' else "🔴 закрыт"
        text += f"#{t['id']} — {t['subject']} ({status})\n"
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data="support")]
    ])
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()

# ---------- ВЕБ-СЕРВЕР (health check) ----------
async def health_check(request):
    return web.Response(text="OK")

async def start_web_server():
    app = web.Application()
    app.router.add_get('/health', health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, WEB_HOST, WEB_PORT)
    await site.start()
    logging.info(f"✅ Веб-сервер запущен на порту {WEB_PORT}")

# ==================== ЗАПУСК ====================
async def main():
    try:
        logging.info("🔄 Инициализация базы данных...")
        init_db()
        logging.info("🔄 Запуск веб-сервера...")
        asyncio.create_task(start_web_server())
        logging.info("🤖 Бот запущен и готов к работе!")
        await dp.start_polling(bot)
    except Exception as e:
        logging.error(f"❌ Ошибка при запуске бота: {e}")
        logging.error(traceback.format_exc())
        raise

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        logging.error(f"❌ Критическая ошибка: {e}")
        logging.error(traceback.format_exc())
        sys.exit(1)
