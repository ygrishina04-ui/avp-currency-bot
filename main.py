import base64
import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import gspread
import requests
from flask import Flask, request
from google.oauth2.service_account import Credentials


# ============================================================
# НАСТРОЙКИ
# ============================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
TIMEZONE = os.getenv("TIMEZONE", "Asia/Vladivostok")
DB_NAME = os.getenv("DB_NAME", "rates.db")

GOOGLE_CREDENTIALS_JSON = os.getenv("GOOGLE_CREDENTIALS_JSON")
GOOGLE_SPREADSHEET_ID = os.getenv("GOOGLE_SPREADSHEET_ID")
JAPAN_SPREADSHEET_ID = os.getenv("JAPAN_SPREADSHEET_ID")
RATES_SHEET_NAME = os.getenv("RATES_SHEET_NAME", "BOT_КУРСЫ")
BROADCAST_GROUPS_SHEET_NAME = os.getenv("BROADCAST_GROUPS_SHEET_NAME", "BOT_РАССЫЛКА")
LOGISTICS_SNAPSHOT_SHEET_NAME = os.getenv("LOGISTICS_SNAPSHOT_SHEET_NAME", "BOT_СНИМКИ")
BOT_STATE_SHEET_NAME = os.getenv("BOT_STATE_SHEET_NAME", "BOT_СОСТОЯНИЕ")
TEST_BROADCAST_CHAT_ID = os.getenv("TEST_BROADCAST_CHAT_ID")

CLIENTS_SHEET_NAME = os.getenv("JAPAN_CLIENTS_SHEET", "Клиенты")
LOGISTICS_SHEET_NAME = os.getenv("JAPAN_LOGISTICS_SHEET", "Сверка 2.0")

WATCH_INTERVAL_SECONDS = int(os.getenv("JAPAN_WATCH_INTERVAL_SECONDS", "300"))
DISCOUNT_FACTOR = 0.9985  # минус 0,15%

ADMIN_USER_IDS = {
    int(x.strip())
    for x in os.getenv("ADMIN_USER_IDS", "").split(",")
    if x.strip()
}

# Точные заголовки листа «Клиенты»
CLIENT_COLUMN = "Клиент"
TELEGRAM_ID_COLUMN = "Telegram ID чата"

# Точные заголовки листа «Логистика»
CAR_MODEL_COLUMN = "Модель и марка ТС"
BODY_NUMBER_COLUMN = "Номер кузова"

YARD_PLAN_COLUMN = "ПЛАН дата доставки на ярд"
YARD_FACT_COLUMN = "ФАКТ дата доставки на ярд"
CONTAINER_LOADING_FACT_COLUMN = "ФАКТ дата погрузки"
JAPAN_EXIT_PLAN_COLUMN = "ПЛАН выхода из Япония"
JAPAN_EXIT_FACT_COLUMN = "ФАКТ выхода из Японии"
CHINA_KOREA_ARRIVAL_COLUMN = "Дата прибытия в порт перегруза"
CHINA_EXIT_PLAN_COLUMN = "ПЛАН выхода из порта перегруза"
CHINA_EXIT_FACT_COLUMN = "ФАКТ выхода из порта перегруза"
RUSSIA_ARRIVAL_PLAN_COLUMN = "ПЛАН прибытия в РФ"
RUSSIA_ARRIVAL_FACT_COLUMN = "ФАКТ прибытия в РФ"
RELEASE_DATE_COLUMN = "ВЫПУСК ДАТА"

# Все даты, изменения которых отслеживаются.
# Удаление/очистка значения клиенту не отправляется.
TRACKED_COLUMNS = {
    YARD_PLAN_COLUMN: ("Плановая дата доставки на ярд", "plan"),
    YARD_FACT_COLUMN: ("Автомобиль доставлен на ярд", "fact"),
    JAPAN_EXIT_PLAN_COLUMN: ("Плановая дата выхода из Японии", "plan"),
    JAPAN_EXIT_FACT_COLUMN: ("Автомобиль вышел из Японии", "fact"),
    CHINA_KOREA_ARRIVAL_COLUMN: ("Дата прибытия в порт перегруза", "fact"),
    CHINA_EXIT_PLAN_COLUMN: ("Плановая дата выхода из порта перегруза", "plan"),
    CHINA_EXIT_FACT_COLUMN: ("Автомобиль вышел из порта перегруза", "fact"),
    RUSSIA_ARRIVAL_PLAN_COLUMN: ("Плановая дата прибытия в Россию", "plan"),
    RUSSIA_ARRIVAL_FACT_COLUMN: ("Автомобиль прибыл в Россию", "fact"),
    RELEASE_DATE_COLUMN: ("Автомобиль выпущен", "fact"),
    CONTAINER_LOADING_FACT_COLUMN: ("Автомобиль погружен","fact"),
}

# Этапы для ответа по кнопке «Уточнить место дислокации груза».
STAGES = [
    {
        "name": "Ожидается доставка автомобиля на ярд",
        "plan": YARD_PLAN_COLUMN,
        "fact": YARD_FACT_COLUMN,
        "date_label": "Плановая дата доставки на ярд",
    },
    {
        "name": "Ожидается выход из Японии",
        "plan": JAPAN_EXIT_PLAN_COLUMN,
        "fact": JAPAN_EXIT_FACT_COLUMN,
        "date_label": "Плановая дата выхода из Японии",
    },
    {
