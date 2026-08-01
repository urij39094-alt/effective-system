import asyncio
import json
import logging
import requests
import random
import uuid
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, LabeledPrice
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes, PreCheckoutQueryHandler
from telegram.error import TelegramError

# ==================== НАСТРОЙКА ЛОГИРОВАНИЯ ====================
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==================== КОНФИГУРАЦИЯ ====================
# ВАШИ ДАННЫЕ (замените при необходимости)
TELEGRAM_TOKEN = "8831108095:AAHggP-ctbO3G4iQ7G_ewecFPzBtZFG6yX0"
OPENROUTER_API_KEY = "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"

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"

BOT_NAME = "Stalkow AI"
SUPPORT_USERNAME = "@stalkow"
CHANNEL_USERNAME = "@stalkowAiinfo"
CHANNEL_ID = "@stalkowAiinfo"

# Тарифы
FREE_REQUESTS_PER_DAY = 10
PREMIUM_REQUESTS_PER_DAY = 20

# Цены в Telegram Stars
PRICE_1_MONTH = 5
PRICE_2_MONTHS = 9
PRICE_3_MONTHS = 12
PRICE_YEAR = 40

# Скидки
DISCOUNT_1_MONTH = 3
DISCOUNT_2_MONTHS = 6
DISCOUNT_3_MONTHS = 8
DISCOUNT_YEAR = 25
DISCOUNT_ACTIVE = False

# Реферальная система
REFERRALS_FOR_MONTH = 5
REFERRALS_FOR_YEAR = 40

# Сообщения бота
MESSAGES = [
    "💭 *Stalkow ждёт тебя, пока ты ответишь!*\nНе заставляй меня скучать... 🥺",
    "🌟 *Stalkow скучно без тебя!*\nВозвращайся скорее, я тут один... 💫",
    "🎭 *Эй, ты где?*\nStalkow уже заждался твоего сообщения! ✨",
    "💎 *Тук-тук!*\nЭто Stalkow! Может поболтаем? 🚀",
    "🌙 *Даже звёзды спрашивают о тебе...*\nStalkow тоже хочет знать, как ты! 💫",
    "🎪 *Я тут приготовил кое-что интересное!*\nStalkow всегда рад тебе! 🌟",
    "💫 *Знаешь что?*\nStalkow ценит каждый момент с тобой! ✨",
    "🦋 *Тишина...*\nНарушь её! Stalkow ждёт твоего сообщения! 💭"
]

