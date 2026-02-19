import telebot
from telebot import types
import random
import re
import json
import os
import time
import threading
from datetime import datetime, timedelta
import sys
import logging

# ====================== НАСТРОЙКА ЛОГИРОВАНИЯ ======================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ====================== КОНФИГУРАЦИЯ ======================
TOKEN = '7588173599:AAGl2dhJ-Ui4VsPP2JPg_oHAllP-uRcTQrg'
OWNER_USERNAME = '@kyniks'
ADMIN_PASSWORD = '19472648248243'

# Проверка токена
if not TOKEN or TOKEN == 'YOUR_TOKEN_HERE':
    logger.error("❌ ОШИБКА: Не указан токен бота!")
    sys.exit(1)

# Файлы для хранения данных
DATA_FILE = 'users.json'
PROMO_FILE = 'promocodes.json'

# Шансы выпадения множителей
MULTIPLIERS = {
    2: 45,    # 45%
    3: 25,    # 25%
    5: 20,    # 20%
    100: 10   # 10%
}

# ====================== ИНИЦИАЛИЗАЦИЯ БОТА ======================
try:
    bot = telebot.TeleBot(TOKEN)
    logger.info("✅ Бот инициализирован")
except Exception as e:
    logger.error(f"❌ Ошибка инициализации бота: {e}")
    sys.exit(1)

# Глобальные переменные
users = {}
promocodes = {}
admin_users = set()
games = {}
game_lock = threading.Lock()
bot_info = None

# ====================== ЗАГРУЗКА/СОХРАНЕНИЕ ДАННЫХ ======================

def load_data():
    """Загрузка данных из файлов"""
    global users, promocodes
    
    try:
        # Загрузка пользователей
        if os.path.exists(DATA_FILE):
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                users = json.load(f)
                users = {str(k): v for k, v in users.items()}
                for uid in users:
                    if 'balance' not in users[uid]:
                        users[uid]['balance'] = 10000
                    if 'bank' not in users[uid]:
                        users[uid]['bank'] = 0
                    if 'total_earned' not in users[uid]:
                        users[uid]['total_earned'] = 0
                    if 'username' not in users[uid]:
                        users[uid]['username'] = ''
                    if 'used_promos' not in users[uid]:
                        users[uid]['used_promos'] = []
            logger.info(f"✅ Загружено {len(users)} пользователей")
        else:
            users = {}
            logger.info("📁 Файл users.json не найден, создаем новый")
            
        # Загрузка промокодов
        if os.path.exists(PROMO_FILE):
            with open(PROMO_FILE, 'r', encoding='utf-8') as f:
                promocodes = json.load(f)
            logger.info(f"✅ Загружено {len(promocodes)} промокодов")
        else:
            promocodes = {}
            logger.info("📁 Файл promocodes.json не найден, создаем новый")
            
    except Exception as e:
        logger.error(f"Ошибка загрузки данных: {e}")
        users = {}
        promocodes = {}

def save_data():
    """Сохранение данных в файлы"""
    try:
        # Сохраняем пользователей
        with open(DATA_FILE, 'w', encoding='utf-8') as f:
            json.dump(users, f, ensure_ascii=False, indent=2)
        
        # Сохраняем промокоды
        with open(PROMO_FILE, 'w', encoding='utf-8') as f:
            json.dump(promocodes, f, ensure_ascii=False, indent=2)
            
        logger.debug("Данные сохранены")
    except Exception as e:
        logger.error(f"Ошибка сохранения данных: {e}")

# Загружаем данные
load_data()

# ====================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ======================

def get_user(user_id):
    """Получает или создает пользователя"""
    user_id = str(user_id)
    if user_id not in users:
        users[user_id] = {
            'balance': 10000,
            'bank': 0,
            'total_earned': 0,
            'username': '',
            'used_promos': []
        }
        save_data()
        logger.info(f"👤 Новый пользователь: {user_id}")
    return users[user_id]

def is_admin(user_id):
    """Проверка, является ли пользователь админом"""
    return str(user_id) in admin_users

def format_balance(amount):
    """Форматирует число в читаемый вид"""
    try:
        amount = int(amount)
        if amount >= 1_000_000:
            return f"{amount/1_000_000:.2f}кк".replace('.00кк', 'кк').rstrip('0').rstrip('.') + 'кк'
        elif amount >= 1_000:
            return f"{amount/1_000:.2f}к".replace('.00к', 'к').rstrip('0').rstrip('.') + 'к'
        else:
            return str(amount)
    except:
        return str(amount)

def parse_bet(text):
    """Парсит ставку из текста"""
    try:
        text = text.lower().replace(' ', '')
        match = re.match(r'^(\d+(?:\.\d+)?)(кк|к)?$', text)
        if not match:
            return None
        number, suffix = match.groups()
        number = float(number)
        if suffix == 'кк':
            return int(number * 1_000_000)
        elif suffix == 'к':
            return int(number * 1_000)
        else:
            return int(number)
    except:
        return None

