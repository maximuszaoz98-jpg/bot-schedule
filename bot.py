import pandas as pd
import time
from datetime import datetime, timedelta
import os
import glob
import asyncio
import urllib.parse
import logging
import subprocess
import json
import requests
import pytz
from playwright.sync_api import sync_playwright

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatMember
from telegram.ext import (
    Application, MessageHandler, filters, ContextTypes,
    ConversationHandler, CallbackQueryHandler, CommandHandler, ChatMemberHandler
)

# ================= НАСТРОЙКИ =================
BOT_TOKEN = '9112832637:AAGQtZL7TC9YXJwv4bbCqG2-GeAp3s_T2F0'
PAGE_URL = 'https://phystech.pro/студент/расписание/'
SETTINGS_FILE = 'group_settings.json'
CACHE_FILE = 'cache.json'

# Состояния для ConversationHandler
CHOOSING_BUILDING, CHOOSING_GROUP = range(2)

# Корпуса
BUILDINGS = {
    "sobin": "пл. Собина, 1",
    "shkolnaya": "ул. Школьная, 4"
}

# Группы для 1 корпуса (пл. Собина, 1)
GROUPS_SOBIN = [
    "ЭБС-111", "СИС-111", "ИИС-111", "РУП-111", "РУП-121", "РУП-131", 
    "АДТ-111", "АДТ-121", "МХР-111", "ИБА-111"
]

# Группы для 2 корпуса (ул. Школьная, 4)
GROUPS_SHKOLNAYA = [
    "АВТ-112", "АВТ-122", "АВТ-132", "ВБР-112", "ВБР-122", 
    "ДИЗ-112", "ОДЛ-112", "ОДЛ-122", "ОДЛ-132", "МСР-112"
]

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)

# ================= ЗАПУСК LIGHTPANDA =================
lightpanda_process = subprocess.Popen(
    ["/bin/lightpanda", "serve", "--host", "127.0.0.1", "--port", "9222"],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL
)
time.sleep(2)

# ================= ХРАНИЛИЩА =================
def load_json(filename, default):
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    return default

def save_json(filename, data):
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

group_settings = load_json(SETTINGS_FILE, {})
cache = load_json(CACHE_FILE, {})

# ================= ФУНКЦИИ ПАРСИНГА =================

def get_download_link(building_key):
    """Ищет ссылку на файл для конкретного корпуса через Lightpanda."""
    logging.info(f"Ищем ссылку для корпуса: {building_key}")
    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()
            
            page.goto(PAGE_URL, wait_until="networkidle", timeout=30000)
            time.sleep(2)
            
            links = page.query_selector_all('a')
            xlsx_links = []
            for link in links:
                href = link.get_attribute('href')
                if href and ".xlsx" in href:
                    xlsx_links.append(href)
            
            if not xlsx_links:
                logging.warning("Не найдено ни одной ссылки .xlsx")
                return None, None

            if building_key == "sobin" and len(xlsx_links) >= 1:
                url = xlsx_links[0]
            elif building_key == "shkolnaya" and len(xlsx_links) >= 2:
                url = xlsx_links[1]
            else:
                url = xlsx_links[0]
                
            filename = url.split('/')[-1]
            logging.info(f"Для {building_key} найдена ссылка: {url}")
            browser.close()
            return url, filename
    except Exception as e:
        logging.error(f"Ошибка парсинга: {e}")
        return None, None

def is_file_updated(url, filename):
    """Проверяет, обновился ли файл, используя HEAD-запрос и кеш."""
    try:
        response = requests.head(url, timeout=15, allow_redirects=True)
        response.raise_for_status()
        
        etag = response.headers.get('ETag')
        last_modified = response.headers.get('Last-Modified')
        
        if not etag and not last_modified:
            return True
            
        saved_etag = cache.get(filename)
        
        if saved_etag != etag:
            cache[filename] = etag
            save_json(CACHE_FILE, cache)
            return True
        else:
            return False
    except Exception as e:
        logging.error(f"Ошибка проверки HEAD: {e}")
        return True

def download_file(url, filename='schedule.xlsx'):
    """Скачивает файл через requests."""
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        with open(filename, 'wb') as f:
            f.write(response.content)
        logging.info("Файл успешно скачан.")
        return True
    except Exception as e:
        logging.error(f"Ошибка скачивания: {e}")
        return False