# ==================== КЛАСС БОТА ====================
class StalkowAI:
    def __init__(self):
        self.conversations = {}
        self.user_settings = {}
        self.user_requests = {}
        self.premium_users = {}
        self.last_message_time = {}
        self.referral_codes = {}
        self.referrals = {}
        self.referral_counts = {}
        
    def generate_referral_code(self, user_id: int) -> str:
        if user_id not in self.referral_codes:
            code = f"STALKOW_{user_id}_{uuid.uuid4().hex[:6].upper()}"
            self.referral_codes[user_id] = code
        return self.referral_codes[user_id]
    
    def add_referral(self, referrer_id: int, new_user_id: int):
        if referrer_id not in self.referrals:
            self.referrals[referrer_id] = []
        if new_user_id not in self.referrals[referrer_id]:
            self.referrals[referrer_id].append(new_user_id)
            if referrer_id not in self.referral_counts:
                self.referral_counts[referrer_id] = 0
            self.referral_counts[referrer_id] += 1
            count = self.referral_counts[referrer_id]
            if count >= REFERRALS_FOR_YEAR:
                self.add_premium(referrer_id, months=12)
                return "year"
            elif count >= REFERRALS_FOR_MONTH:
                self.add_premium(referrer_id, months=1)
                return "month"
        return None
    
    def get_referral_count(self, user_id: int) -> int:
        return self.referral_counts.get(user_id, 0)
    
    def get_conversation(self, user_id: int):
        if user_id not in self.conversations:
            self.conversations[user_id] = [
                {"role": "system", "content": "Ты Stalkow AI - дружелюбный и полезный ассистент. Отвечай на русском языке."}
            ]
        return self.conversations[user_id]
    
    def clear_conversation(self, user_id: int):
        if user_id in self.conversations:
            self.conversations[user_id] = [
                {"role": "system", "content": "Ты Stalkow AI - дружелюбный и полезный ассистент. Отвечай на русском языке."}
            ]
    
    def get_user_settings(self, user_id: int):
        if user_id not in self.user_settings:
            self.user_settings[user_id] = {
                "reasoning_enabled": False,
                "notifications_enabled": True
            }
        return self.user_settings[user_id]
    
    def toggle_reasoning(self, user_id: int):
        settings = self.get_user_settings(user_id)
        settings["reasoning_enabled"] = not settings["reasoning_enabled"]
        return settings["reasoning_enabled"]
    
    def toggle_notifications(self, user_id: int):
        settings = self.get_user_settings(user_id)
        settings["notifications_enabled"] = not settings["notifications_enabled"]
        return settings["notifications_enabled"]
    
    def is_premium(self, user_id: int):
        if user_id in self.premium_users:
            expiry = self.premium_users[user_id]
            if datetime.now() < expiry:
                return True
            else:
                del self.premium_users[user_id]
        return False
    
    def add_premium(self, user_id: int, months: int = 1):
        if self.is_premium(user_id):
            current_expiry = self.premium_users[user_id]
            new_expiry = current_expiry + timedelta(days=30 * months)
        else:
            new_expiry = datetime.now() + timedelta(days=30 * months)
        self.premium_users[user_id] = new_expiry
        return new_expiry
    
    def get_remaining_requests(self, user_id: int):
        today = datetime.now().date()
        if user_id not in self.user_requests:
            self.user_requests[user_id] = {"date": today, "count": 0}
        user_data = self.user_requests[user_id]
        if user_data["date"] != today:
            user_data["date"] = today
            user_data["count"] = 0
        max_requests = PREMIUM_REQUESTS_PER_DAY if self.is_premium(user_id) else FREE_REQUESTS_PER_DAY
        remaining = max_requests - user_data["count"]
        return max(0, remaining)
    
    def increment_request(self, user_id: int):
        today = datetime.now().date()
        if user_id not in self.user_requests:
            self.user_requests[user_id] = {"date": today, "count": 0}
        user_data = self.user_requests[user_id]
        if user_data["date"] != today:
            user_data["date"] = today
            user_data["count"] = 0
        user_data["count"] += 1
    
    def update_last_message(self, user_id: int):
        self.last_message_time[user_id] = datetime.now()
    
    async def call_openrouter(self, messages, reasoning_enabled=False):
        headers = {
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {"model": MODEL, "messages": messages}
        if reasoning_enabled:
            payload["reasoning"] = {"enabled": True}
        try:
            response = await asyncio.to_thread(
                requests.post, url=OPENROUTER_URL, headers=headers,
                data=json.dumps(payload), timeout=60
            )
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"API Error: {response.status_code} - {response.text}")
                return None
        except Exception as e:
            logger.error(f"Request error: {e}")
            return None