def get_user_mention(user_id, username=None):
    """Возвращает упоминание пользователя"""
    try:
        if username:
            return f"@{username}"
        return f"<a href='tg://user?id={user_id}'>Пользователь</a>"
    except:
        return f"ID {str(user_id)[:5]}..."

def get_game(chat_id):
    """Получает или создает состояние игры для чата"""
    chat_id = str(chat_id)
    with game_lock:
        if chat_id not in games:
            games[chat_id] = {
                'active': False,
                'timer_running': False,
                'start_time': 0,
                'end_time': 0,
                'bets': {},
                'total_bets': {2: 0, 3: 0, 5: 0, 100: 0},
                'total_bank': 0,
                'stop_flag': False,
                'message_id': None
            }
        return games[chat_id]

# ====================== ИГРОВЫЕ ФУНКЦИИ ======================

def start_game_timer(chat_id):
    """Запускает таймер обратного отсчета"""
    chat_id = str(chat_id)
    game = get_game(chat_id)
    
    with game_lock:
        if game['timer_running']:
            return
        
        game['timer_running'] = True
        game['active'] = False
        game['stop_flag'] = False
        game['start_time'] = time.time()
        game['end_time'] = time.time() + 60
        game['bets'] = {}
        game['total_bets'] = {2: 0, 3: 0, 5: 0, 100: 0}
        game['total_bank'] = 0
    
    # Уведомление о начале приема ставок
    try:
        msg = bot.send_message(
            int(chat_id),
            "🎲 **НОВЫЙ РАУНД!**\n\n"
            f"⏳ До начала игры: 60 секунд\n"
            "💰 Делайте ставки!\n\n"
            "**Как сделать ставку:**\n"
            "`ставка x2 100`\n"
            "`ставка x3 5к`\n"
            "`ставка x5 1кк`\n"
            "`ставка x100 500`\n\n"
            "📊 **Шансы:** x2(45%) | x3(25%) | x5(20%) | x100(10%)",
            parse_mode='Markdown'
        )
        with game_lock:
            game['message_id'] = msg.message_id
    except Exception as e:
        logger.error(f"Не удалось отправить сообщение в чат {chat_id}: {e}")
    
    # Запускаем поток для этого чата
    timer_thread = threading.Thread(target=game_countdown, args=(chat_id,))
    timer_thread.daemon = True
    timer_thread.start()
    
    with game_lock:
        game['timer_thread'] = timer_thread

def game_countdown(chat_id):
    """Обратный отсчет до игры"""
    try:
        chat_id = str(chat_id)
        
        # Ждем 60 секунд с обновлением времени
        for i in range(60, 0, -1):
            time.sleep(1)
            
            # Обновляем сообщение каждые 10 секунд
            if i % 10 == 0 or i <= 5:
                with game_lock:
                    game = games.get(chat_id)
                    if not game or game.get('stop_flag', False):
                        return
                    
                    if game['message_id']:
                        try:
                            bot.edit_message_text(
                                f"🎲 **РАУНД ИДЕТ!**\n\n"
                                f"⏳ До начала игры: {i} секунд\n"
                                f"💰 Текущий банк: {format_balance(game['total_bank'])}\n"
                                f"👥 Игроков: {len(game['bets'])}\n\n"
                                f"**Ставки по множителям:**\n"
                                f"• x2: {format_balance(game['total_bets'][2])}\n"
                                f"• x3: {format_balance(game['total_bets'][3])}\n"
                                f"• x5: {format_balance(game['total_bets'][5])}\n"
                                f"• x100: {format_balance(game['total_bets'][100])}",
                                int(chat_id),
                                game['message_id'],
                                parse_mode='Markdown'
                            )
                        except:
                            pass
            
            # Проверяем флаг остановки
            with game_lock:
                game = games.get(chat_id)
                if not game or game.get('stop_flag', False):
                    return
        
        # Запускаем игру
        with game_lock:
            game = games.get(chat_id)
            if not game or not game['timer_running'] or game.get('stop_flag', False):
                return
            
            # Проверяем, есть ли ставки
            if game['total_bank'] == 0:
                # Нет ставок - перезапускаем
                game['timer_running'] = False
                try:
                    bot.send_message(int(chat_id), "😴 Нет ставок. Запускаю новый раунд...")
                except:
                    pass
                start_game_timer(chat_id)
                return
            
            game['active'] = True
        
        # Запускаем игру
        run_game(chat_id)
        
    except Exception as e:
        logger.error(f"Ошибка в game_countdown для чата {chat_id}: {e}")
        try:
            with game_lock:
                if chat_id in games:
                    games[chat_id]['timer_running'] = False
            start_game_timer(chat_id)
        except:
            pass

