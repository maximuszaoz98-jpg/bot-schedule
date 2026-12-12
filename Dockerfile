FROM lightpanda/browser:latest

# ПЕРЕКЛЮЧАЕМСЯ НА ROOT, чтобы получить права на установку
USER root

# Устанавливаем Python
RUN apt-get update && apt-get install -y python3 python3-pip && rm -rf /var/lib/apt/lists/*

# Создаем рабочую папку
WORKDIR /app

# Копируем зависимости и устанавливаем их
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# Копируем код бота
COPY bot.py .

# Запускаем бота
CMD ["python3", "bot.py"]# Используем официальный образ Lightpanda как базу
FROM lightpanda/browser:latest

# Устанавливаем Python (так как нам нужен наш скрипт)
# В образе Lightpanda может не быть Python, поэтому ставим его
RUN apt-get update && apt-get install -y python3 python3-pip && rm -rf /var/lib/apt/lists/*

# Создаем рабочую папку
WORKDIR /app

# Копируем зависимости и устанавливаем их
# Нам больше не нужен selenium! Мы будем использовать playwright
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# Копируем код бота
COPY bot.py .

# Запускаем бота
CMD ["python3", "bot.py"]