def get_schedule_text(building_key, group_name):
    """Парсит файл и возвращает текст расписания для конкретной группы в HTML."""
    url, filename = get_download_link(building_key)
    if not url:
        return "⚠️ Не удалось найти ссылку на файл."

    if not download_file(url):
        return "⚠️ Не удалось скачать файл."

    date_str = "Дата не определена"
    try:
        decoded_filename = urllib.parse.unquote(filename)
        name_part = decoded_filename.replace(".xlsx", "")
        date_str = name_part.replace("-", " (") + ")"
    except:
        pass

    try:
        df = pd.read_excel('schedule.xlsx', header=None)
        col_index = None
        for row in range(min(5, len(df))):
            for col in range(len(df.columns)):
                if group_name in str(df.iloc[row, col]):
                    col_index = col
                    break
            if col_index is not None:
                break
        
        if col_index is None:
            return f"❌ В файле не найдена колонка с группой {group_name}."

        text = f"📅 <b>Расписание для {group_name}</b>\n"
        text += f"🏫 {BUILDINGS[building_key]}\n"
        text += f"📆 <b>На {date_str}</b>\n\n"
        
        has_lessons = False
        for i in range(len(df)):
            time_val = None
            for col_time in [1, 2]:
                if col_time < len(df.columns):
                    val = df.iloc[i, col_time]
                    if isinstance(val, str) and "-" in val and ":" in val:
                        time_val = val
                        break
            
            lesson_val = df.iloc[i, col_index]
            if pd.isna(lesson_val) or str(lesson_val).strip() == "":
                continue
            
            if time_val:
                has_lessons = True
                safe_time = str(time_val).strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                safe_lesson = str(lesson_val).strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                
                text += f"🕒 <b>{safe_time}</b>\n"
                text += f"📖 {safe_lesson}\n\n"

        if not has_lessons:
            return f"📅 <b>Расписание для {group_name}</b>\nНа {date_str} пар нет."
        return text
    except Exception as e:
        logging.error(f"Ошибка чтения Excel: {e}")
        return f"⚠️ Ошибка при чтении файла: {e}"

# ================= ЛОГИКА БОТА =================