def run_game(chat_id):
    """Запускает игру и определяет победителей"""
    try:
        chat_id = str(chat_id)
        
        # Копируем данные игры
        with game_lock:
            game = games.get(chat_id)
            if not game:
                return
            
            bets_copy = game['bets'].copy()
            total_bank_copy = game['total_bank']
        
        # Генерируем выпавший множитель
        roll = random.randint(1, 100)
        cumulative = 0
        dropped_mult = None
        for mult, chance in MULTIPLIERS.items():
            cumulative += chance
            if roll <= cumulative:
                dropped_mult = mult
                break
        
        if dropped_mult is None:
            dropped_mult = 2
        
        # Рассчитываем выигрыши
        winners_text = ""
        total_winners = 0
        total_winnings = 0
        
        # Обновляем балансы
        for user_id, user_bets in bets_copy.items():
            if dropped_mult in user_bets:
                bet_amount = user_bets[dropped_mult]
                win_amount = bet_amount * dropped_mult
                
                if user_id in users:
                    users[user_id]['balance'] += win_amount
                    users[user_id]['total_earned'] += win_amount - bet_amount
                    
                    total_winners += 1
                    total_winnings += win_amount
                    
                    mention = get_user_mention(user_id, users[user_id].get('username'))
                    winners_text += f"👤 {mention} — {format_balance(bet_amount)} → {format_balance(win_amount)} (x{dropped_mult})\n"
        
        # Сохраняем изменения
        save_data()
        
        # Обновляем состояние игры
        with game_lock:
            if chat_id in games:
                games[chat_id]['active'] = False
                games[chat_id]['timer_running'] = False
                games[chat_id]['last_result'] = {
                    'mult': dropped_mult,
                    'total_bank': total_bank_copy,
                    'winners': list(bets_copy.keys()) if dropped_mult in [2,3,5,100] else []
                }
        
        # Формируем результат
        if total_winners > 0:
            result_text = (
                f"🎲 **ИГРА ЗАВЕРШЕНА!**\n\n"
                f"📊 Выпал множитель: **x{dropped_mult}**\n"
                f"💰 Общий банк: {format_balance(total_bank_copy)}\n"
                f"💵 Выплачено: {format_balance(total_winnings)}\n"
                f"👥 Победителей: {total_winners}\n\n"
                f"{winners_text}"
            )
        else:
            result_text = (
                f"😞 **ИГРА ЗАВЕРШЕНА!**\n\n"
                f"📊 Выпал множитель: **x{dropped_mult}**\n"
                f"💰 Общий банк: {format_balance(total_bank_copy)}\n"
                f"❌ Нет победителей. Все ставки сгорели."
            )
        
        # Отправляем результат
        try:
            bot.send_message(int(chat_id), result_text, parse_mode='HTML')
        except Exception as e:
            logger.error(f"Ошибка отправки результата в чат {chat_id}: {e}")
        
        # Запускаем новый раунд
        time.sleep(3)
        start_game_timer(chat_id)
        
    except Exception as e:
        logger.error(f"Ошибка в run_game для чата {chat_id}: {e}")
        try:
            with game_lock:
                if chat_id in games:
                    games[chat_id]['timer_running'] = False
            start_game_timer(chat_id)
        except:
            pass

# ====================== ОБРАБОТКА СТАВОК ======================

