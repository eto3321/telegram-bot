import os
import logging
import asyncio
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
import json

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# Конфигурация из переменных окружения
BOT_TOKEN = os.environ['7652868976:AAEuWpjMkdpIkk_CrIVyzdRq8-xsAABV1HU']
ADMIN_ID = int(os.environ['6879233607'])
SPREADSHEET_ID = os.environ['1OAzaZU2hQ9x25dM4pG5Q9dmDiYODDYaM4_j1YJd0ToU']

# Меню для пользователя
USER_MENU = [
    ["📝 Запрос", "💡 Предложение"],
    ["👥 Клиенты", "🏢 Улучшения офиса"],
    ["❓ Другое"]
]


# Инициализация Google Sheets
def init_google_sheets():
    try:
        # Получаем JSON credentials из переменной окружения
        service_account_json = os.environ['GOOGLE_CREDENTIALS']
        service_account_info = json.loads(service_account_json)

        SCOPES = ['https://www.googleapis.com/auth/spreadsheets']
        creds = Credentials.from_service_account_info(service_account_info, scopes=SCOPES)
        client = gspread.authorize(creds)
        sheet = client.open_by_key(SPREADSHEET_ID).sheet1

        # Заголовки таблицы
        headers = ["ID", "User ID", "Username", "First Name", "Last Name",
                   "Type", "Message", "Timestamp", "Status"]
        if sheet.row_count == 0:
            sheet.append_row(headers)

        logging.info("Google Sheets initialized successfully")
        return sheet
    except Exception as e:
        logging.error(f"Error initializing Google Sheets: {e}")
        return None


# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    menu_markup = ReplyKeyboardMarkup(USER_MENU, resize_keyboard=True)

    welcome_text = f"""
👋 Привет, {user.first_name}!

Выберите тип обращения:
• 📝 Запрос - задать вопрос
• 💡 Предложение - ваши идеи
• 👥 Клиенты - вопросы по клиентам
• 🏢 Улучшения офиса - предложения по работе офиса
• ❓ Другое - все остальное

Просто выберите категорию и напишите сообщение!
    """

    await update.message.reply_text(welcome_text, reply_markup=menu_markup)


# Сохранение сообщения в таблицу
def save_to_sheet(sheet, user_data, message_type, text):
    try:
        # Получаем последний ID
        if sheet.row_count > 1:
            last_id = int(sheet.cell(sheet.row_count, 1).value or 0)
        else:
            last_id = 0

        new_id = last_id + 1
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        row_data = [
            new_id,
            user_data['user_id'],
            user_data.get('username', ''),
            user_data.get('first_name', ''),
            user_data.get('last_name', ''),
            message_type,
            text,
            timestamp,
            "Новое"
        ]

        sheet.append_row(row_data)
        return new_id
    except Exception as e:
        logging.error(f"Error saving to sheet: {e}")
        return None


# Обработка текстовых сообщений
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = update.message.text

    sheet = context.bot_data.get('sheet')
    if not sheet:
        await update.message.reply_text("❌ Ошибка базы данных. Попробуйте позже.")
        return

    # Данные пользователя
    user_data = {
        'user_id': user.id,
        'username': user.username or '',
        'first_name': user.first_name or '',
        'last_name': user.last_name or ''
    }

    # Определяем тип сообщения
    message_types = {
        "📝 Запрос": "Запрос",
        "💡 Предложение": "Предложение",
        "👥 Клиенты": "Клиенты",
        "🏢 Улучшения офиса": "Улучшения офиса",
        "❓ Другое": "Другое"
    }

    if text in message_types:
        # Пользователь выбрал категорию
        context.user_data['awaiting_message'] = message_types[text]
        await update.message.reply_text(
            f"Вы выбрали: {text}\n📝 Теперь напишите ваше сообщение:"
        )
    elif 'awaiting_message' in context.user_data:
        # Пользователь отправил содержание сообщения
        message_type = context.user_data['awaiting_message']
        message_id = save_to_sheet(sheet, user_data, message_type, text)

        if message_id:
            await update.message.reply_text(
                f"✅ Ваше {message_type.lower()} сохранено под номером {message_id}!\n"
                f"Спасибо за обращение! 😊"
            )
            # Уведомление администратору
            admin_text = (
                f"📨 Новое обращение #{message_id}\n"
                f"Тип: {message_type}\n"
                f"От: {user.first_name} (@{user.username or 'нет'})\n"
                f"Сообщение: {text[:100]}..."
            )
            await context.bot.send_message(ADMIN_ID, admin_text)
        else:
            await update.message.reply_text("❌ Ошибка при сохранении. Попробуйте позже.")

        del context.user_data['awaiting_message']
    else:
        # Неизвестная команда
        await update.message.reply_text(
            "🤔 Пожалуйста, сначала выберите категорию из меню ниже:",
            reply_markup=ReplyKeyboardMarkup(USER_MENU, resize_keyboard=True)
        )


# Команда /stats для администратора
async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("❌ У вас нет прав для просмотра статистики.")
        return

    sheet = context.bot_data.get('sheet')
    if not sheet:
        await update.message.reply_text("❌ Ошибка базы данных.")
        return

    try:
        records = sheet.get_all_records()
        total = len(records)

        # Считаем по типам
        types_count = {}
        for record in records:
            msg_type = record.get('Type', 'Неизвестно')
            types_count[msg_type] = types_count.get(msg_type, 0) + 1

        stats_text = "📊 Статистика обращений:\n\n"
        stats_text += f"Всего обращений: {total}\n\n"

        for msg_type, count in types_count.items():
            stats_text += f"{msg_type}: {count}\n"

        await update.message.reply_text(stats_text)

    except Exception as e:
        logging.error(f"Error getting stats: {e}")
        await update.message.reply_text("❌ Ошибка при получении статистики.")


# Основная функция
def main():
    # Проверка обязательных переменных
    required_vars = ['BOT_TOKEN', 'ADMIN_ID', 'SPREADSHEET_ID', 'GOOGLE_CREDENTIALS']
    for var in required_vars:
        if var not in os.environ:
            logging.error(f"Missing required environment variable: {var}")
            return

    # Инициализация Google Sheets
    sheet = init_google_sheets()
    if not sheet:
        logging.error("Failed to initialize Google Sheets")
        return

    # Создаем приложение
    application = Application.builder().token(BOT_TOKEN).build()

    # Сохраняем sheet в bot_data
    application.bot_data['sheet'] = sheet

    # Добавляем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("stats", show_stats))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Запускаем бота
    logging.info("Бот запущен на Railway...")
    application.run_polling()


if __name__ == "__main__":
    main()