# ==================== КЛАВИАТУРЫ ====================
def get_main_keyboard(user_id: int, stalkow_bot: StalkowAI):
    settings = stalkow_bot.get_user_settings(user_id)
    is_premium = stalkow_bot.is_premium(user_id)
    remaining = stalkow_bot.get_remaining_requests(user_id)
    ref_count = stalkow_bot.get_referral_count(user_id)
    
    premium_status = "💎 Премиум" if is_premium else "⭐ Купить Premium"
    reasoning_status = "🧠 Размышления: ВКЛ" if settings["reasoning_enabled"] else "🧠 Размышления: ВЫКЛ"
    notif_status = "🔔 Уведомления: ВКЛ" if settings["notifications_enabled"] else "🔕 Уведомления: ВЫКЛ"
    
    keyboard = [
        [KeyboardButton(reasoning_status)],
        [KeyboardButton(f"📊 Лимиты: {remaining}"), KeyboardButton(premium_status)],
        [KeyboardButton(notif_status), KeyboardButton(f"👥 Рефералы: {ref_count}")],
        [KeyboardButton("👤 Поддержка"), KeyboardButton("ℹ️ Помощь")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_premium_keyboard():
    if DISCOUNT_ACTIVE:
        keyboard = [
            [InlineKeyboardButton(f"🔥 1 месяц - {DISCOUNT_1_MONTH} ⭐ (СКИДКА!)", callback_data="buy_1_month")],
            [InlineKeyboardButton(f"🔥 2 месяца - {DISCOUNT_2_MONTHS} ⭐ (СКИДКА!)", callback_data="buy_2_months")],
            [InlineKeyboardButton(f"🔥 3 месяца - {DISCOUNT_3_MONTHS} ⭐ (СКИДКА!)", callback_data="buy_3_months")],
            [InlineKeyboardButton(f"🔥 Год - {DISCOUNT_YEAR} ⭐ (СКИДКА!)", callback_data="buy_year")],
            [InlineKeyboardButton("❌ Отмена", callback_data="cancel_buy")]
        ]
    else:
        keyboard = [
            [InlineKeyboardButton(f"💎 1 месяц - {PRICE_1_MONTH} ⭐", callback_data="buy_1_month")],
            [InlineKeyboardButton(f"💎 2 месяца - {PRICE_2_MONTHS} ⭐", callback_data="buy_2_months")],
            [InlineKeyboardButton(f"💎 3 месяца - {PRICE_3_MONTHS} ⭐", callback_data="buy_3_months")],
            [InlineKeyboardButton(f"💎 Год - {PRICE_YEAR} ⭐", callback_data="buy_year")],
            [InlineKeyboardButton("❌ Отмена", callback_data="cancel_buy")]
        ]
    return InlineKeyboardMarkup(keyboard)

def get_referral_keyboard(user_id: int, stalkow_bot: StalkowAI):
    keyboard = [
        [InlineKeyboardButton("📋 Мой реферальный код", callback_data="show_ref_code")],
        [InlineKeyboardButton("📊 Статистика рефералов", callback_data="ref_stats")],
        [InlineKeyboardButton("🎁 Награды за рефералов", callback_data="ref_rewards")]
    ]
    return InlineKeyboardMarkup(keyboard)

# ==================== ПРОВЕРКА ПОДПИСКИ ====================
async def check_subscription(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        member = await context.bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except TelegramError:
        return False

# ==================== СИСТЕМА УВЕДОМЛЕНИЙ ====================
async def send_random_message(context: ContextTypes.DEFAULT_TYPE):
    stalkow_bot = context.bot_data['stalkow_bot']
    
    for user_id in list(stalkow_bot.last_message_time.keys()):
        settings = stalkow_bot.get_user_settings(user_id)
        
        if not settings["notifications_enabled"]:
            continue
        
        last_time = stalkow_bot.last_message_time.get(user_id)
        if last_time:
            time_diff = datetime.now() - last_time
            if timedelta(hours=1) < time_diff < timedelta(hours=3):
                try:
                    message = random.choice(MESSAGES)
                    await context.bot.send_message(
                        chat_id=user_id,
                        text=message,
                        parse_mode='Markdown'
                    )
                except:
                    pass

async def send_discount_notification(context: ContextTypes.DEFAULT_TYPE):
    global DISCOUNT_ACTIVE
    
    if random.random() < 0.3:
        DISCOUNT_ACTIVE = not DISCOUNT_ACTIVE
        
        stalkow_bot = context.bot_data['stalkow_bot']
        
        if DISCOUNT_ACTIVE:
            message = (
                "🎉 *ГОРЯЧАЯ СКИДКА!*\n\n"
                f"🔥 1 месяц: {DISCOUNT_1_MONTH} ⭐ (вместо {PRICE_1_MONTH})\n"
                f"🔥 2 месяца: {DISCOUNT_2_MONTHS} ⭐ (вместо {PRICE_2_MONTHS})\n"
                f"🔥 3 месяца: {DISCOUNT_3_MONTHS} ⭐ (вместо {PRICE_3_MONTHS})\n"
                f"🔥 Год: {DISCOUNT_YEAR} ⭐ (вместо {PRICE_YEAR})\n\n"
                f"Экономия до 40%! Успей купить! 💫"
            )
        else:
            message = "💫 Скидки закончились, но не расстраивайся! Скоро будут новые!"
        
        for user_id in list(stalkow_bot.last_message_time.keys()):
            try:
                await context.bot.send_message(
                    chat_id=user_id,
                    text=message,
                    parse_mode='Markdown'
                )
            except:
                pass

# ==================== ОБРАБОТЧИКИ КОМАНД ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    # Проверка реферального кода
    if context.args and len(context.args) > 0:
        ref_code = context.args[0]
        stalkow_bot = context.bot_data['stalkow_bot']
        
        for referrer_id, code in stalkow_bot.referral_codes.items():
            if code == ref_code and referrer_id != user_id:
                result = stalkow_bot.add_referral(referrer_id, user_id)
                if result:
                    try:
                        await context.bot.send_message(
                            chat_id=referrer_id,
                            text=f"🎉 *Новый реферал!*\n\n"
                            f"Пользователь перешел по вашей ссылке!\n"
                            f"{'🌟 Вы получили Premium на месяц!' if result == 'month' else '🌟 Вы получили Premium на год!'}\n"
                            f"Всего рефералов: {stalkow_bot.get_referral_count(referrer_id)}",
                            parse_mode='Markdown'
                        )
                    except:
                        pass
                break
    
    # Проверка подписки
    if not await check_subscription(user_id, context):
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📢 Подписаться на канал", url=f"https://t.me/{CHANNEL_USERNAME.replace('@', '')}")],
            [InlineKeyboardButton("✅ Я подписался", callback_data="check_subscription")]
        ])
        
        await update.message.reply_text(
            f"🌟 *Добро пожаловать в {BOT_NAME}!*\n\n"
            f"🔒 Для начала работы подпишитесь на наш канал:\n"
            f"{CHANNEL_USERNAME}\n\n"
            f"После подписки нажмите кнопку ниже 👇",
            parse_mode='Markdown',
            reply_markup=keyboard
        )
        return
    
    stalkow_bot = context.bot_data['stalkow_bot']
    stalkow_bot.update_last_message(user_id)
    
    is_premium = stalkow_bot.is_premium(user_id)
    remaining = stalkow_bot.get_remaining_requests(user_id)
    settings = stalkow_bot.get_user_settings(user_id)
    ref_count = stalkow_bot.get_referral_count(user_id)
    
    welcome_message = (
        f"✨ *Добро пожаловать в {BOT_NAME}!*\n\n"
        f"🎭 *Тариф:* {'💎 Премиум' if is_premium else '🆓 Бесплатный'}\n"
        f"📝 *Запросов:* {remaining}\n"
        f"🧠 *Размышления:* {'ВКЛ' if settings['reasoning_enabled'] else 'ВЫКЛ'}\n"
        f"🔔 *Уведомления:* {'ВКЛ' if settings['notifications_enabled'] else 'ВЫКЛ'}\n"
        f"👥 *Рефералы:* {ref_count}\n\n"
        f"💫 Бесплатно: {FREE_REQUESTS_PER_DAY} запросов/день\n"
        f"💎 Premium: {PREMIUM_REQUESTS_PER_DAY} запросов/день\n\n"
        f"🤖 *Работаю на NVIDIA Nemotron (бесплатно)*"
    )
    
    if DISCOUNT_ACTIVE:
        welcome_message += f"\n\n🔥 *СКИДКИ АКТИВНЫ!*\nМесяц: {DISCOUNT_1_MONTH}⭐ | Год: {DISCOUNT_YEAR}⭐"
    
    await update.message.reply_text(
        welcome_message,
        parse_mode='Markdown',
        reply_markup=get_main_keyboard(user_id, stalkow_bot)
    )

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    stalkow_bot = context.bot_data['stalkow_bot']
    
    if query.data == "check_subscription":
        if await check_subscription(user_id, context):
            await query.message.delete()
            stalkow_bot.update_last_message(user_id)
            
            await context.bot.send_message(
                chat_id=user_id,
                text=f"✅ *Подписка подтверждена!*\n\n"
                f"✨ Добро пожаловать в {BOT_NAME}!\n"
                f"Используйте кнопки для управления ботом.",
                parse_mode='Markdown',
                reply_markup=get_main_keyboard(user_id, stalkow_bot)
            )
        else:
            await query.answer("❌ Вы ещё не подписались на канал!", show_alert=True)
    
    elif query.data == "show_ref_code":
        ref_code = stalkow_bot.generate_referral_code(user_id)
        ref_link = f"https://t.me/{context.bot.username}?start={ref_code}"
        
        await query.message.reply_text(
            f"👥 *Реферальная система*\n\n"
            f"📋 *Ваш код:* `{ref_code}`\n\n"
            f"🔗 *Ваша ссылка:*\n`{ref_link}`\n\n"
            f"📊 *Приглашено:* {stalkow_bot.get_referral_count(user_id)}\n\n"
            f"🎁 *Награды:*\n"
            f"• {REFERRALS_FOR_MONTH} рефералов = Premium на месяц\n"
            f"• {REFERRALS_FOR_YEAR} рефералов = Premium на год\n\n"
            f"💡 Отправьте ссылку друзьям!",
            parse_mode='Markdown'
        )
    
    elif query.data == "ref_stats":
        ref_count = stalkow_bot.get_referral_count(user_id)
        next_reward = REFERRALS_FOR_MONTH - ref_count if ref_count < REFERRALS_FOR_MONTH else REFERRALS_FOR_YEAR - ref_count
        
        await query.message.reply_text(
            f"📊 *Статистика рефералов*\n\n"
            f"👥 *Приглашено:* {ref_count}\n"
            f"🎯 *До награды:* {max(0, next_reward)}\n\n"
            f"🎁 *Ближайшая награда:*\n"
            f"{'Premium на месяц' if ref_count < REFERRALS_FOR_MONTH else 'Premium на год'}\n\n"
            f"💪 Продолжайте приглашать!",
            parse_mode='Markdown'
        )
    
    elif query.data == "ref_rewards":
        await query.message.reply_text(
            f"🎁 *Награды за рефералов*\n\n"
            f"🥉 *{REFERRALS_FOR_MONTH} рефералов:*\n"
            f"Premium на 1 месяц!\n\n"
            f"🥇 *{REFERRALS_FOR_YEAR} рефералов:*\n"
            f"Premium на 1 год!\n\n"
            f"💡 Приглашайте друзей и получайте Premium бесплатно!",
            parse_mode='Markdown'
        )
    
    elif query.data in ["buy_1_month", "buy_2_months", "buy_3_months", "buy_year"]:
        prices = {
            "buy_1_month": (DISCOUNT_1_MONTH if DISCOUNT_ACTIVE else PRICE_1_MONTH, 1, "1 месяц"),
            "buy_2_months": (DISCOUNT_2_MONTHS if DISCOUNT_ACTIVE else PRICE_2_MONTHS, 2, "2 месяца"),
            "buy_3_months": (DISCOUNT_3_MONTHS if DISCOUNT_ACTIVE else PRICE_3_MONTHS, 3, "3 месяца"),
            "buy_year": (DISCOUNT_YEAR if DISCOUNT_ACTIVE else PRICE_YEAR, 12, "Год")
        }
        price, months, name = prices[query.data]
        
        await context.bot.send_invoice(
            chat_id=update.effective_chat.id,
            title=f"Stalkow AI Premium - {name}",
            description=f"Премиум на {name}\n{PREMIUM_REQUESTS_PER_DAY} запросов/день\nNVIDIA Nemotron AI",
            payload=f"premium_{months}_months",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(f"Premium {name}{' (СКИДКА)' if DISCOUNT_ACTIVE else ''}", price)]
        )
    
    elif query.data == "cancel_buy":
        await query.message.edit_text("💫 Будем ждать тебя снова!")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_message = update.message.text
    
    # Проверка подписки
    if not await check_subscription(user_id, context):
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📢 Подписаться на канал", url=f"https://t.me/{CHANNEL_USERNAME.replace('@', '')}")],
            [InlineKeyboardButton("✅ Я подписался", callback_data="check_subscription")]
        ])
        
        await update.message.reply_text(
            f"🔒 *Доступ ограничен*\n\n"
            f"Подпишитесь на {CHANNEL_USERNAME} чтобы использовать бота!\n"
            f"После подписки нажмите кнопку ниже 👇",
            parse_mode='Markdown',
            reply_markup=keyboard
        )
        return
    
    stalkow_bot = context.bot_data['stalkow_bot']
    stalkow_bot.update_last_message(user_id)
    settings = stalkow_bot.get_user_settings(user_id)
    
    # Обработка кнопок клавиатуры
    if user_message.startswith("🧠 Размышления:"):
        is_enabled = stalkow_bot.toggle_reasoning(user_id)
        status = "ВКЛ" if is_enabled else "ВЫКЛ"
        await update.message.reply_text(
            f"🧠 *Размышления {status}!*\n\n"
            f"{'🌟 Бот будет показывать процесс размышлений.' if is_enabled else '💫 Бот отвечает без размышлений.'}",
            parse_mode='Markdown',
            reply_markup=get_main_keyboard(user_id, stalkow_bot)
        )
        return
    
    elif user_message.startswith("📊 Лимиты:"):
        remaining = stalkow_bot.get_remaining_requests(user_id)
        is_premium = stalkow_bot.is_premium(user_id)
        max_requests = PREMIUM_REQUESTS_PER_DAY if is_premium else FREE_REQUESTS_PER_DAY
        
        await update.message.reply_text(
            f"📊 *Статистика запросов*\n\n"
            f"💎 *Тариф:* {'Премиум' if is_premium else 'Бесплатный'}\n"
            f"📝 *Использовано:* {max_requests - remaining}/{max_requests}\n"
            f"✅ *Осталось:* {remaining}\n\n"
            f"_Сброс каждый день в 00:00_",
            parse_mode='Markdown',
            reply_markup=get_main_keyboard(user_id, stalkow_bot)
        )
        return
    
    elif "Купить Premium" in user_message:
        await update.message.reply_text(
            f"💎 *Premium доступ*\n\n"
            f"Выберите тариф:\n\n"
            f"{'🔥 СКИДКИ АКТИВНЫ! 🔥' if DISCOUNT_ACTIVE else '💫 Стандартные цены'}\n\n"
            f"📅 1 месяц: {DISCOUNT_1_MONTH if DISCOUNT_ACTIVE else PRICE_1_MONTH} ⭐\n"
            f"📅 2 месяца: {DISCOUNT_2_MONTHS if DISCOUNT_ACTIVE else PRICE_2_MONTHS} ⭐\n"
            f"📅 3 месяца: {DISCOUNT_3_MONTHS if DISCOUNT_ACTIVE else PRICE_3_MONTHS} ⭐\n"
            f"📅 Год: {DISCOUNT_YEAR if DISCOUNT_ACTIVE else PRICE_YEAR} ⭐\n\n"
            f"✨ *Преимущества Premium:*\n"
            f"• {PREMIUM_REQUESTS_PER_DAY} запросов/день\n"
            f"• NVIDIA Nemotron AI с размышлениями\n"
            f"• Приоритетная поддержка",
            parse_mode='Markdown',
            reply_markup=get_premium_keyboard()
        )
        return
    
    elif user_message == "💎 Премиум":
        is_premium = stalkow_bot.is_premium(user_id)
        if is_premium:
            expiry = stalkow_bot.premium_users[user_id]
            days_left = (expiry - datetime.now()).days
            await update.message.reply_text(
                f"💎 *Премиум активен!*\n\n"
                f"📅 *Дней осталось:* {days_left}\n"
                f"📝 *Лимит:* {PREMIUM_REQUESTS_PER_DAY} запросов/день\n"
                f"🧠 *Размышления:* Доступны\n\n"
                f"🌟 Спасибо за поддержку! Ты лучший! 🎉",
                parse_mode='Markdown',
                reply_markup=get_main_keyboard(user_id, stalkow_bot)
            )
        else:
            await update.message.reply_text(
                f"💎 *Premium доступ*\n\n"
                f"Выберите тариф:",
                parse_mode='Markdown',
                reply_markup=get_premium_keyboard()
            )
        return
    
    elif user_message.startswith("🔔 Уведомления:") or user_message.startswith("🔕 Уведомления:"):
        if settings["notifications_enabled"]:
            stalkow_bot.toggle_notifications(user_id)
            await update.message.reply_text(
                f"🔕 *Уведомления отключены!*\n\n"
                f"Бот больше не будет присылать случайные сообщения.\n"
                f"Но оповещения о скидках останутся! 💫\n\n"
                f"Нажмите кнопку снова чтобы включить.",
                parse_mode='Markdown',
                reply_markup=get_main_keyboard(user_id, stalkow_bot)
            )
        else:
            stalkow_bot.toggle_notifications(user_id)
            await update.message.reply_text(
                f"🔔 *Уведомления включены!*\n\n"
                f"Бот снова будет присылать сообщения! ✨",
                parse_mode='Markdown',
                reply_markup=get_main_keyboard(user_id, stalkow_bot)
            )
        return
    
    elif user_message.startswith("👥 Рефералы:"):
        ref_code = stalkow_bot.generate_referral_code(user_id)
        ref_count = stalkow_bot.get_referral_count(user_id)
        ref_link = f"https://t.me/{context.bot.username}?start={ref_code}"
        
        await update.message.reply_text(
            f"👥 *Реферальная система*\n\n"
            f"📋 *Ваш код:* `{ref_code}`\n\n"
            f"🔗 *Ссылка для приглашения:*\n`{ref_link}`\n\n"
            f"📊 *Приглашено:* {ref_count}\n\n"
            f"🎁 *Награды:*\n"
            f"• {REFERRALS_FOR_MONTH} рефералов = Premium на месяц\n"
            f"• {REFERRALS_FOR_YEAR} рефералов = Premium на год\n\n"
            f"💡 Отправьте ссылку друзьям!",
            parse_mode='Markdown',
            reply_markup=get_referral_keyboard(user_id, stalkow_bot)
        )
        return
    
    elif user_message == "👤 Поддержка":
        await update.message.reply_text(
            f"👤 *Поддержка {BOT_NAME}*\n\n"
            f"📢 Канал: {CHANNEL_USERNAME}\n"
            f"💬 Поддержка: {SUPPORT_USERNAME}\n\n"
            f"💡 *Частые вопросы:*\n"
            f"• Как купить Premium?\n"
            f"• Как работают рефералы?\n"
            f"• Как отключить уведомления?\n\n"
            f"⏰ Время ответа: до 24 часов",
            parse_mode='Markdown',
            reply_markup=get_main_keyboard(user_id, stalkow_bot)
        )
        return
    
    elif user_message == "ℹ️ Помощь":
        await update.message.reply_text(
            f"ℹ️ *Помощь {BOT_NAME}*\n\n"
            f"🤖 *AI: NVIDIA Nemotron (бесплатный)*\n\n"
            f"🆓 *Бесплатный тариф:*\n"
            f"• {FREE_REQUESTS_PER_DAY} запросов/день\n"
            f"• Базовые ответы\n"
            f"• Размышления\n\n"
            f"💎 *Премиум тариф:*\n"
            f"• {PREMIUM_REQUESTS_PER_DAY} запросов/день\n"
            f"• Расширенные возможности\n"
            f"• Приоритет\n\n"
            f"💳 *Цены:*\n"
            f"• 1 месяц: {PRICE_1_MONTH} ⭐\n"
            f"• 2 месяца: {PRICE_2_MONTHS} ⭐\n"
            f"• 3 месяца: {PRICE_3_MONTHS} ⭐\n"
            f"• Год: {PRICE_YEAR} ⭐\n\n"
            f"👥 *Рефералы:*\n"
            f"• {REFERRALS_FOR_MONTH} друзей = месяц Premium\n"
            f"• {REFERRALS_FOR_YEAR} друзей = год Premium\n\n"
            f"🔥 *Скидки появляются случайно!*",
            parse_mode='Markdown',
            reply_markup=get_main_keyboard(user_id, stalkow_bot)
        )
        return
    
    # Проверка лимита запросов
    remaining = stalkow_bot.get_remaining_requests(user_id)
    if remaining <= 0:
        await update.message.reply_text(
            f"⚠️ *Лимит исчерпан!*\n\n"
            f"Вы использовали все запросы на сегодня.\n\n"
            f"💎 *Premium:* {PREMIUM_REQUESTS_PER_DAY} запросов/день\n"
            f"💳 Купите Premium для продолжения!\n\n"
            f"🔄 Лимит обновится завтра в 00:00",
            parse_mode='Markdown',
            reply_markup=get_main_keyboard(user_id, stalkow_bot)
        )
        return
    
    # Обработка запроса к AI
    conversation = stalkow_bot.get_conversation(user_id)
    conversation.append({"role": "user", "content": user_message})
    stalkow_bot.increment_request(user_id)
    
    await update.message.chat.send_action(action="typing")
    
    try:
        response_data = await stalkow_bot.call_openrouter(
            conversation,
            reasoning_enabled=settings['reasoning_enabled']
        )
        
        if response_data and 'choices' in response_data:
            message = response_data['choices'][0]['message']
            content = message.get('content', '')
            reasoning_details = message.get('reasoning_details', None)
            
            conversation.append({
                "role": "assistant",
                "content": content,
                "reasoning_details": reasoning_details
            })
            
            if settings['reasoning_enabled'] and reasoning_details:
                reasoning_text = reasoning_details[:800] if len(reasoning_details) > 800 else reasoning_details
                response_text = f"💭 *Размышления NVIDIA:*\n||{reasoning_text}||\n\n📝 *Ответ:*\n{content}"
            else:
                response_text = f"✨ *{BOT_NAME}:*\n{content}"
            
            new_remaining = stalkow_bot.get_remaining_requests(user_id)
            response_text += f"\n\n📝 _Осталось запросов: {new_remaining}_"
            
            if DISCOUNT_ACTIVE:
                response_text += f"\n🔥 _Действуют скидки на Premium!_"
            
            keyboard = get_main_keyboard(user_id, stalkow_bot)
            
            if len(response_text) > 4000:
                parts = [response_text[i:i+4000] for i in range(0, len(response_text), 4000)]
                for i, part in enumerate(parts):
                    if i == len(parts) - 1:
                        await update.message.reply_text(part, parse_mode='Markdown', reply_markup=keyboard)
                    else:
                        await update.message.reply_text(part, parse_mode='Markdown')
            else:
                await update.message.reply_text(response_text, parse_mode='Markdown', reply_markup=keyboard)
        else:
            await update.message.reply_text(
                "❌ *Ошибка получения ответа*\nПопробуйте еще раз.",
                parse_mode='Markdown',
                reply_markup=get_main_keyboard(user_id, stalkow_bot)
            )
            conversation.pop()
    except Exception as e:
        logger.error(f"Error: {e}")
        await update.message.reply_text(
            "❌ *Произошла ошибка*\nПопробуйте позже.",
            parse_mode='Markdown',
            reply_markup=get_main_keyboard(user_id, stalkow_bot)
        )
        conversation.pop()