@bot.message_handler(func=lambda message: message.text and message.text.lower().startswith(('ставка', 'bet')))
def handle_bet(message):
    """Обрабатывает ставки в чатах"""
    try:
        if message.chat.type == 'private':
            bot.reply_to(message, "❌ Ставки можно делать только в групповых чатах!")
            return
            
        user_id = str(message.from_user.id)
        chat_id = str(message.chat.id)
        
        # Получаем игру для этого чата
        game = get_game(chat_id)
        
        # Проверяем, можно ли делать ставки
        with game_lock:
            if game['active']:
                bot.reply_to(message, "❌ Игра уже запущена! Ожидайте следующего раунда.")
                return
            
            if not game['timer_running']:
                bot.reply_to(message, "⏳ В этом чате нет активной игры. Напишите /start_game чтобы начать.")
                return
        
        # Парсим сообщение
        text = message.text.lower()
        match = re.search(r'x(\d+)\s+([\d\.]+(?:кк|к)?)', text)
        
        if not match:
            bot.reply_to(message, 
                        "❌ Неправильный формат. Используйте:\n"
                        "`ставка x2 100`\n"
                        "`ставка x3 5к`\n"
                        "`ставка x5 1кк`\n"
                        "`ставка x100 500`",
                        parse_mode='Markdown')
            return
        
        mult = int(match.group(1))
        amount_str = match.group(2)
        
        # Проверяем множитель
        if mult not in MULTIPLIERS:
            bot.reply_to(message, f"❌ Множитель x{mult} не поддерживается. Доступны: x2, x3, x5, x100")
            return
        
        # Парсим сумму
        amount = parse_bet(amount_str)
        if amount is None or amount <= 0:
            bot.reply_to(message, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
            return
        
        # Минимальная ставка
        if amount < 10:
            bot.reply_to(message, "❌ Минимальная ставка: 10")
            return
        
        # Получаем пользователя
        user = get_user(user_id)
        
        # Сохраняем username
        if message.from_user.username:
            user['username'] = message.from_user.username
        
        # Проверяем баланс и делаем ставку
        with game_lock:
            if game['active']:
                bot.reply_to(message, "❌ Игра уже запущена!")
                return
            
            # Проверяем общую сумму ставок пользователя
            user_bets = game['bets'].get(user_id, {})
            total_bet = sum(user_bets.values()) + amount
            
            if total_bet > user['balance']:
                bot.reply_to(
                    message, 
                    f"❌ Недостаточно средств. Ваш баланс: {format_balance(user['balance'])}"
                )
                return
            
            # Обновляем ставки
            if user_id not in game['bets']:
                game['bets'][user_id] = {}
            
            old_amount = game['bets'][user_id].get(mult, 0)
            game['bets'][user_id][mult] = old_amount + amount
            game['total_bets'][mult] += amount
            game['total_bank'] += amount
            
            # Обновляем баланс пользователя
            user['balance'] -= amount
        
        # Сохраняем данные
        save_data()
        
        # Формируем ответ
        mention = get_user_mention(user_id, message.from_user.username)
        response = (
            f"✅ {mention}, ставка x{mult} на {format_balance(amount)} принята!\n"
            f"💰 Остаток: {format_balance(user['balance'])}"
        )
        
        bot.reply_to(message, response, parse_mode='HTML')
        
        # Обновляем сообщение с таймером
        with game_lock:
            if game['message_id']:
                try:
                    seconds_left = int(game['end_time'] - time.time())
                    bot.edit_message_text(
                        f"🎲 **РАУНД ИДЕТ!**\n\n"
                        f"⏳ До начала игры: {seconds_left} секунд\n"
                        f"💰 Текущий банк: {format_balance(game['total_bank'])}\n"
                        f"👥 Игроков: {len(game['bets'])}\n\n"
                        f"**Ставки по множителям:**\n"
                        f"• x2: {format_balance(game['total_bets'][2])}\n"
                        f"• x3: {format_balance(game['total_bets'][3])}\n"
                        f"• x5: {format_balance(game['total_bets'][5])}\n"
                        f"• x100: {format_balance(game['total_bets'][100])}",
                        int(chat_id),
                        game['message_id'],
                        parse_mode='Markdown'
                    )
                except:
                    pass
        
    except Exception as e:
        logger.error(f"Ошибка в handle_bet: {e}")
        bot.reply_to(message, "❌ Произошла ошибка при обработке ставки.")

# ====================== КОМАНДЫ ДЛЯ ЧАТОВ ======================

@bot.message_handler(commands=['start_game'])
def start_game_in_chat(message):
    """Запускает игру в чате"""
    try:
        if message.chat.type == 'private':
            bot.reply_to(message, "❌ Эту команду нужно использовать в групповом чате!")
            return
            
        chat_id = str(message.chat.id)
        user_id = str(message.from_user.id)
        
        # Проверяем права (админ чата)
        try:
            chat_member = bot.get_chat_member(int(chat_id), int(user_id))
            is_admin = chat_member.status in ['administrator', 'creator']
            if not is_admin:
                bot.reply_to(message, "❌ Только администраторы чата могут запускать игру.")
                return
        except Exception as e:
            logger.error(f"Ошибка проверки прав: {e}")
            bot.reply_to(message, "❌ Не удалось проверить права. Убедитесь, что бот администратор.")
            return
        
        game = get_game(chat_id)
        
        with game_lock:
            if game['timer_running']:
                bot.reply_to(message, "⏳ Игра уже запущена в этом чате!")
                return
        
        start_game_timer(chat_id)
        bot.reply_to(message, "🎲 Игра запущена в этом чате!")
        
    except Exception as e:
        logger.error(f"Ошибка в start_game_in_chat: {e}")
        bot.reply_to(message, "❌ Произошла ошибка при запуске игры.")

@bot.message_handler(commands=['stop_game'])
def stop_game(message):
    """Останавливает игру в чате"""
    try:
        if message.chat.type == 'private':
            bot.reply_to(message, "❌ Эту команду нужно использовать в групповом чате!")
            return
            
        user_id = str(message.from_user.id)
        chat_id = str(message.chat.id)
        
        # Проверяем права (админ чата)
        try:
            chat_member = bot.get_chat_member(int(chat_id), int(user_id))
            is_chat_admin = chat_member.status in ['administrator', 'creator']
            if not (is_chat_admin or is_admin(user_id)):
                bot.reply_to(message, "❌ Только администраторы чата могут останавливать игру.")
                return
        except:
            if not is_admin(user_id):
                bot.reply_to(message, "❌ Только администраторы чата могут останавливать игру.")
                return
        
        game = get_game(chat_id)
        
        with game_lock:
            if not game['timer_running'] and not game['active']:
                bot.reply_to(message, "⏳ В этом чате нет активной игры.")
                return
            
            # Устанавливаем флаг остановки
            game['stop_flag'] = True
            
            # Возвращаем ставки
            for uid, bets in game['bets'].items():
                total = sum(bets.values())
                if uid in users:
                    users[uid]['balance'] += total
            
            # Сбрасываем игру
            game['timer_running'] = False
            game['active'] = False
            game['bets'] = {}
            game['total_bets'] = {2: 0, 3: 0, 5: 0, 100: 0}
            game['total_bank'] = 0
            
            save_data()
        
        bot.reply_to(message, "🛑 Игра остановлена. Все ставки возвращены.")
        
    except Exception as e:
        logger.error(f"Ошибка в stop_game: {e}")
        bot.reply_to(message, "❌ Произошла ошибка при остановке игры.")

@bot.message_handler(commands=['time'])
def time_command(message):
    """Показывает время до игры"""
    try:
        chat_id = str(message.chat.id)
        game = get_game(chat_id)
        
        with game_lock:
            if game['active']:
                bot.reply_to(message, "🎲 Игра уже запущена! Ожидайте результатов...")
                return
            
            if not game['timer_running']:
                bot.reply_to(message, "⏳ В этом чате нет активной игры. Напишите /start_game чтобы начать.")
                return
            
            seconds_left = int(game['end_time'] - time.time())
            if seconds_left < 0:
                seconds_left = 0
            
            total_bank = game['total_bank']
            total_bets = game['total_bets']
            players = len(game['bets'])
        
        bot.reply_to(
            message,
            f"⏳ **До начала игры:** {seconds_left} секунд\n"
            f"💰 **Текущий банк:** {format_balance(total_bank)}\n"
            f"👥 **Игроков:** {players}\n"
            f"📊 **Ставки по множителям:**\n"
            f"• x2: {format_balance(total_bets[2])}\n"
            f"• x3: {format_balance(total_bets[3])}\n"
            f"• x5: {format_balance(total_bets[5])}\n"
            f"• x100: {format_balance(total_bets[100])}",
            parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Ошибка в time_command: {e}")

@bot.message_handler(commands=['balance'])
def balance_command(message):
    """Показывает баланс пользователя"""
    try:
        user = get_user(str(message.from_user.id))
        mention = get_user_mention(message.from_user.id, message.from_user.username)
        
        bot.reply_to(
            message,
            f"{mention}\n"
            f"💰 Баланс: {format_balance(user['balance'])}\n"
            f"🏦 В банке: {format_balance(user['bank'])}",
            parse_mode='HTML'
        )
    except Exception as e:
        logger.error(f"Ошибка в balance_command: {e}")

@bot.message_handler(commands=['top'])
def top_command(message):
    """Показывает топ игроков"""
    try:
        # Сортируем пользователей по заработку
        sorted_users = sorted(
            [(uid, data) for uid, data in users.items() if data.get('total_earned', 0) > 0],
            key=lambda x: x[1].get('total_earned', 0),
            reverse=True
        )[:10]
        
        if not sorted_users:
            bot.reply_to(message, "🏆 Топ пока пуст.")
            return
        
        text = "🏆 **ТОП ПО ЗАРАБОТКУ**\n\n"
        
        for i, (uid, data) in enumerate(sorted_users, 1):
            mention = get_user_mention(uid, data.get('username'))
            earned = data.get('total_earned', 0)
            balance = data.get('balance', 0) + data.get('bank', 0)
            
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "🔹"
            text += f"{medal} {i}. {mention} — заработал: {format_balance(earned)} (всего: {format_balance(balance)})\n"
        
        bot.reply_to(message, text, parse_mode='HTML')
    except Exception as e:
        logger.error(f"Ошибка в top_command: {e}")

@bot.message_handler(commands=['help'])
def help_command(message):
    """Показывает справку"""
    help_text = (
        "🎲 **Игра на множители**\n\n"
        "**Как играть:**\n"
        "1. Админ запускает игру командой /start_game\n"
        "2. Игроки делают ставки в формате:\n"
        "   `ставка x2 100`\n"
        "   `ставка x3 5к`\n"
        "   `ставка x5 1кк`\n"
        "   `ставка x100 500`\n"
        "3. Можно ставить на несколько множителей сразу\n"
        "4. Игра запускается автоматически через 60 секунд\n\n"
        "**Команды:**\n"
        "/start_game - запустить игру в чате (только админ)\n"
        "/stop_game - остановить игру (только админ)\n"
        "/time - время до игры и статистика\n"
        "/balance - ваш баланс\n"
        "/top - топ игроков\n"
        "/promo КОД - активировать промокод\n"
        "/bank - управление банком\n"
        "/help - это сообщение\n\n"
        "📊 **Шансы выпадения:**\n"
        "• x2 — 45%\n"
        "• x3 — 25%\n"
        "• x5 — 20%\n"
        "• x100 — 10%"
    )
    
    bot.reply_to(message, help_text, parse_mode='Markdown')

# ====================== АДМИН-КОМАНДЫ ======================

@bot.message_handler(commands=['admin'])
def admin_login(message):
    """Вход в админ-панель"""
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /admin доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    args = message.text.split()
    
    if len(args) != 2:
        bot.send_message(message.chat.id, "❌ Использование: /admin пароль")
        return
    
    if args[1] == ADMIN_PASSWORD:
        admin_users.add(user_id)
        bot.send_message(
            message.chat.id, 
            "🔑✅ Вы вошли в режим администратора!\n\n"
            "📋 **Админ-панель:**\n"
            "• `/add @username сумма` - начислить валюту\n"
            "• `/addpromo код сумма` - создать промокод\n"
            "• `/delpromo код` - удалить промокод\n"
            "• `/promos` - список промокодов\n"
            "• `/stats` - статистика бота\n"
            "• `/admin_exit` - выйти из админки",
            parse_mode='Markdown'
        )
        logger.info(f"🔑 Админ вошел: {user_id}")
    else:
        bot.send_message(message.chat.id, "🔑❌ Неверный пароль!")

@bot.message_handler(commands=['admin_exit'])
def admin_exit(message):
    """Выход из админ-панели"""
    user_id = str(message.from_user.id)
    if user_id in admin_users:
        admin_users.remove(user_id)
        bot.send_message(message.chat.id, "👋 Вы вышли из режима администратора.")
        logger.info(f"👋 Админ вышел: {user_id}")
    else:
        bot.send_message(message.chat.id, "❌ Вы не в режиме администратора.")

@bot.message_handler(commands=['add'])
def add_balance(message):
    """Начисление валюты пользователю"""
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /add доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 3:
            bot.send_message(message.chat.id, "❌ Использование: /add @username сумма")
            return
        
        target_username = parts[1].replace('@', '').lower()
        amount = parse_bet(parts[2])
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
            return
        
        # Ищем пользователя по username
        target_id = None
        for uid, data in users.items():
            if data.get('username', '').lower() == target_username:
                target_id = uid
                break
        
        if not target_id:
            bot.send_message(message.chat.id, "❌ Пользователь не найден.")
            return
        
        # Начисляем валюту
        users[target_id]['balance'] += amount
        save_data()
        
        bot.send_message(message.chat.id, f"➕✅ Пользователю @{target_username} начислено {format_balance(amount)}.")
        logger.info(f"➕ Админ {user_id} начислил {amount} пользователю {target_username}")
        
        # Уведомляем пользователя
        try:
            bot.send_message(int(target_id), f"💰 Вам начислено {format_balance(amount)} администратором!")
        except:
            pass
            
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['addpromo'])
def create_promo(message):
    """Создание промокода"""
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /addpromo доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 3:
            bot.send_message(message.chat.id, "❌ Использование: /addpromo код сумма")
            return
        
        code = parts[1].upper()
        amount = parse_bet(parts[2])
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
            return
        
        promocodes[code] = {
            'amount': amount,
            'created_by': user_id,
            'created_at': time.time()
        }
        save_data()
        
        bot.send_message(
            message.chat.id, 
            f"🎟✅ Промокод создан!\n"
            f"🔑 Код: `{code}`\n"
            f"💰 Сумма: {format_balance(amount)}",
            parse_mode='Markdown'
        )
        logger.info(f"🎟 Создан промокод {code} на {amount}")
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['delpromo'])
def delete_promo(message):
    """Удаление промокода"""
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /delpromo доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    try:
        parts = message.text.split()
        if len(parts) != 2:
            bot.send_message(message.chat.id, "❌ Использование: /delpromo код")
            return
        
        code = parts[1].upper()
        if code in promocodes:
            del promocodes[code]
            save_data()
            bot.send_message(message.chat.id, f"✅ Промокод `{code}` удален.", parse_mode='Markdown')
            logger.info(f"🗑 Удален промокод {code}")
        else:
            bot.send_message(message.chat.id, "❌ Промокод не найден.")
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

