import pandas as pd
import time
from datetime import datetime
import os
import glob
import asyncio
import urllib.parse
import logging

from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager

# ================= НАСТРОЙКИ =================
BOT_TOKEN = '9112832637:AAGQtZL7TC9YXJwv4bbCqG2-GeAp3s_T2F0' 
GROUP_NAME = 'АВТ-112'    
PAGE_URL = 'https://phystech.pro/студент/расписание/' 
# ============================================

# Настройка логирования в файл (на случай, если консоль не показывает вывод)
logging.basicConfig(filename='bot.log', level=logging.INFO, format='%(asctime)s - %(message)s')

def get_download_link():
    """Открывает сайт и находит актуальную ссылку на Excel-файл + имя файла."""
    logging.info(f"Ищем ссылку на сайте...")
    
    chrome_options = Options()
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage") # Важно для Docker
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-plugins")
    chrome_options.add_argument("--blink-settings=imagesEnabled=false") # Не грузить картинки
    chrome_options.add_argument("--single-process") # Снижает потребление памяти
    
    chrome_options.binary_location = "/usr/bin/google-chrome" 
    
    try:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        
        logging.info(f"Открываем страницу: {PAGE_URL}")
        driver.get(PAGE_URL)
        time.sleep(10) # Ждем загрузки
        
        # --- ОТЛАДКА: Выводим HTML страницы в лог ---
        logging.info("=== НАЧАЛО HTML СТРАНИЦЫ ===")
        logging.info(driver.page_source[:2000]) 
        logging.info("=== КОНЕЦ HTML СТРАНИЦЫ ===")
        # ---------------------------------------------

        links = driver.find_elements(By.TAG_NAME, "a")
        logging.info(f"Найдено ссылок на странице: {len(links)}")
        
        for link in links:
            href = link.get_attribute("href")
            if href and ".xlsx" in href:
                logging.info(f"УСПЕХ: Найдена ссылка: {href}")
                filename = href.split('/')[-1] 
                return href, filename
        
        logging.info("Ссылка на .xlsx не найдена среди тегов <a>.")
        return None, None
    except Exception as e:
        logging.error(f"КРИТИЧЕСКАЯ ОШИБКА при поиске ссылки: {e}")
        return None, None
    finally:
        try:
            driver.quit()
        except:
            pass

def download_file(url, filename='schedule.xlsx', retries=3):
    """Скачивает файл по найденной ссылке."""
    if not url:
        logging.error("Ошибка: ссылка пустая (None).")
        return False

    for attempt in range(retries):
        try:
            logging.info(f"Скачиваем файл ({attempt + 1}/{retries})...")
            if os.path.exists(filename):
                os.remove(filename)
            for old_file in glob.glob('schedule*.xlsx'):
                os.remove(old_file)

                chrome_options = Options()
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--no-sandbox")
    # Эти два параметра критически важны для Docker:
    chrome_options.add_argument("--disable-dev-shm-usage") # Использовать диск вместо /dev/shm (маленький размер в Docker)
    chrome_options.add_argument("--disable-gpu")
    # Отключаем лишние функции, чтобы снизить потребление памяти:
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-plugins")
    chrome_options.add_argument("--blink-settings=imagesEnabled=false") # Не грузить картинки (сайту они не нужны)
    chrome_options.add_argument("--single-process") # Запуск в одном процессе (меньше памяти)
    
    chrome_options.binary_location = "/usr/bin/google-chrome" 
            
            download_dir = os.getcwd()
            prefs = {
                "download.default_directory": download_dir,
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "safebrowsing.enabled": True
            }
            chrome_options.add_experimental_option("prefs", prefs)
            
            service = Service(ChromeDriverManager().install())
            driver = webdriver.Chrome(service=service, options=chrome_options)
            driver.get(url)
            time.sleep(5)
            driver.quit()
            
            list_of_files = glob.glob(os.path.join(download_dir, '*.xlsx'))
            if not list_of_files:
                logging.error("Файл не найден после скачивания.")
                return False
                
            latest_file = max(list_of_files, key=os.path.getctime)
            os.rename(latest_file, filename)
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
