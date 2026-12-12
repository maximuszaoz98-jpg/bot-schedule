import pandas as pd
import time
from datetime import datetime
import os
import glob
import asyncio
import urllib.parse
import logging
import subprocess
import sys

from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
# Заменяем Selenium на Playwright
from playwright.sync_api import sync_playwright

# ================= НАСТРОЙКИ =================
BOT_TOKEN = '9112832637:AAGQtZL7TC9YXJwv4bbCqG2-GeAp3s_T2F0' 
GROUP_NAME = 'АВТ-112'    
PAGE_URL = 'https://phystech.pro/студент/расписание/' 
# ============================================

logging.basicConfig(filename='bot.log', level=logging.INFO, format='%(asctime)s - %(message)s')

def get_download_link():
    """Запускает Lightpanda и ищет ссылку через Playwright."""
    logging.info(f"Запускаем Lightpanda и ищем ссылку...")
    
    # Запускаем сервер Lightpanda в фоне
    # В официальном Docker-образе бинарник лежит по пути /bin/lightpanda
    lightpanda_process = subprocess.Popen(
        ["/bin/lightpanda", "serve", "--host", "127.0.0.1", "--port", "9222"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    time.sleep(2) # Даем серверу время запуститься
    
    try:
        with sync_playwright() as p:
            # Подключаемся к Lightpanda через CDP
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()
            
            logging.info(f"Открываем страницу: {PAGE_URL}")
            # Ждем, пока страница загрузится (networkidle - ждем окончания сетевых запросов)
            page.goto(PAGE_URL, wait_until="networkidle", timeout=30000)
            time.sleep(2) # Небольшая пауза на всякий случай
            
            # Ищем все ссылки
            links = page.query_selector_all('a')
            logging.info(f"Найдено ссылок на странице: {len(links)}")
            
            for link in links:
                href = link.get_attribute('href')
                if href and ".xlsx" in href:
                    logging.info(f"УСПЕХ: Найдена ссылка: {href}")
                    filename = href.split('/')[-1] 
                    browser.close()
                    return href, filename
            
            logging.info("Ссылка на .xlsx не найдена.")
            browser.close()
            return None, None
            
    except Exception as e:
        logging.error(f"КРИТИЧЕСКАЯ ОШИБКА при поиске ссылки: {e}")
        return None, None
    finally:
        # Останавливаем Lightpanda
        lightpanda_process.terminate()
        lightpanda_process.wait()

def download_file(url, filename='schedule.xlsx', retries=3):
    """Скачивает файл. Так как Lightpanda не умеет качать файлы как Chrome, 
       мы используем обычный requests. Ссылка уже известна."""
    import requests
    
    if not url:
        logging.error("Ошибка: ссылка пустая (None).")
        return False

    for attempt in range(retries):
        try:
            logging.info(f"Скачиваем файл ({attempt + 1}/{retries})...")
            if os.path.exists(filename):
                os.remove(filename)
            
            # Добавляем заголовки, чтобы сайт не блокировал
            headers = {'User-Agent': 'Mozilla/5.0'}
            response = requests.get(url, headers=headers, timeout=30)
            response.raise_for_status()
            
            with open(filename, 'wb') as f:
                f.write(response.content)
            
            logging.info("Файл успешно скачан.")
            return True
        except Exception as e:
            logging.error(f"Ошибка скачивания: {e}")
            if attempt < retries - 1:
                time.sleep(5)
    return False

def get_schedule_text():
    """Парсит файл и возвращает текст расписания."""
    url, filename = get_download_link()
    
    if not url:
        return "⚠️ Не удалось найти ссылку на файл на сайте."
    if not download_file(url):
        return "⚠️ Не удалось скачать файл."

    date_str = "Дата не определена"
    try:
        decoded_filename = urllib.parse.unquote(filename) 
        name_part = decoded_filename.replace(".xlsx", "") 
        date_str = name_part.replace("-", " (") + ")"     
    except Exception as e:
        logging.error(f"Не удалось расшифровать дату: {e}")

    try:
        df = pd.read_excel('schedule.xlsx', header=None)
        col_index = None
        for row in range(min(5, len(df))):
            for col in range(len(df.columns)):
                if GROUP_NAME in str(df.iloc[row, col]):
                    col_index = col
                    break
            if col_index is not None:
                break
        
        if col_index is None:
            return f"❌ В файле не найдена колонка с группой {GROUP_NAME}."

        text = f"📅 **Расписание для {GROUP_NAME}**\n"
        text += f"🏫 ул. Школьная, 4\n"
        text += f"📆 **На {date_str}**\n\n" 
        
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
                text += f"🕒 **{time_val.strip()}**\n📖 {str(lesson_val).strip()}\n\n"

        if not has_lessons:
            return f"📅 **Расписание для {GROUP_NAME}**\nНа {date_str} пар нет."
        return text
    except Exception as e:
        logging.error(f"Ошибка при чтении файла: {e}")
        return f"⚠️ Ошибка при чтении файла: {e}"

# ================= ЛОГИКА БОТА =================

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return

    text = update.message.text.lower()
    
    if ".расписание" in text:
        chat_id = update.effective_chat.id
        logging.info(f"Получен запрос расписания от {chat_id}")
        
        status_message = await context.bot.send_message(
            chat_id=chat_id, 
            text="⏳ Собираю расписание, подождите 10-15 секунд..."
        )
        
        schedule_text = await asyncio.to_thread(get_schedule_text)
        
        await context.bot.send_message(chat_id=chat_id, text=schedule_text, parse_mode='Markdown')
        
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=status_message.message_id)
        except Exception as e:
            logging.error(f"Не удалось удалить сообщение: {e}")

def main():
    logging.info("Бот запущен и слушает команды в любых чатах...")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.run_polling()

if __name__ == '__main__':
    main()
