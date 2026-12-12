FROM lightpanda/browser:latest

# Переключаемся на root для установки Python и venv
USER root

# Создаем недостающую директорию и устанавливаем Python + venv
RUN mkdir -p /var/lib/apt/lists/partial && \
    apt-get update && apt-get install -y python3 python3-pip python3-venv && \
    rm -rf /var/lib/apt/lists/*

# Создаем рабочую папку
WORKDIR /app

# Создаем виртуальное окружение
RUN python3 -m venv /opt/venv

# Добавляем venv в PATH, чтобы команды python и pip использовали его
ENV PATH="/opt/venv/bin:$PATH"

# Копируем зависимости и устанавливаем их в виртуальное окружение
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копируем код бота
COPY bot.py .

# Запускаем бота (теперь используется python из venv)
CMD ["python", "bot.py"]
