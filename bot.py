from __future__ import annotations

import os
import json
import logging
from typing import Dict, List, Any
from dotenv import load_dotenv
from duckduckgo_search import DDGS
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from openai import OpenAI

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('bot.log')
    ]
)
logger = logging.getLogger(__name__)

# Загрузка переменных окружения
load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
XAI_TOKEN = os.getenv("XAI_TOKEN")

# Проверка токенов
if not all([TELEGRAM_TOKEN, XAI_TOKEN]):
    logger.error("Токены не найдены в .env файле!")
    raise ValueError("Укажите TELEGRAM_TOKEN и XAI_TOKEN в .env")

# Инициализация клиента OpenAI
client = OpenAI(
    base_url="https://api.x.ai/v1",
    api_key=XAI_TOKEN,
)

# Функции для базы знаний
def load_knowledge_base() -> List[str]:
    """Загружает базу знаний из файла."""
    try:
        with open('knowledge_base.json', 'r', encoding='utf-8') as f:
            data = json.load(f)
            facts = data.get('facts', [])
            logger.info(f"Загружено {len(facts)} фактов из knowledge_base.json")
            return facts
    except FileNotFoundError:
        logger.warning("Файл knowledge_base.json не найден, создаётся пустой файл.")
        with open('knowledge_base.json', 'w', encoding='utf-8') as f:
            json.dump({"facts": []}, f, ensure_ascii=False)
        return []
    except json.JSONDecodeError:
        logger.error("Ошибка чтения knowledge_base.json.")
        return []

def add_knowledge(fact: str, facts: List[str]) -> List[str]:
    """Добавляет новый факт в список знаний."""
    if fact.strip() and fact not in facts:
        facts.append(fact.strip())
        logger.info(f"Добавлен факт: {fact}")
    return facts

def remove_knowledge(fact: str, facts: List[str]) -> List[str]:
    """Удаляет факт из списка знаний."""
    fact = fact.strip()
    if fact in facts:
        facts.remove(fact)
        logger.info(f"Факт удалён: {fact}")
    else:
        logger.warning(f"Факт не найден в базе знаний: {fact}")
    return facts