@bot.message_handler(commands=['promos'])
def list_promos(message):
    """Список промокодов"""
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /promos доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    if not promocodes:
        bot.send_message(message.chat.id, "📭 Нет активных промокодов.")
        return
    
    text = "🎟 **Активные промокоды:**\n\n"
    for code, data in promocodes.items():
        text += f"• `{code}` — {format_balance(data['amount'])}\n"
    
    bot.send_message(message.chat.id, text, parse_mode='Markdown')

@bot.message_handler(commands=['stats'])
def stats(message):
    """Статистика бота"""
    if message.chat.type != 'private':
        bot.reply_to(message, "❌ Команда /stats доступна только в личных сообщениях")
        return
    
    user_id = str(message.from_user.id)
    if not is_admin(user_id):
        bot.send_message(message.chat.id, "❌ У вас нет прав администратора.")
        return
    
    total_users = len(users)
    total_balance = sum(u.get('balance', 0) for u in users.values())
    total_bank = sum(u.get('bank', 0) for u in users.values())
    total_promos = len(promocodes)
    active_games = sum(1 for g in games.values() if g.get('timer_running', False))
    
    stats_text = (
        f"📊 **Статистика бота**\n\n"
        f"👥 Всего пользователей: {total_users}\n"
        f"💰 Общий баланс: {format_balance(total_balance)}\n"
        f"🏦 Общий банк: {format_balance(total_bank)}\n"
        f"🎮 Активных игр: {active_games}\n"
        f"🎟 Промокодов: {total_promos}"
    )
    bot.send_message(message.chat.id, stats_text, parse_mode='Markdown')