# ==================== ПЛАТЕЖИ ====================
async def pre_checkout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.pre_checkout_query
    if query.invoice_payload.startswith("premium_"):
        await query.answer(ok=True)
    else:
        await query.answer(ok=False, error_message="Ошибка платежа")

async def successful_payment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    payment = update.message.successful_payment
    stalkow_bot = context.bot_data['stalkow_bot']
    
    months = 1
    if "premium_" in payment.invoice_payload:
        try:
            months = int(payment.invoice_payload.split("_")[1])
        except:
            months = 1
    
    expiry = stalkow_bot.add_premium(user_id, months=months)
    
    month_text = f"{months} месяц" if months == 1 else f"{months} месяца" if months < 5 else f"{months} месяцев"
    
    await update.message.reply_text(
        f"🎉 *Оплата успешна!*\n\n"
        f"💎 Premium активирован на {month_text}\n"
        f"📅 Действует до: {expiry.strftime('%d.%m.%Y')}\n"
        f"📝 Лимит: {PREMIUM_REQUESTS_PER_DAY} запросов/день\n"
        f"🤖 NVIDIA Nemotron AI\n\n"
        f"🌟 Добро пожаловать в Premium! Наслаждайся!",
        parse_mode='Markdown',
        reply_markup=get_main_keyboard(user_id, stalkow_bot)
    )