def save_knowledge_base(facts: List[str]) -> None:
    """Сохраняет базу знаний в файл."""
    try:
        data = {"facts": facts}
        with open('knowledge_base.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            logger.info(f"База знаний сохранена с {len(facts)} фактами.")
    except Exception as e:
        logger.error(f"Ошибка при сохранении knowledge_base.json: {str(e)}")

# Инициализация базы знаний
KNOWLEDGE_BASE = load_knowledge_base()

# Системный промпт для ИИ
system_prompt = """
Вы — полезный чат-бот, который логически анализирует всю историю переписки, чтобы давать последовательные ответы.
Обязательно используй актуальные данные из поиска в истории сообщений для ответов на вопросы о фактах, организациях или событиях.
Если данные из поиска доступны, основывайся только на них и отвечай подробно, но кратко.
Если данных нет, используй свои знания и базу знаний, предоставленную системой.
Не упоминай процесс поиска, источники или фразы вроде "не знаю" или "уточните".
Всегда учитывай полный контекст разговора.
Отвечай кратко, по делу, на русском языке, без лишних объяснений.
"""

# Хранение истории переписки
histories: Dict[int, Dict[str, Any]] = {}

# Функция веб-поиска
def web_search(query: str) -> str:
    """Выполняет поиск в интернете и кэширует результаты."""
    cache_file = 'search_cache.json'
    try:
        with open(cache_file, 'r') as f:
            cache = json.load(f)
    except FileNotFoundError:
        cache = {}
    if query in cache:
        logger.info(f"Использую кэш для запроса: {query}")
        return cache[query]
    try:
        with DDGS() as ddgs:
            results = [r for r in ddgs.text(query, max_results=3)]
        search_results = json.dumps(results, ensure_ascii=False, indent=2)
        cache[query] = search_results
        with open(cache_file, 'w') as f:
            json.dump(cache, f, ensure_ascii=False)
        logger.info(f"Поиск выполнен для запроса: {query}")
        return search_results
    except Exception as e:
        logger.error(f"Ошибка при поиске: {str(e)}")
        return json.dumps({"error": "Не удалось выполнить поиск."}, ensure_ascii=False)

# Обработчик команды /start
async def send_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработка команды /start: приветственное сообщение."""
    await update.message.reply_text("Привет! Я бот с Grok. Задавай вопросы или используй /learn и /forget для управления базой знаний.")
    logger.info(f"Пользователь {update.effective_user.id} запустил бота.")

# Обработчик команды /learn
async def handle_learn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработка команды /learn для добавления знаний."""
    if not context.args:
        await update.message.reply_text("Использование: /learn <факт>. Например: /learn Земля круглая.")
        return
    fact = ' '.join(context.args)
    global KNOWLEDGE_BASE
    KNOWLEDGE_BASE = add_knowledge(fact, KNOWLEDGE_BASE)
    save_knowledge_base(KNOWLEDGE_BASE)
    await update.message.reply_text(f"Факт добавлен: '{fact}'.")
    logger.info(f"Пользователь {update.effective_user.id} добавил факт: {fact}")

# Обработчик команды /forget
async def handle_forget(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработка команды /forget для удаления факта."""
    if not context.args:
        await update.message.reply_text("Использование: /forget <факт>. Например: /forget Земля круглая.")
        return
    fact = ' '.join(context.args)
    global KNOWLEDGE_BASE
    if fact in KNOWLEDGE_BASE:
        KNOWLEDGE_BASE = remove_knowledge(fact, KNOWLEDGE_BASE)
        save_knowledge_base(KNOWLEDGE_BASE)
        await update.message.reply_text(f"Факт удалён: '{fact}'.")
        logger.info(f"Пользователь {update.effective_user.id} удалил факт: {fact}")
    else:
        await update.message.reply_text(f"Факт '{fact}' не найден.")
        logger.info(f"Пользователь {update.effective_user.id} пытался удалить несуществующий факт: {fact}")

# Обработка текстовых сообщений
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработка текстовых сообщений через API Grok."""
    user_id: int = update.effective_user.id
    chat_id: int = update.effective_chat.id
    user_input: str = update.message.text.strip()
    logger.info(f"Получено сообщение от {chat_id} (user_id: {user_id}): {user_input}")

    # Инициализация истории чата
    if chat_id not in histories:
        histories[chat_id] = {"messages": [{"role": "system", "content": system_prompt}]}

    # Добавляем базу знаний в контекст
    global KNOWLEDGE_BASE
    if KNOWLEDGE_BASE:
        knowledge_text = "Известные факты: " + "; ".join(KNOWLEDGE_BASE)
        histories[chat_id]["messages"].insert(1, {"role": "system", "content": knowledge_text})
        logger.info(f"Добавлены знания для user_id {user_id}: {len(KNOWLEDGE_BASE)} фактов")

    # Проверка необходимости веб-поиска
    need_search = any(word in user_input.lower() for word in [
        "актуальная информация", "последние новости", "найди в интернете", "поиск",
        "что такое", "информация о", "расскажи о", "найди", "поиск по", "детали о",
        "вскс", "спасатели", "корпус спасателей"
    ])

    if need_search:
        logger.info(f"Выполняется поиск для запроса: {user_input}")
        search_results_json = web_search(user_input)
        try:
            results = json.loads(search_results_json)
            if isinstance(results, list):
                extracted_text = "\n".join([f"Источник: {r.get('title', '')}\n{r.get('body', '')}" for r in results if r.get('body')])
            else:
                extracted_text = search_results_json
            histories[chat_id]["messages"].append({"role": "system", "content": f"Актуальные факты: {extracted_text}"})
            logger.info(f"Извлечено из поиска: {extracted_text[:200]}...")
        except json.JSONDecodeError:
            histories[chat_id]["messages"].append({"role": "system", "content": f"Ошибка поиска: {search_results_json}"})

    histories[chat_id]["messages"].append({"role": "user", "content": user_input})
    if len(histories[chat_id]["messages"]) > 20:
        histories[chat_id]["messages"] = histories[chat_id]["messages"][:1] + histories[chat_id]["messages"][-19:]

    messages = histories[chat_id]["messages"]

    # Запрос к API Grok
    models_to_try = ["grok-3-mini", "grok-beta"]
    response_text = "Извините, не удалось получить ответ от API. Проверьте подписку на SuperGrok или X Premium+."

    for model in models_to_try:
        try:
            completion = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.7,
                stream=False
            )
            response_text = completion.choices[0].message.content.strip()
            logger.info(f"Ответ модели {model} для user_id {user_id}: {response_text}")
            break
        except Exception as e:
            logger.error(f"Ошибка для модели {model}: {str(e)}")
            response_text = f"Ошибка: {str(e)}"
            continue
#всксот
    histories[chat_id]["messages"].append({"role": "assistant", "content": response_text})
    await update.message.reply_text(response_text)

# Обработчик ошибок
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработка ошибок бота."""
    logger.error(f"Update {update} caused error {context.error}")
    if update and update.message:
        await update.message.reply_text("Произошла ошибка, попробуйте позже.")

# Главная функция
def main() -> None:
    """Запуск бота."""
    logger.info("Запуск Telegram бота...")
    try:
        app = Application.builder().token(TELEGRAM_TOKEN).build()
        app.add_handler(CommandHandler("start", send_welcome))
        app.add_handler(CommandHandler("learn", handle_learn))
        app.add_handler(CommandHandler("forget", handle_forget))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
        app.add_error_handler(error_handler)
        app.run_polling()
    except Exception as e:
        logger.error(f"Ошибка при запуске бота: {str(e)}")

if __name__ == "__main__":
    main()