# ====================== ПРОМОКОДЫ ======================

@bot.message_handler(commands=['promo'])
def use_promo(message):
    """Использование промокода"""
    try:
        user_id = str(message.from_user.id)
        user = get_user(user_id)
        
        parts = message.text.split()
        if len(parts) != 2:
            bot.send_message(message.chat.id, "❌ Использование: /promo КОД")
            return
        
        code = parts[1].upper()
        if code not in promocodes:
            bot.send_message(message.chat.id, "❌ Промокод не найден.")
            return
        
        if code in user['used_promos']:
            bot.send_message(message.chat.id, "❌ Вы уже активировали этот промокод.")
            return
        
        promo = promocodes[code]
        user['balance'] += promo['amount']
        user['used_promos'].append(code)
        user['total_earned'] += promo['amount']
        
        # Удаляем использованный промокод
        del promocodes[code]
        save_data()
        
        bot.send_message(
            message.chat.id,
            f"🎁✅ Промокод активирован! Вы получили {format_balance(promo['amount'])}\n"
            f"💰 Новый баланс: {format_balance(user['balance'])}"
        )
        logger.info(f"🎁 Активирован промокод {code} пользователем {user_id}")
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

# ====================== БАНК ======================

@bot.message_handler(commands=['bank'])
def bank_command(message):
    """Меню банка"""
    try:
        user_id = str(message.from_user.id)
        user = get_user(user_id)
        
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(
            types.InlineKeyboardButton("📥 Положить", callback_data="bank_deposit"),
            types.InlineKeyboardButton("📤 Снять", callback_data="bank_withdraw")
        )
        
        bot.send_message(
            message.chat.id,
            f"🏦 **Банк**\n\n"
            f"💰 На руках: {format_balance(user['balance'])}\n"
            f"🏦 В банке: {format_balance(user['bank'])}\n\n"
            f"Проценты не начисляются. Банк нужен только для хранения.",
            reply_markup=markup,
            parse_mode='Markdown'
        )
    except Exception as e:
        logger.error(f"Ошибка в bank_command: {e}")