# ==================== ЗАПУСК БОТА ====================
def main():
    print(f"""
╔══════════════════════════════════════╗
║       🤖 {BOT_NAME} Premium        ║
║       🆓 NVIDIA Nemotron (free)     ║
║       ⭐ Telegram Stars Payments     ║
║       👥 Referral System             ║
╚══════════════════════════════════════╝
    """)
    
    if TELEGRAM_TOKEN == "YOUR_TELEGRAM_BOT_TOKEN":
        print("❌ Укажите TELEGRAM_TOKEN!")
        return
    if OPENROUTER_API_KEY == "YOUR_OPENROUTER_API_KEY":
        print("❌ Укажите OPENROUTER_API_KEY!")
        return
    
    stalkow_bot = StalkowAI()
    
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    
    job_queue = application.job_queue
    if job_queue is not None:
        job_queue.run_repeating(send_random_message, interval=1800, first=10)
        job_queue.run_repeating(send_discount_notification, interval=3600, first=60)
        print("🔔 Система уведомлений активирована")
    
    application.bot_data['stalkow_bot'] = stalkow_bot
    
    # Обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(PreCheckoutQueryHandler(pre_checkout_handler))
    application.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_handler))
    application.add_handler(CallbackQueryHandler(handle_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print(f"""
✅ {BOT_NAME} успешно запущен!
📊 Бесплатный лимит: {FREE_REQUESTS_PER_DAY} запросов/день
💎 Premium лимит: {PREMIUM_REQUESTS_PER_DAY} запросов/день
💳 Цены: 1мес={PRICE_1_MONTH}⭐ | 2мес={PRICE_2_MONTHS}⭐ | 3мес={PRICE_3_MONTHS}⭐ | Год={PRICE_YEAR}⭐
🔥 Скидки: 1мес={DISCOUNT_1_MONTH}⭐ | 2мес={DISCOUNT_2_MONTHS}⭐ | 3мес={DISCOUNT_3_MONTHS}⭐ | Год={DISCOUNT_YEAR}⭐
👥 Рефералы: {REFERRALS_FOR_MONTH} для месяца | {REFERRALS_FOR_YEAR} для года
📢 Канал: {CHANNEL_USERNAME}
🤖 AI: NVIDIA Nemotron (бесплатный)
    """)
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()ndler(CommandHandler("start", start))
    application.add_handler(PreCheckoutQueryHandler(pre_checkout_handler))
    application.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_handler))
    application.add_handler(CallbackQueryHandler(handle_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print(f"""
✅ {BOT_NAME} успешно запущен!
📊 Бесплатный лимит: {FREE_REQUESTS_PER_DAY} запросов/день
💎 Premium лимит: {PREMIUM_REQUESTS_PER_DAY} запросов/день
💳 Цены: 1мес={PRICE_1_MONTH}⭐ | 2мес={PRICE_2_MONTHS}⭐ | 3мес={PRICE_3_MONTHS}⭐ | Год={PRICE_YEAR}⭐
🔥 Скидки: 1мес={DISCOUNT_1_MONTH}⭐ | 2мес={DISCOUNT_2_MONTHS}⭐ | 3мес={DISCOUNT_3_MONTHS}⭐ | Год={DISCOUNT_YEAR}⭐
👥 Рефералы: {REFERRALS_FOR_MONTH} для месяца | {REFERRALS_FOR_YEAR} для года
📢 Канал: {CHANNEL_USERNAME}
    """)
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()