async def send_building_selection(chat_id, context):
    """Отправляет сообщение с выбором корпуса."""
    keyboard = [
        [InlineKeyboardButton("пл. Собина, 1", callback_data="sobin")],
        [InlineKeyboardButton("ул. Школьная, 4", callback_data="shkolnaya")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await context.bot.send_message(
        chat_id=chat_id,
        text="Привет! Давай настроим расписание. Выбери корпус:",
        reply_markup=reply_markup
    )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start."""
    chat_id = str(update.effective_chat.id)
    
    # Если группа уже настроена, спрашиваем, хочет ли пользователь изменить настройки
    if chat_id in group_settings:
        current_group = group_settings[chat_id]['group']
        keyboard = [
            [InlineKeyboardButton("Изменить настройки", callback_data="change_settings")],
            [InlineKeyboardButton("Оставить как есть", callback_data="keep_settings")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            f"Бот уже настроен для группы {current_group}.\nХочешь изменить настройки?",
            reply_markup=reply_markup
        )
        return CHOOSING_BUILDING # Переходим в состояние выбора, но с другим сценарием
    
    # Если не настроен, запускаем стандартный выбор
    await send_building_selection(chat_id, context)
    return CHOOSING_BUILDING

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сбрасывает настройки для текущего чата."""
    chat_id = str(update.effective_chat.id)
    
    if chat_id in group_settings:
        del group_settings[chat_id]
        save_json(SETTINGS_FILE, group_settings)
        await update.message.reply_text("Настройки для этой группы сброшены. Чтобы начать заново, отправь /start.")
    else:
        await update.message.reply_text("Настройки не найдены. Отправь /start, чтобы начать.")
        
    return ConversationHandler.END

async def handle_start_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает выбор: изменить настройки или оставить."""
    query = update.callback_query
    await query.answer()
    
    if query.data == "change_settings":
        chat_id = str(update.effective_chat.id)
        if chat_id in group_settings:
            del group_settings[chat_id]
            save_json(SETTINGS_FILE, group_settings)
        
        await query.edit_message_text("Хорошо, давай настроим заново. Выбери корпус:")
        
        keyboard = [
            [InlineKeyboardButton("пл. Собина, 1", callback_data="sobin")],
            [InlineKeyboardButton("ул. Школьная, 4", callback_data="shkolnaya")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text="Выбери корпус:",
            reply_markup=reply_markup
        )
        return CHOOSING_BUILDING
        
    elif query.data == "keep_settings":
        await query.edit_message_text("Хорошо, оставляем текущие настройки.")
        return ConversationHandler.END
        
async def welcome_on_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Срабатывает при добавлении бота в группу."""
    if not update.my_chat_member:
        return

    # Используем логику из официального примера для надежного определения смены статуса
    chat_member_update = update.my_chat_member
    status_change = chat_member_update.difference().get("status")
    old_is_member, new_is_member = chat_member_update.difference().get("is_member", (None, None))

    if status_change is None:
        return

    old_status, new_status = status_change
    
    # Проверяем, был ли бот участником раньше и стал ли им сейчас
    was_member = old_status in [
        ChatMember.MEMBER, ChatMember.OWNER, ChatMember.ADMINISTRATOR
    ] or (old_status == ChatMember.RESTRICTED and old_is_member is True)
    
    is_member = new_status in [
        ChatMember.MEMBER, ChatMember.OWNER, ChatMember.ADMINISTRATOR
    ] or (new_status == ChatMember.RESTRICTED and new_is_member is True)

    # Если бот не был участником и стал им — это добавление в группу
    if not was_member and is_member:
        chat_id = str(update.effective_chat.id)
        chat_type = update.effective_chat.type
        
        # Реагируем только на группы и супергруппы
        if chat_type not in ["group", "supergroup"]:
            return

        logging.info(f"Бот добавлен в новую группу: {chat_id}")
        
        if chat_id not in group_settings:
            await send_building_selection(chat_id, context)
        
async def building_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатываем выбор корпуса и показываем только его группы."""
    query = update.callback_query
    await query.answer()
    
    building_key = query.data
    context.user_data['building'] = building_key
    
    if building_key == "sobin":
        groups_to_show = GROUPS_SOBIN
    elif building_key == "shkolnaya":
        groups_to_show = GROUPS_SHKOLNAYA
    else:
        groups_to_show = []
        
    keyboard = []
    for g in groups_to_show:
        keyboard.append([InlineKeyboardButton(g, callback_data=g)])
    
    keyboard.append([InlineKeyboardButton("⬅️ Назад к выбору корпуса", callback_data="back_to_buildings")])
    
    if not groups_to_show:
        await query.edit_message_text("Для этого корпуса пока не добавлены группы. Обратитесь к администратору.")
        return ConversationHandler.END
        
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        f"Ты выбрал: {BUILDINGS[building_key]}.\nТеперь выбери свою группу:",
        reply_markup=reply_markup
    )
    return CHOOSING_GROUP

async def back_to_buildings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Возвращает пользователя к выбору корпуса."""
    query = update.callback_query
    await query.answer()
    
    keyboard = [
        [InlineKeyboardButton("пл. Собина, 1", callback_data="sobin")],
        [InlineKeyboardButton("ул. Школьная, 4", callback_data="shkolnaya")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        "Выбери корпус:",
        reply_markup=reply_markup
    )
    return CHOOSING_BUILDING

async def group_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сохраняем выбор группы."""
    query = update.callback_query
    await query.answer()
    
    # ЗАЩИТА: Если пришло название корпуса, значит, это не выбор группы, а ошибка
    if query.data in ["sobin", "shkolnaya", "back_to_buildings", "change_settings", "keep_settings"]:
        # Вместо сохранения, просто игнорируем или просим выбрать заново
        # Но лучше вернуть пользователя к выбору корпуса
        logging.warning(f"Получен callback корпуса в group_chosen: {query.data}")
        await query.edit_message_text("Пожалуйста, выбери группу из списка ниже (нажми на кнопку с названием группы).")
        return CHOOSING_GROUP
        
    group_name = query.data
    building_key = context.user_data.get('building') # Безопасно получаем корпус
    
    if not building_key:
        await query.edit_message_text("Ошибка: корпус не выбран. Начни заново с /start.")
        return ConversationHandler.END

    chat_id = str(update.effective_chat.id)
    
    group_settings[chat_id] = {
        'building': building_key,
        'group': group_name
    }
    save_json(SETTINGS_FILE, group_settings)
    
    await query.edit_message_text(
        f"✅ Настройки сохранены!\nКорпус: {BUILDINGS[building_key]}\nГруппа: {group_name}\n\n"
        "Теперь просто напиши `.расписание`, чтобы получить актуальное расписание."
    )
    return ConversationHandler.END

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обрабатывает команду .расписание."""
    if not update.message or not update.message.text:
        return

    text = update.message.text.lower()
    chat_id = str(update.effective_chat.id)
    
    if ".расписание" in text:
        if chat_id not in group_settings:
            await update.message.reply_text("Сначала настрой бота. Отправь команду /start.")
            return

        settings = group_settings[chat_id]
        building = settings['building']
        group = settings['group']
        
        status_msg = await update.message.reply_text("⏳ Собираю расписание...")
        
        schedule_text = await asyncio.to_thread(get_schedule_text, building, group)
        
        await context.bot.send_message(
            chat_id=chat_id,
            text=schedule_text,
            parse_mode='HTML'
        )
        
        await status_msg.delete()

def get_next_study_day():
    """Возвращает дату следующего учебного дня (пропускает сб и вс)."""
    msk_tz = pytz.timezone('Europe/Moscow')
    now = datetime.now(msk_tz)
    
    if now.weekday() == 4:
        next_day = now + timedelta(days=3)
    elif now.weekday() == 5:
        next_day = now + timedelta(days=2)
    elif now.weekday() == 6:
        next_day = now + timedelta(days=1)
    else:
        next_day = now + timedelta(days=1)
        
    return next_day.date()

def is_next_study_day(filename):
    """Проверяет, относится ли файл к следующему учебному дню."""
    try:
        decoded_filename = urllib.parse.unquote(filename)
        date_part = decoded_filename.split('-')[0]
        
        msk_tz = pytz.timezone('Europe/Moscow')
        current_year = datetime.now(msk_tz).year
        file_date = datetime.strptime(f"{date_part}.{current_year}", "%d.%m.%Y").date()
        
        target_date = get_next_study_day()
        
        logging.info(f"Файл: {file_date}, Цель (следующий учебный день): {target_date}")
        return file_date == target_date
    except Exception as e:
        logging.error(f"Ошибка при разборе даты из имени файла {filename}: {e}")
        return False

async def check_for_updates(context: ContextTypes.DEFAULT_TYPE):
    """Фоновая проверка обновлений."""
    msk_tz = pytz.timezone('Europe/Moscow')
    now = datetime.now(msk_tz)
    hour = now.hour
    
    if not (6 <= hour < 22):
        return

    logging.info("Запуск фоновой проверки обновлений...")
    
    unique_buildings = set(s['building'] for s in group_settings.values())
    
    for building in unique_buildings:
        url, filename = get_download_link(building)
        if not url:
            continue
            
        if is_file_updated(url, filename):
            logging.info(f"Файл для {building} ({filename}) обновился (или новый).")
            
            if is_next_study_day(filename):
                logging.info(f"Файл {filename} предназначен на следующий учебный день.")
                
                if download_file(url):
                    for chat_id, settings in group_settings.items():
                        if settings['building'] == building:
                            target_date_str = datetime.strptime(
                                filename.split('-')[0] + f".{now.year}", "%d.%m.%Y"
                            ).strftime("%d.%m")
                            
                            if settings.get('last_notified_date') == target_date_str:
                                logging.info(f"Группа {chat_id} уже получила уведомление за {target_date_str}. Пропускаем.")
                                continue
                            
                            try:
                                text = get_schedule_text(building, settings['group'])
                                await context.bot.send_message(
                                    chat_id=chat_id, 
                                    text=text, 
                                    parse_mode='HTML'
                                )
                                
                                group_settings[chat_id]['last_notified_date'] = target_date_str
                                save_json(SETTINGS_FILE, group_settings)
                                logging.info(f"Уведомление для {chat_id} за {target_date_str} отправлено.")
                            except Exception as e:
                                logging.error(f"Ошибка отправки в {chat_id}: {e}")
            else:
                logging.info(f"Файл {filename} не на следующий учебный день. Уведомление не отправляем.")

# ================= ЗАПУСК =================

def main():
    logging.info("Бот запущен...")
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(ChatMemberHandler(welcome_on_add, ChatMemberHandler.MY_CHAT_MEMBER))

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            CHOOSING_BUILDING: [
                CallbackQueryHandler(handle_start_choice, pattern="^(change_settings|keep_settings)$"),
                CallbackQueryHandler(building_chosen, pattern="^(sobin|shkolnaya)$")
            ],
            CHOOSING_GROUP: [
                # ВАЖНО: Сначала обрабатываем "Назад", чтобы group_chosen его не перехватил
                CallbackQueryHandler(back_to_buildings, pattern="^back_to_buildings$"),
                # Затем уже выбор группы (все остальные callback_data)
                CallbackQueryHandler(group_chosen)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        per_message=False
    )
    app.add_handler(conv_handler)

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    job_queue = app.job_queue
    job_queue.run_repeating(check_for_updates, interval=15*60, first=10)

    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