@bot.callback_query_handler(func=lambda call: call.data.startswith('bank_'))
def bank_callback(call):
    """Обработка кнопок банка"""
    try:
        action = call.data.split('_')[1]
        
        if action == 'deposit':
            msg = bot.send_message(call.message.chat.id, "💰 Введите сумму для пополнения банка (например: 100, 5к, 1кк):")
            bot.register_next_step_handler(msg, process_bank_deposit, call.from_user.id)
        elif action == 'withdraw':
            msg = bot.send_message(call.message.chat.id, "💰 Введите сумму для снятия с банка (например: 100, 5к, 1кк):")
            bot.register_next_step_handler(msg, process_bank_withdraw, call.from_user.id)
        
        bot.answer_callback_query(call.id)
    except Exception as e:
        logger.error(f"Ошибка в bank_callback: {e}")

def process_bank_deposit(message, user_id):
    """Обработка пополнения банка"""
    try:
        user = get_user(user_id)
        amount = parse_bet(message.text)
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
            return
        
        if amount < 10:
            bot.send_message(message.chat.id, "❌ Минимальная сумма: 10")
            return
        
        if amount > user['balance']:
            bot.send_message(message.chat.id, f"❌ Недостаточно средств. Баланс: {format_balance(user['balance'])}")
            return
        
        user['balance'] -= amount
        user['bank'] += amount
        save_data()
        
        bot.send_message(
            message.chat.id,
            f"✅ Вы положили {format_balance(amount)} в банк\n"
            f"💰 Новый баланс: {format_balance(user['balance'])}\n"
            f"🏦 В банке: {format_balance(user['bank'])}"
        )
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

def process_bank_withdraw(message, user_id):
    """Обработка снятия с банка"""
    try:
        user = get_user(user_id)
        amount = parse_bet(message.text)
        
        if amount is None or amount <= 0:
            bot.send_message(message.chat.id, "❌ Некорректная сумма. Примеры: 100, 2к, 5кк")
            return
        
        if amount < 10:
            bot.send_message(message.chat.id, "❌ Минимальная сумма: 10")
            return
        
        if amount > user['bank']:
            bot.send_message(message.chat.id, f"❌ Недостаточно средств в банке. В банке: {format_balance(user['bank'])}")
            return
        
        user['bank'] -= amount
        user['balance'] += amount
        save_data()
        
        bot.send_message(
            message.chat.id,
            f"✅ Вы сняли {format_balance(amount)} из банка\n"
            f"💰 Новый баланс: {format_balance(user['balance'])}\n"
            f"🏦 В банке: {format_balance(user['bank'])}"
        )
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {e}")

