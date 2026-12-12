FROM lightpanda/browser:latest

# Переключаемся на root для установки Python
USER root

# Создаем недостающую директорию и устанавливаем Python
RUN mkdir -p /var/lib/apt/lists/partial && \
    apt-get update && apt-get install -y python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

# Создаем рабочую папку
WORKDIR /app

# Копируем зависимости и устанавливаем их
COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

# Копируем код бота
COPY bot.py .

# Запускаем бота
CMD ["python3", "bot.py"]