# ====================== ЛИЧНЫЕ СООБЩЕНИЯ ======================

@bot.message_handler(commands=['start'])
def start_private(message):
    """Обработка /start в личных сообщениях"""
    try:
        if message.chat.type != 'private':
            return
        
        user_id = str(message.from_user.id)
        user = get_user(user_id)
        
        if message.from_user.username:
            user['username'] = message.from_user.username
            save_data()
        
        # Клавиатура для быстрых команд
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        markup.add(
            types.KeyboardButton('💰 Баланс'),
            types.KeyboardButton('🏦 Банк'),
            types.KeyboardButton('🏆 Топ'),
            types.KeyboardButton('🎮 Игра в чате')
        )
        
        bot.send_message(
            message.chat.id,
            f"👑 Владелец: {OWNER_USERNAME}\n\n"
            f"🎲 **Игра на множители**\n\n"
            f"💰 Твой баланс: {format_balance(user['balance'])}\n"
            f"🏦 В банке: {format_balance(user['bank'])}\n\n"
            f"**Как играть в чатах:**\n"
            f"1. Добавьте бота в группу\n"
            f"2. Дайте боту права администратора\n"
            f"3. Админ пишет /start_game\n"
            f"4. Игроки пишут: `ставка x2 100`\n\n"
            f"📊 **Шансы выпадения:**\n"
            f"• x2 — 45%\n"
            f"• x3 — 25%\n"
            f"• x5 — 20%\n"
            f"• x100 — 10%\n\n"
            f"🏦 **Банк:**\n"
            f"• /bank - управление банком",
            reply_markup=markup,
            parse_mode='Markdown'
        )
        logger.info(f"👤 Пользователь {user_id} запустил бота")
    except Exception as e:
        logger.error(f"Ошибка в start_private: {e}")

# ====================== ОБРАБОТКА ТЕКСТОВЫХ КНОПОК ======================

@bot.message_handler(func=lambda message: message.text == '💰 Баланс')
def balance_text(message):
    balance_command(message)

@bot.message_handler(func=lambda message: message.text == '🏦 Банк')
def bank_text(message):
    bank_command(message)

@bot.message_handler(func=lambda message: message.text == '🏆 Топ')
def top_text(message):
    top_command(message)

@bot.message_handler(func=lambda message: message.text == '🎮 Игра в чате')
def game_info(message):
    bot.send_message(
        message.chat.id,
        "🎮 **Как играть в чатах:**\n\n"
        "1. Добавьте бота в группу\n"
        "2. Дайте боту права администратора\n"
        "3. Админ пишет /start_game\n"
        "4. Игроки пишут: `ставка x2 100`\n"
        "5. Через 60 секунд игра автоматически запускается\n\n"
        "📊 **Доступные команды в чате:**\n"
        "/time - время до игры\n"
        "/balance - ваш баланс\n"
        "/top - топ игроков",
        parse_mode='Markdown'
    )

# ====================== ЗАПУСК ======================

if __name__ == '__main__':
    print("=" * 60)
    print("🚀 ЗАПУСК БОТА")
    print("=" * 60)
    print(f"👑 Владелец: {OWNER_USERNAME}")
    print(f"🔑 Пароль админа: {ADMIN_PASSWORD}")
    print(f"👥 Загружено пользователей: {len(users)}")
    print(f"🎟 Загружено промокодов: {len(promocodes)}")
    print("📱 Режим: поддержка множественных чатов")
    print("=" * 60)
    
    # Проверка соединения с Telegram
    try:
        bot_info = bot.get_me()
        print(f"✅ Бот @{bot_info.username} успешно подключен!")
        print(f"🆔 ID бота: {bot_info.id}")
    except Exception as e:
        print(f"❌ Ошибка подключения к Telegram: {e}")
        print("\n🔍 ПРОВЕРЬТЕ:")
        print("1. Интернет-соединение")
        print("2. Токен бота (можно получить у @BotFather)")
        print("3. Не забанен ли бот")
        print("4. Не блокирует ли хостинг Telegram API")
        sys.exit(1)
    
    print("📝 Логи сохраняются в файл bot.log")
    print("=" * 60)
    print("🟢 Бот запущен и готов к работе!")
    print("=" * 60)
    
    # Бесконечный цикл с перезапуском при ошибках
    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60)
        except KeyboardInterrupt:
            print("\n👋 Бот остановлен пользователем")
            break
        except Exception as e:
            logger.error(f"❌ Ошибка в polling: {e}")
            print(f"🔄 Перезапуск через 5 секунд...")
            time.sleep(5)