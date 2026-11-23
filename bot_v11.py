# -*- coding: utf-8 -*-
"""
ELDORIA: RISE OF KINGDOMS – نسخه‌ی توسعه‌یافته (v14.0 — ABYSS EXTREME / ADVENTURE STORY / ULTRA LOOT)

متغیرهای محیطی:
  BOT_TOKEN        توکن ربات (اجباری)
  ADMIN_IDS        آیدی عددی ادمین‌ها، با کاما جدا شده (اختیاری)
  PROXY_URL        مثلاً socks5://127.0.0.1:1080 (اختیاری)
  DB_PATH          مسیر دیتابیس (پیش‌فرض: game.db)
  STICKER_SETS     نام پک‌های استیکر (با کاما). پیش‌فرض خالی (استیکر تقریباً خاموش)
  STICKER_CHANCE   شانس استیکر (۰ تا ۱، پیش‌فرض 0.06 — خیلی کم)
  AUTO_PROFILE     اگه 0 باشه ربات توضیحات و منوی دستورها رو تنظیم نمی‌کنه
  BOT_CHANNEL      آیدی/یوزرنیم کانال (مثل @mychannel) — توی توضیحات ربات و اجبار عضویت
  REQUIRED_CHANNEL یوزرنیم کانال اجباری (مثل @mychannel) — بدون عضویت بازی نمی‌شه
  REQUIRED_GROUP   یوزرنیم گروه عمومی اجباری (مثل mygroup) — عضویت قابل بررسی است
  REQUIRED_GROUP_INVITE لینک دعوت گروه خصوصی (صرفاً برای نمایش؛ عضویت آن قابل بررسی نیست)

نکته‌ی مهم: برای اینکه ربات کلمه‌های فارسی بدون اسلش ("کار"، "پوینت"، ...) رو توی گروه ببینه،
توی BotFather بزن /setprivacy و Privacy Mode رو Disable کن (یا ربات رو ادمین گروه کن).
"""
import asyncio
import html
import json
from io import BytesIO
import logging
import math
import os
import random
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from urllib.parse import quote

try:
    from telegram import InlineKeyboardButton as _InlineButton
    from telegram import InlineKeyboardMarkup as Markup
    from telegram import Update
    from telegram.error import NetworkError
    from telegram.ext import (Application, CallbackQueryHandler, ChatMemberHandler,
                              ContextTypes, MessageHandler, filters)
except ImportError as _exc:      # نصب نبودن کتابخونه رو با پیام روشن اعلام می‌کنیم
    raise SystemExit("کتابخونه‌ی python-telegram-bot نصب نیست یا قدیمیه.\n"
                     "نصب: pip install -r requirements.txt\n(" + str(_exc) + ")")

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)


class _RedactFormatter(logging.Formatter):
    """توکن ربات را از همه‌ی لاگ‌ها (پیام، traceback و URL خطاهای httpx/urllib) پاک می‌کند."""
    def format(self, record):
        text = super().format(record)
        tok = os.getenv("BOT_TOKEN")
        return text.replace(tok, "<BOT_TOKEN>") if tok else text


for _h in logging.getLogger().handlers:
    _h.setFormatter(_RedactFormatter("%(asctime)s %(levelname)s %(message)s"))


def Btn(text, data=None, url=None):
    """در نسخه‌های جدید python-telegram-bot آرگومان دوم url است، نه callback_data؛ پس صریح می‌دهیم."""
    if url:
        return _InlineButton(text, url=url)
    return _InlineButton(text, callback_data=data)

def _load_dotenv():
    """فایل .env کنار ربات (اگه باشه) رو می‌خونه؛ متغیرهایی که از قبل تنظیم شده‌ن رو عوض نمی‌کنه."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


_load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")
PROXY_URL = os.getenv("PROXY_URL")
DB_PATH = os.getenv("DB_PATH", "game.db")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}

# ======================= تنظیمات بازی (همه قابل تغییر) =======================
WORK_COOLDOWN = 300
ADVENTURE_COOLDOWN = 900
DAILY_COOLDOWN = 20 * 3600
ROB_COOLDOWN = 1800
DUEL_COOLDOWN = 600
DUNGEON_COOLDOWN = 3600
BET_COOLDOWN = 60

CHAT_REWARD = 1
CHAT_COOLDOWN = 90
CHAT_DAILY_CAP = 30

POINT_BASE = 420
POINT_STEP = 30
POINT_MIN = 180
MAX_CITY = 12
CITY_LEVEL_TITLES = {
    1: "دهکده‌ی نوپا", 2: "آبادی", 3: "روستا", 4: "شهرک", 5: "شهر", 6: "شهر آباد",
    7: "شهر باشکوه", 8: "کلان‌شهر", 9: "پایتخت منطقه", 10: "پایتخت سلطنتی",
    11: "امپراتوری", 12: "پادشاهی افسانه‌ای",
}

BANK_RATE = 0.002
BANK_MAX_HOURS = 24
BANK_CAP_PER_LEVEL = 1000

LEVEL_CAP = 30
TRANSFER_FEE = 0.05
TRANSFER_DAILY_PER_LEVEL = 2000   # سقف انتقال روزانه = لول × این عدد
ROB_PROTECT = 1800                # بعد از دزدی، قربانی تا این مدت امنه
DUEL_TTL = 300
DUNGEON_TTL = 1800
SELL_RATIO = 0.5                  # فروش وسیله به چه نسبتی از قیمت خرید
GUILD_CREATE_COST = 500           # هزینه‌ی ساخت انجمن (۰ = رایگان)
GUILD_MAX_MEMBERS = 30
FLOOD_GAP = 0.7                   # حداقل فاصله‌ی بین دو دستور هر کاربر (ثانیه)

MARRY_LEVEL = 8                   # حداقل لول برای ازدواج (هر دو نفر)
MARRY_COST = 2000                 # هزینه‌ی حلقه و مراسم (از خواستگار)
MARRY_TTL = 6 * 3600              # مهلت جواب به خواستگاری
MARRY_BONUS = 5                   # درصد سکه‌ی بیشتر کار برای متاهل‌ها
DIVORCE_COST = 1000
LOVE_COOLDOWN = 12 * 3600         # فاصله‌ی دستور «عشق»

BOSS_HIT_COOLDOWN = 90            # فاصله‌ی دو حمله‌ی هر نفر به غول (ثانیه)
BOSS_TTL = 3 * 3600               # غول چند ساعت می‌مونه تا فرار کنه
BOSS_GAP = (4 * 3600, 8 * 3600)   # فاصله‌ی ظهور غول بعدی (حداقل، حداکثر)
BOSS_POOL_RATIO = 0.5             # مجموع جایزه‌ی سکه = این نسبت × جان غول
BOSS_MIN_PLAYERS = 2              # حداقل بازیکن فعال برای ظهور غول
INVITE_MIN_PLAYERS = 3            # گروه جدید باید حداقل این‌قدر بازیکن با شخصیت داشته باشه
INVITE_REWARD = 1500              # جایزه‌ی سکه‌ی دعوت موفق
INVITE_MAX = 10                   # سقف جایزه‌ی دعوت برای هر نفر

WHEEL_COOLDOWN = 20 * 3600        # فاصله‌ی چرخ شانس رایگان
WHEEL_PAID_BASE = 1000            # هزینه‌ی چرخش اضافه = این + (لول × ۱۰۰)
WHEEL_REVEAL_DELAY = 3.4          # صبر برای تموم شدن انیمیشن ماشین شانس (ثانیه)

try:
    SEASON_DAYS = max(1, int(os.getenv("SEASON_DAYS", "30")))   # طول هر فصل (روز)
except ValueError:
    SEASON_DAYS = 30
SEASON_MIN_PTS = 100              # حداقل امتیاز فصل برای جایزه‌ی مشارکت
MARKET_FEE = 0.05                 # کارمزد بازار (از مبلغ فروش کم می‌شه)
MARKET_MAX_LIST = 5               # حداکثر آگهی فعال هر نفر
MARKET_TTL = 48 * 3600            # مدت اعتبار آگهی
MARKET_PCTS = (80, 100, 125, 150)   # قیمت‌های پیشنهادی به درصدِ قیمت فروشگاه
MARKET_PAGE = 5                   # تعداد آگهی در هر صفحه
FORGE_MAX = 10                    # حداکثر تقویت
FORGE_CHANCE = [100, 95, 90, 80, 70, 60, 50, 40, 30, 20]   # شانس رفتن از +i به +(i+1) (٪)
GOLDEN_FRIDAY = 1.5               # ضریب XP و سکه‌ی کار در جمعه‌ی طلایی (جمعه به وقت ایران)

PET_MAX = 5                       # حداکثر همراه (به‌علاوه‌ی تخم‌های توی دستگاه)
PET_MAX_LEVEL = 30
INCUBATOR_SLOTS = 2               # تعداد تخمِ هم‌زمان توی دستگاه جوجه‌کشی
FEED_COOLDOWN = 4 * 3600          # فاصله‌ی غذا دادن به همراه
PLAY_COOLDOWN = 2 * 3600          # فاصله‌ی بازی با همراه
WORLD_TTL = 48 * 3600             # مدت هر غول جهانی
WORLD_GAP = (4 * 86400, 6 * 86400)   # فاصله تا غول جهانی بعدی (حداقل، حداکثر)
WORLD_HIT_COOLDOWN = 180          # فاصله‌ی دو ضربه‌ی هر نفر به غول جهانی (ثانیه)
WORLD_MIN_PLAYERS = 3             # حداقل بازیکن فعال برای ظهور خودکار غول جهانی

CHEST_TTL = 30 * 60               # مهلت باز کردن صندوق گنج
CHEST_DAILY_MAX = 5               # حداکثر صندوقی که هر نفر در روز می‌تونه باز کنه
CHEST_GAP = (3 * 3600, 6 * 3600)  # فاصله‌ی ظهور صندوق بعدی توی هر گروه
CHEST_MIN_PLAYERS = 2             # حداقل بازیکن فعال (۳ ساعت اخیر) برای ظهور صندوق
REF_WELCOME = 1000                # هدیه‌ی سکه‌ی کسی که با لینک دعوت میاد
REF_REWARD = 2500                 # جایزه‌ی دعوت‌کننده وقتی دوستش به لول ۵ برسه
REF_MAX = 30                      # سقف جایزه‌ی دعوت دوست برای هر نفر

STICKER_SETS = [x.strip() for x in os.getenv("STICKER_SETS", "").split(",") if x.strip()]
try:
    STICKER_CHANCE = float(os.getenv("STICKER_CHANCE", "0.06"))
except ValueError:
    STICKER_CHANCE = 0.06

# کانال و گروه اجباری
# کانال و گروه عمومی بررسی می‌شوند؛ لینک گروه خصوصی صرفاً نمایش داده می‌شود.
REQUIRED_CHANNEL = os.getenv("REQUIRED_CHANNEL", "Eldoria_Adventure").strip().lstrip("@")
REQUIRED_GROUP = os.getenv("REQUIRED_GROUP", "").strip().lstrip("@")  # یوزرنیم عمومی (اگر داشت)
REQUIRED_GROUP_INVITE = os.getenv("REQUIRED_GROUP_INVITE", "https://t.me/+Gxj_L7yfpwE5ZjEx").strip()

UNLOCK_TEXT = {
    2: "ماجراجویی و جایزه‌ی روزانه",
    3: "بانک (سود ساعتی)",
    4: "انتقال پول به دوستان",
    5: "شغل‌ها (کارگر، معدنچی و ...)",
    6: "ماموریت‌های روزانه",
    7: "ارتقای شهر گروه",
    8: "دزدی و ازدواج 💍",
    9: "سرداب (ماجراجویی مرحله‌ای)",
    10: "دوئل",
    12: "شرط‌بندی",
}

# متن تشویقی لول‌آپ (برای حس پیشرفت و جلوگیری از حوصله‌سررفتن)
LEVEL_UP_FLAVOR = {
    1: "اولین قدم‌هات رو توی این سرزمین برداشتی. قوی شو!",
    2: "دیگه تازه‌کار مطلق نیستی. وقت ماجراجوییه!",
    3: "پولتو توی بانک بذار تا سود بگیری. عاقلانه بازی کن.",
    4: "حالا می‌تونی به دوستات کمک کنی. سخاوتمند باش.",
    5: "شغل انتخاب کن و درآمدت رو چند برابر کن!",
    6: "ماموریت‌ها رو انجام بده، جایزه‌شون ارزشش رو داره.",
    7: "شهر گروهت رو ارتقا بده تا همه سود کنن.",
    8: "عشق و دزدی... زندگی واقعی شروع شد 😏",
    9: "سرداب منتظرته. معجون یادت نره!",
    10: "دوئل‌باز شدی. قدرتت رو نشون بده.",
    12: "شرط‌بندی باز شد. با احتیاط قمار کن!",
    15: "دیگه یه جنگجوی واقعی هستی. تجهیزات خفن بخر.",
    20: "اسطوره‌ها از اینجا شروع می‌شن. ادامه بده!",
    25: "پادشاهی نزدیکه. کسی جلودار تو نیست.",
    30: "امپراتور شدی. تمام سرزمین بهت احترام می‌ذاره 👑",
}
CITY_UPGRADE_LEVEL = 7
TITLES = [(1, "تازه‌وارد"), (3, "کارگر"), (5, "ماجراجو"), (8, "جنگجو"), (10, "شوالیه"),
          (13, "فرمانده"), (16, "قهرمان"), (20, "اسطوره"), (25, "پادشاه"), (30, "امپراتور")]

JOBS = {
    "کارگر": (5, "۴+ سکه در هر کار"),
    "معدنچی": (8, "۹+ سکه در هر کار"),
    "نگهبان": (8, "۱۰٪ دفاع بیشتر در برابر دزدی"),
    "تاجر": (10, "پوینت رایگان دو برابر"),
    "راهزن": (10, "۱۰٪ شانس بیشتر در دزدی"),
}
JOB_WORK = {"کارگر": 4, "معدنچی": 9}
JOB_CHANGE_COST = 300

MISSIONS = [  # (ستون، هدف، توضیح، سکه، XP)
    ("work", 6, "۶ بار کار کن", 60, 25),
    ("adv", 2, "۲ بار ماجراجویی کن", 80, 30),
    ("point", 4, "۴ بار پوینت بگیر", 40, 20),
]

# کلید -> (اسم، دسته، قیمت، حداقل لول، قدرت، توضیح)
# سلاح‌های پایه فقط برای جنگجو و نینجا مناسبن؛ جادوگر/شکارچی/کیمیاگر از تجهیزات کلاس خودشون استفاده می‌کنن
ITEMS = {
    "pick1": ("⛏ کلنگ چوبی", "tool", 300, 1, 2, "+۲ سکه در هر کار"),
    "pick2": ("⛏ کلنگ آهنی", "tool", 1500, 3, 5, "+۵ سکه در هر کار"),
    "pick3": ("⛏ کلنگ فولادی", "tool", 6000, 6, 10, "+۱۰ سکه در هر کار"),
    "pick4": ("⛏ کلنگ طلایی", "tool", 20000, 10, 18, "+۱۸ سکه در هر کار"),
    "pick5": ("💎 کلنگ الماسی", "tool", 60000, 15, 30, "+۳۰ سکه در هر کار"),
    # سلاح عمومی (بیشتر مناسب جنگجو/نینجا)
    "weap1": ("🪵 چوب‌دستی", "weapon", 400, 1, 2, "۲٪ شانس پیروزی بیشتر"),
    "weap2": ("🗡 خنجر", "weapon", 1800, 3, 4, "۴٪ شانس پیروزی بیشتر"),
    "weap3": ("⚔️ شمشیر آهنی", "weapon", 7000, 6, 7, "۷٪ شانس پیروزی بیشتر"),
    "weap4": ("🔱 شمشیر فولادی", "weapon", 22000, 10, 11, "۱۱٪ شانس پیروزی بیشتر"),
    "weap5": ("🪓 تبر جنگی", "weapon", 60000, 15, 15, "۱۵٪ شانس پیروزی بیشتر"),
    "weap6": ("🐉 شمشیر اژدها", "weapon", 150000, 20, 20, "۲۰٪ شانس پیروزی بیشتر"),
    # زره عمومی
    "arm1": ("🛡 سپر چوبی", "armor", 500, 1, 5, "۵٪ کاهش خسارت"),
    "arm2": ("🥋 زره چرمی", "armor", 2000, 3, 10, "۱۰٪ کاهش خسارت"),
    "arm3": ("⛓ زره آهنی", "armor", 8000, 6, 18, "۱۸٪ کاهش خسارت"),
    "arm4": ("🛡 زره فولادی", "armor", 25000, 10, 26, "۲۶٪ کاهش خسارت"),
    "arm5": ("🔰 زره میتریل", "armor", 70000, 15, 34, "۳۴٪ کاهش خسارت"),
    "arm6": ("🐲 زره اژدها", "armor", 170000, 20, 42, "۴۲٪ کاهش خسارت"),
    "chm1": ("🍀 طلسم شانس", "charm", 3000, 4, 10, "۱۰٪ جایزه بیشتر"),
    "chm2": ("🧿 طلسم طلایی", "charm", 20000, 10, 20, "۲۰٪ جایزه بیشتر"),
    "chm3": ("👑 تاج سلطنتی", "charm", 100000, 18, 35, "۳۵٪ جایزه بیشتر"),
    "lock": ("🔒 قفل", "misc", 800, 4, 0, "جلوی یک دزدی رو می‌گیره"),
    "potion": ("🧪 معجون", "misc", 1000, 9, 0, "تو سرداب جلوی مرگت رو می‌گیره"),
}
# ---------- تجهیزات ویژه‌ی کلاس و شغل ----------
ITEM_REQ = {}       # کلید -> ("cls", نام کلاس) یا ("job", نام شغل)
ITEM_RARITY = {}    # کلید -> 🟦 نادر / 🟪 حماسی / 🟧 افسانه‌ای


RARITY = {1: ("⚪", "Common", "معمولی"), 2: ("🟩", "Uncommon", "غیرمعمول"), 3: ("🟦", "Rare", "کمیاب"),
          4: ("🟪", "Epic", "حماسی"), 5: ("🟧", "Legendary", "افسانه‌ای"),
          6: ("🟥", "Mythic", "اسطوره‌ای"), 7: ("🌈", "Ultra Rare", "فوق‌کمیاب")}
TIER_OF = {v[0]: k for k, v in RARITY.items()}


def _rarity(lvl):
    return "🟧" if lvl >= 22 else "🟪" if lvl >= 14 else "🟦" if lvl >= 7 else "🟩" if lvl >= 3 else "⚪"


def _gear(key, name, cat, price, lvl, power, req):
    desc = {"tool": f"+{power} سکه در هر کار", "weapon": f"{power}٪ شانس پیروزی بیشتر",
            "armor": f"{power}٪ کاهش خسارت", "charm": f"{power}٪ جایزه بیشتر"}[cat]
    ITEMS[key] = (name, cat, price, lvl, power, desc)
    ITEM_REQ[key] = req
    ITEM_RARITY[key] = _rarity(lvl)


_W = [(5, 6, 4500), (10, 13, 28000), (16, 21, 90000), (24, 30, 320000)]   # (لول، قدرت، قیمت)
_A = [(8, 20, 11000), (18, 44, 140000)]
_C = [(7, 15, 9000), (20, 42, 180000)]
CLASS_GEAR = {
    "warrior": {"weapon": ["⚔️ شمشیر نبرد", "🪓 تبر خون‌ریز", "🔱 نیزه‌ی تندر", "👑 اکسکالیبر"],
                "armor": ["🛡 سپر برجی", "🏰 زره تیتان"], "charm": ["🎖 نشان افتخار", "🦁 قلب شیر"]},
    "mage": {"weapon": ["🪄 عصای شاگرد", "🔮 عصای کریستالی", "⚡ عصای صاعقه", "🌌 عصای کهکشان"],
             "armor": ["🧙 ردای جادوگر", "🌠 ردای ستاره‌ای"], "charm": ["📿 تعویذ مرموز", "📖 کتاب ممنوعه"]},
    "hunter": {"weapon": ["🏹 کمان شکارچی", "🌲 کمان جنگل", "🔥 کمان آتشین", "🦅 کمان سایه‌ی عقاب"],
               "armor": ["🧥 جلیقه‌ی شکارچی", "🐺 پوست گرگ افسانه‌ای"], "charm": ["🪶 پر عقاب", "🐻 چنگال خرس غول‌پیکر"]},
    "ninja": {"weapon": ["🔪 کاتانای شب", "⭐ شوریکن فولادی", "🌑 تیغ سایه", "🩸 کاتانای شبح"],
              "armor": ["🥷 لباس مخفی", "🌫 شنل دود"], "charm": ["🌙 نگین ماه", "🎭 ماسک روح"]},
    "alchemist": {"weapon": ["🧪 قمقمه‌ی اسیدی", "💥 بمب دودزا", "☣️ بطری طاعون", "🌋 اکسیر آتشفشان"],
                  "armor": ["🥼 روپوش آزمایشگاه", "⚗️ زره‌ی شیشه‌ای کیمیا"], "charm": ["💎 سنگ جادو", "🧬 اکسیر جاودانگی"]},
}
for _cls, _parts in CLASS_GEAR.items():
    for _cat, _names in _parts.items():
        _spec = {"weapon": _W, "armor": _A, "charm": _C}[_cat]
        for _i, (_nm, (_lv, _pw, _pr)) in enumerate(zip(_names, _spec), 1):
            _gear(f"{_cls[:3]}_{_cat[0]}{_i}", _nm, _cat, _pr, _lv, _pw, ("cls", _cls))

JOB_GEAR = [  # (کلید، اسم، دسته، لول، قدرت، قیمت، شغل)
    ("kar_t1", "🔨 چکش کارگری", "tool", 6, 8, 5000, "کارگر"),
    ("kar_t2", "🪚 ارّه‌ی برقی", "tool", 12, 20, 35000, "کارگر"),
    ("min_t1", "⛏ کلنگ معدن‌کاو", "tool", 8, 14, 9000, "معدنچی"),
    ("min_t2", "💎 مته‌ی الماس", "tool", 14, 32, 75000, "معدنچی"),
    ("min_t3", "🌋 مته‌ی گدازه", "tool", 22, 55, 280000, "معدنچی"),
    ("neg_a1", "🛡 سپر نگهبان", "armor", 9, 24, 14000, "نگهبان"),
    ("neg_w1", "🔱 نیزه‌ی دروازه‌بان", "weapon", 12, 12, 25000, "نگهبان"),
    ("neg_a2", "🗼 زره‌ی قلعه", "armor", 16, 38, 90000, "نگهبان"),
    ("taj_c1", "💰 کیسه‌ی زر", "charm", 10, 25, 25000, "تاجر"),
    ("taj_c2", "🪙 سکه‌ی کمیاب", "charm", 18, 45, 130000, "تاجر"),
    ("taj_c3", "📜 قرارداد سلطنتی", "charm", 26, 50, 350000, "تاجر"),
    ("rah_w1", "🗡 خنجر راهزن", "weapon", 10, 12, 22000, "راهزن"),
    ("rah_a1", "🧥 شنل راهزن", "armor", 12, 25, 40000, "راهزن"),
    ("rah_w2", "🏴‍☠️ شمشیر دزد دریایی", "weapon", 17, 22, 95000, "راهزن"),
    ("rah_w3", "💀 تبر قرمز", "weapon", 25, 30, 300000, "راهزن"),
]
for _k, _n, _c, _lv, _pw, _pr, _job in JOB_GEAR:
    _gear(_k, _n, _c, _pr, _lv, _pw, ("job", _job))

ITEMS["potion2"] = ("🧪 معجون بزرگ", "misc", 3500, 12, 0,
                    "تو سرداب جلوی مرگت رو می‌گیره و ۶۰ جان برمی‌گردونه (یک‌بار مصرف)")
ITEMS["lock2"] = ("🔐 قفل آهنین", "misc", 2500, 10, 0,
                  "جلوی یک دزدی رو می‌گیره و دزد ۱۲۰ سکه جریمه می‌شه (یک‌بار مصرف)")

# آیتم‌های مخصوص سفیرها (فقط با دعوت به‌دست میان، توی فروشگاه نیستن)
ITEMS["amb1"] = ("📣 نشان سفیر", "charm", 30000, 1, 28, "۲۸٪ جایزه بیشتر — جایزه‌ی ۳ دعوت موفق")
ITEMS["amb2"] = ("👑 تاج سفیر", "charm", 150000, 1, 45, "۴۵٪ جایزه بیشتر — جایزه‌ی ۱۰ دعوت موفق")
ITEM_RARITY["amb1"], ITEM_RARITY["amb2"] = "🟪", "🟧"
ITEMS["champ1"] = ("👑 تاج قهرمان فصل", "charm", 250000, 1, 48, "۴۸٪ جایزه بیشتر — جایزه‌ی نفر اول فصل")
ITEMS["champ2"] = ("🥈 نشان برتر فصل", "charm", 90000, 1, 36, "۳۶٪ جایزه بیشتر — جایزه‌ی نفر دوم و سوم فصل")
ITEMS["road1"] = ("🌠 نشان جاده‌ی فصل", "charm", 60000, 1, 32, "۳۲٪ جایزه بیشتر — جایزه‌ی پله‌ی آخر جاده‌ی فصل")
ITEM_RARITY["champ1"], ITEM_RARITY["champ2"], ITEM_RARITY["road1"] = "🟧", "🟪", "🟪"
ITEMS["egg1"] = ("🥚 تخم معمولی", "misc", 6000, 3, 0,
                 "جوجه‌کشی کن تا یه همراه بده — ۲۰٪ شانس نادر، ۵٪ حماسی یا بهتر")
ITEMS["egg2"] = ("🪺 تخم نادر", "misc", 35000, 10, 0,
                 "همراهش حداقل نادره — ۳۰٪ حماسی، ۵٪ افسانه‌ای")
ITEMS["egg3"] = ("🐲 تخم افسانه‌ای", "misc", 250000, 1, 0,
                 "همراهش حماسی یا افسانه‌ایه (۴۰٪ افسانه‌ای) — فقط از رویدادها")
ITEMS["world1"] = ("🌍 نشان فاتح جهان", "charm", 200000, 1, 42, "۴۲٪ جایزه بیشتر — جایزه‌ی شکست غول جهانی")
ITEM_RARITY["world1"] = "🟧"
HIDDEN_ITEMS = {"amb1", "amb2", "champ1", "champ2", "road1", "egg3", "world1"}
INVITE_MILESTONES = {3: "amb1", 10: "amb2"}

# ---------- غنیمت‌های ویژه‌ی مناطق ماجراجویی و سرداب (غیرقابل‌خرید و غیرقابل‌معامله) ----------
ITEMS["rel1"] = ("🍃 تعویذ جنگل زمزمه", "charm", 4000, 2, 8, "۸٪ جایزه بیشتر — غنیمت ویژه‌ی جنگل زمزمه")
ITEMS["rel2"] = ("💠 سپر کریستالی", "armor", 9000, 5, 16, "۱۶٪ کاهش خسارت — غنیمت ویژه‌ی غارهای کریستال")
ITEMS["rel3"] = ("☠️ خنجر زهرآلود", "weapon", 16000, 9, 13, "۱۳٪ شانس پیروزی بیشتر — غنیمت ویژه‌ی مرداب سمی")
ITEMS["rel4"] = ("🐲 فلس اژدها", "armor", 60000, 13, 34, "۳۴٪ کاهش خسارت — غنیمت ویژه‌ی کوهستان اژدها")
ITEMS["rel5"] = ("🔥 کلنگ آتشین", "tool", 90000, 18, 42, "+۴۲ سکه در هر کار — غنیمت ویژه‌ی بیابان آتشین")
ITEMS["rel6"] = ("🌑 تاج شب‌ابدی", "charm", 220000, 24, 50, "۵۰٪ جایزه بیشتر — غنیمت ویژه‌ی ویرانه‌های شب‌ابدی")
ITEMS["dgn1"] = ("🦴 تبر استخوانی", "weapon", 14000, 9, 13, "۱۳٪ شانس پیروزی بیشتر — غنیمت ویژه‌ی سرداب")
ITEMS["dgn2"] = ("💀 زره‌ی سایه‌ی سرداب", "armor", 45000, 15, 36, "۳۶٪ کاهش خسارت — غنیمت ویژه‌ی سرداب")
ITEM_RARITY.update({"rel1": "🟩", "rel2": "🟦", "rel3": "🟦", "rel4": "🟪", "rel5": "🟪", "rel6": "🟧",
                    "dgn1": "🟦", "dgn2": "🟪"})
HIDDEN_ITEMS |= {"rel1", "rel2", "rel3", "rel4", "rel5", "rel6", "dgn1", "dgn2"}
for _k, _v in ITEMS.items():
    if _k not in ITEM_RARITY:
        ITEM_RARITY[_k] = _rarity(_v[3])
ITEM_RARITY.update({"lock": "⚪", "potion": "⚪", "lock2": "🟩", "potion2": "🟩",
                    "egg1": "⚪", "egg2": "🟦", "egg3": "🟪"})
FOUND_SELL_RATIO = 0.02   # فروش آیتم‌های پیداشده از غنیمت (جلوگیری از تورم)

# ---------- v14: آیتم‌های Mythic و Ultra Rare (غیرقابل‌خرید و غیرقابل‌معامله؛ فقط از باس/صندوق افسانه‌ای/مخفی‌ها) ----------
# سقف قدرت عمداً فقط کمی بالاتر از بهترین تجهیزات فعلی است تا اقتصاد و تعادل بازی نشکند:
#   سلاح ≤ ۳۶ (فعلی ۳۰) • زره ≤ ۵۰ (فعلی ۴۴) • طلسم ≤ ۵۵ (فعلی ۵۰) • ابزار ≤ ۵۸ (فعلی ۵۵)
ULTRA_CAPS = {"weapon": 36, "armor": 50, "charm": 55, "tool": 58}
ULTRA_ITEMS = []          # کلیدهای تمام آیتم‌های جدید (برای تست و پول‌ساز نبودن)
ULTRA_TIERS = {6, 7}
ABYSS_SIGNATURE = {10: "abs10", 20: "abs20", 30: "abs30", 40: "abs40", 50: "abs50"}   # جایزه‌ی تضمینی بار اول
ABYSS_MYTHIC = {10: "abm10", 20: "abm20", 30: "abm30", 40: "abm40", 50: "abm50"}      # شانسی (نبرد مجدد)
ZONE_ULTRA = {1: "zu1", 2: "zu2", 3: "zu3", 4: "zu4", 5: "zu5", 6: "zu6"}
CLASS_ULTRA = {"warrior": "cu_war", "mage": "cu_mag", "hunter": "cu_hun", "ninja": "cu_nin", "alchemist": "cu_alc"}
GENERIC_ULTRA = ["gu1", "gu2", "gu3"]


def _ultra(key, name, cat, lvl, power, tier, lore, req=None, price=None):
    desc = {"tool": f"+{power} سکه در هر کار", "weapon": f"{power}٪ شانس پیروزی بیشتر",
            "armor": f"{power}٪ کاهش خسارت", "charm": f"{power}٪ جایزه بیشتر"}[cat]
    assert power <= ULTRA_CAPS[cat], f"{key}: قدرت بیش از سقف تعادل"
    ITEMS[key] = (name, cat, price or power * 8000, lvl, power, f"{desc} — {lore}")
    ITEM_RARITY[key] = RARITY[tier][0]
    if req:
        ITEM_REQ[key] = req
    HIDDEN_ITEMS.add(key)
    ULTRA_ITEMS.append(key)


# امضای باس‌های پرتگاه (جایزه‌ی تضمینی نخستین شکست)
_ultra("abs10", "🪨 گرز سنگ‌خوار", "weapon", 9, 24, 4, "امضای نگهبان طبقه‌ی ۱۰")
_ultra("abs20", "⚙️ زره‌ی پادشاه آهنین", "armor", 14, 40, 4, "امضای نگهبان طبقه‌ی ۲۰")
_ultra("abs30", "🌑 شنل سایه‌بلع", "charm", 19, 42, 4, "امضای نگهبان طبقه‌ی ۳۰")
_ultra("abs40", "🐉 چنگال اژدهای تباهی", "weapon", 24, 33, 5, "امضای نگهبان طبقه‌ی ۴۰")
_ultra("abs50", "👑 تاج امپراتور پرتگاه", "charm", 29, 52, 5, "امضای نگهبان طبقه‌ی ۵۰")
# نسخه‌ی اسطوره‌ای باس‌ها (فقط شانسی، از نبرد مجدد نگهبان‌ها)
_ultra("abm10", "💠 قلب کوه‌شکن", "tool", 9, 58, 6, "تکه‌ای از قلبِ سنگ‌خوار؛ هر ضربه‌ی کلنگ را سنگین‌تر می‌کند")
_ultra("abm20", "🔱 نیزه‌ی ذوب‌شده", "weapon", 14, 34, 6, "آهنِ مذاب هنوز در رگ‌هایش می‌جوشد")
_ultra("abm30", "🕳 ردای بلعنده", "armor", 19, 48, 6, "هر ضربه در تاریکی‌اش گم می‌شود")
_ultra("abm40", "🔥 فلس تباهی", "armor", 24, 50, 6, "فلسی که آتشِ اژدها هم نتوانست ذوبش کند")
_ultra("abm50", "💔 قلب پرتگاه", "charm", 29, 55, 7, "قلبِ تپنده‌ی خودِ پرتگاه — شاید تنها یکی از آن‌ها در این سرزمین باشد")
# اسلحه‌ی منحصربه‌فرد هر کلاس (فقط همان کلاس می‌تواند استفاده کند)
_ultra("cu_war", "🌞 شمشیر خورشیدشکاف", "weapon", 22, 36, 7, "شمشیری که روزی آسمان را شکافت", ("cls", "warrior"))
_ultra("cu_mag", "🌠 عصای ستاره‌ی مرگ", "weapon", 22, 36, 7, "ستاره‌ای که در سینه‌اش خاموش نمی‌شود", ("cls", "mage"))
_ultra("cu_hun", "🏹 کمان بادهای فراموش", "weapon", 22, 36, 7, "تیرهایش پیش از رها شدن به هدف می‌رسند", ("cls", "hunter"))
_ultra("cu_nin", "🌘 تیغ کسوف", "weapon", 22, 36, 7, "تیغی که سایه را هم می‌برد", ("cls", "ninja"))
_ultra("cu_alc", "🧫 اکسیر ناب پایان", "weapon", 22, 36, 7, "آخرین قطره‌ی یک آزمایشِ ممنوعه", ("cls", "alchemist"))
# غنیمت مخفی مناطق ماجراجویی
_ultra("zu1", "🌳 تاج قلب جنگل", "charm", 2, 24, 6, "درختان کهن آن را فقط به مسافرِ شایسته می‌بخشند")
_ultra("zu2", "💎 سپر قلب بلور", "armor", 5, 32, 6, "هزار انعکاس نور در آن زندانی است")
_ultra("zu3", "🐍 نیش ملکه‌ی مرداب", "weapon", 9, 24, 6, "زهرش هنوز تازه است")
_ultra("zu4", "🏔 زره‌ی استخوان اژدها", "armor", 13, 42, 6, "از استخوانِ اژدهایی که هرگز نمرد")
_ultra("zu5", "🏜 عصای سراب", "tool", 18, 50, 6, "راه را به گنج‌های دفن‌شده نشان می‌دهد")
_ultra("zu6", "🌌 نگین شب‌ابدی", "charm", 24, 55, 7, "ستاره‌ای که در آسمان ویرانه‌ها نمی‌درخشید")
# غنیمت‌های افسانه‌ای عمومی
_ultra("gu1", "👁 نشان فرمانروای گمشده", "charm", 20, 52, 7, "نشانِ پادشاهی که نامش از تاریخ پاک شد")
_ultra("gu2", "🌌 زره‌ی کهکشان‌ساز", "armor", 20, 50, 7, "از غبارِ ستارگانی که مرده‌اند")
_ultra("gu3", "⚡ تیغ آخرالزمان", "weapon", 20, 35, 7, "هر ضربه‌اش پایانِ یک افسانه است")
ULTRA_LORE_LINES = [
    "✨ زمان برای لحظه‌ای ایستاد... چیزی از دوران‌های فراموش‌شده در دستانت می‌درخشید.",
    "🌌 افسانه‌ها درست می‌گفتند؛ این گنج واقعی بود و حالا تنها مال توست.",
    "👁 حتی تاریکی هم کنار رفت تا این غنیمت را ببینی.",
    "🔥 دستانت می‌لرزد؛ کمتر کسی در این سرزمین چنین چیزی دیده است.",
]

# ---------- نژادها ----------
# کلید: (ایموجی، نام، نام انگلیسی، مزیت، محدودیت، modifierها)
RACES = {
    "human": ("🧑", "انسان", "Human", "+۸٪ XP در همه‌ی فعالیت‌ها", "−۳٪ سکه‌ی غنیمت ماجراجویی",
              {"xp": 1.08, "adv_loot": 0.97}),
    "elf": ("🧝", "الف", "Elf", "+۶٪ شانس پیروزی در ماجراجویی و +۸٪ شانس غنیمت کمیاب", "−۱۰٪ سکه‌ی کار",
            {"adv_win": 0.06, "rare": 0.08, "work": 0.90}),
    "dwarf": ("⛏", "دورف", "Dwarf", "+۱۰٪ سکه‌ی کار و ۱۰٪ کاهش خسارت در ماجراجویی/سرداب", "−۴٪ شانس پیروزی در ماجراجویی",
              {"work": 1.10, "def": 0.10, "adv_win": -0.04}),
    "delf": ("🌑", "الف تاریک", "Dark Elf", "+۱۲٪ آسیب به غول‌ها، +۵٪ شانس دزدی، +۲ قدرت دوئل", "−۸٪ XP و −۸٪ سکه‌ی کار",
             {"dmg": 1.12, "rob": 0.05, "duel": 2, "xp": 0.92, "work": 0.92}),
}
_RACE_MULT_KEYS = ("xp", "work", "adv_loot", "dmg")

# ---------- شهرت دائمی ----------
FAME_TITLES = [(0, "ناشناس"), (50, "شناخته‌شده"), (150, "نام‌آشنا"), (400, "محبوب مردم"), (900, "قهرمان شهر"),
               (1800, "نام‌آور"), (3500, "افسانه‌ی زنده"), (7000, "اسطوره‌ی الدوریا")]

# ---------- متن‌های رنگارنگ ----------
WORK_STORIES = {
    "": ["📦 توی بازار شهر بار حمل کردی و تاجرها کلی انعام دادن!",
         "🌾 مزرعه‌ی ارباب رو شخم زدی و عرق ریختی!",
         "🔥 تو کارگاه آهنگری چکش زدی و شمشیر ساختی!",
         "🏗 دیوار قلعه رو با بقیه تعمیر کردی!",
         "🐎 اسب‌های اصطبل سلطنتی رو شستی و براق کردی!"],
    "کارگر": ["🏗 ساعت‌ها آجر جابه‌جا کردی و برج تازه‌ای بالا رفت!", "🪵 چوب‌های جنگل رو بریدی و به کارگاه رسوندی!"],
    "معدنچی": ["⛏ تو عمق معدن یه رگه‌ی درخشان طلا پیدا کردی!", "💎 بین سنگ‌ها یه تیکه سنگ قیمتی کشف کردی!"],
    "نگهبان": ["🛡 تا صبح دروازه‌ی شهر رو نگهبانی دادی و هیچ دزدی رد نشد!", "🗼 از برج دیده‌بانی یه گروه مشکوک رو لو دادی!"],
    "تاجر": ["💰 یه معامله‌ی پرسود بستی و کیسه‌ت سنگین شد!", "🐪 کاروان ادویه رو سالم به مقصد رسوندی!"],
    "راهزن": ["🏴‍☠️ یه کاروان بی‌دفاع رو غافلگیر کردی!", "🌙 نصف شب از انبار یه تاجر ثروتمند رد شدی!"],
}
ADV_WIN = ["🐉 اژدهای آتشین رو شکست دادی و روی گنجش نشستی!",
           "💎 یه غار پر از جواهر پیدا کردی!",
           "🏴‍☠️ گنج دزدان دریایی رو کشف کردی!",
           "🗝 صندوق گمشده‌ی پادشاه قدیمی رو باز کردی!",
           "🧙 جادوگر پیر ازت راضی شد و پاداش داد!",
           "🏰 قلعه‌ی ارواح رو تسخیر کردی!"]
ADV_LOSE = ["☠️ تو جنگل تاریک گم شدی و دزدها گیرت انداختن!",
            "🐺 گرگ‌های وحشی بهت حمله کردن و فرار کردی!",
            "🌋 تو غار آتشفشانی غافلگیر شدی!",
            "🕸 عنکبوت‌های غول‌پیکر تو تار گیرت انداختن!",
            "👻 روح‌های سرگردان ازت باج گرفتن!"]
LOVE_LINES = ["💞 {a} برای {b} یه دسته گل رز چید 🌹 و {b} از خوشحالی پرواز کرد!",
              "🥰 {a} و {b} زیر نور ماه قدم زدن و دل‌هاشون رو بهم دادن 🌙",
              "💌 {a} یه نامه‌ی عاشقانه برای {b} نوشت و قلب {b} لرزید!",
              "🍷 {a} و {b} یه شام رمانتیک خوردن 🕯 و کلی خندیدن!",
              "💍 {a} دوباره به {b} گفت «دوستت دارم» و عشقشون قوی‌تر شد!"]

# رویداد -> ایموجی‌های مناسب برای انتخاب استیکر
EVENT_EMOJI = {
    "welcome": ["🎉", "⚔️", "🔥", "🤩"], "start": ["👋", "🤩", "😍"], "created": ["🎉", "🥳", "😎"],
    "levelup": ["🏆", "🎉", "🤩", "🥳"], "daily": ["🎁", "😍", "🤗"], "work": ["💪", "😎", "🔨"],
    "point": ["⭐", "🤩", "😊"], "win": ["😎", "🏆", "🔥", "🤑"], "lose": ["😭", "💔", "😢", "😱"],
    "duel": ["⚔️", "🔥", "😎"], "profile": ["😎", "👑", "🔥"], "love": ["😍", "❤️", "🥰", "💞"],
    "marry": ["💍", "😍", "🥰", "🎉"], "divorce": ["💔", "😭", "😢"],
    "achievement": ["🏆", "🎉", "🤩", "🥳"], "wheel": ["🎉", "🤑", "😍"],
    "chest": ["🤑", "🎉", "😍"], "tutorial": ["🎉", "🥳", "🤩"], "fal": ["🤩", "😍", "🥰"],
    "pet": ["😍", "🥰", "🤗"], "hatch": ["🥳", "🎉", "😍"], "world": ["😱", "🔥", "💪"],
    "worldwin": ["🏆", "🎉", "🥳", "😎"],
    "season": ["🏆", "🎉", "🥳", "🤩"], "forge": ["🔥", "😎", "💪"], "market": ["🤑", "😎", "🤝"],
    "boss": ["😱", "🔥", "😈"], "bosswin": ["🏆", "🎉", "🥳", "😎"], "bossfail": ["😭", "😢", "💔"],
}

CATEGORIES = {"tool": "⛏ ابزار کار", "weapon": "⚔️ سلاح", "armor": "🛡 زره و سپر",
              "charm": "🍀 طلسم", "misc": "🧰 متفرقه"}
SLOTS = ("tool", "weapon", "armor", "charm")
SLOT_LABELS = {"tool": "⛏ ابزار", "weapon": "⚔️ سلاح", "armor": "🛡 زره", "charm": "🍀 طلسم"}
CONSUMABLE_MAX = 10
ENEMIES = ["اسکلت", "عنکبوت غول‌پیکر", "گابلین", "خفاش‌های وحشی", "نگهبان سنگی", "روح سرگردان"]

# کلاس‌ها: (عنوان، توضیح)
CLASSES = {
    "warrior": ("⚔️ جنگجو", "+۵ قدرت در دوئل و ۵٪ کاهش خسارت (ماجراجویی/سرداب)"),
    "mage": ("🔮 جادوگر", "+۱ XP اضافه در هر فعالیت"),
    "hunter": ("🏹 شکارچی", "+۲ سکه اضافه در هر کار"),
    "ninja": ("🥷 نینجا", "+۵٪ شانس دزدی و ۲۵٪ شانس فرار از جریمه"),
    "alchemist": ("⚗️ کیمیاگر", "۲۰٪ تخفیف مصرفی‌ها و معجون قوی‌تر (جان ۴۰ به‌جای ۲۵)"),
}
GENDERS = {"m": "👨 مرد", "f": "👩 زن"}
# کلاس مخفی قوی‌تر: توضیحش توی CLASSES همون قبلی می‌مونه، ولی بونوس‌های پنهان زیر رو داره
HIDDEN_CLASS = "hunter"
HIDDEN_MULT = 1.08   # +۸٪ سکه‌ی کار و XP
HIDDEN_DUEL = 2      # +۲ قدرت دوئل

# ارقام فارسی/عربی -> انگلیسی، و ي/ك عربی -> ی/ک فارسی
NORMALIZE = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك",
                          "01234567890123456789یک")
NAME_RE = re.compile(r"[\w\u200c ]{2,16}")
GUILD_NAME_RE = re.compile(r"[\w\u200c ]{3,24}")

# ============================== بکاپ تلگرامی و بازیابی خودکار ==============================
# روی هاست‌هایی که دیسک موقت دارن (ری‌استارت = پاک‌شدن فایل‌ها) دیتابیس از روی آخرین بکاپ پین‌شده‌ی
# چت ادمین خودکار برمی‌گرده. راه‌حل اصلی همچنان دیسک دائمی (Volume) و تنظیم DB_PATH هست.
TG_API_BASE = os.getenv("TG_API_BASE", "https://api.telegram.org")
BACKUP_PREFIX = "eldoria_backup_"
_RESTORED_AT_BOOT = None


def _tg_http(url, data=None, timeout=60):
    import urllib.parse
    import urllib.request
    if PROXY_URL and PROXY_URL.lower().startswith(("socks4://", "socks5://", "socks5h://")):
        # urllib.ProxyHandler از SOCKS پشتیبانی نمی‌کند؛ مسیر بکاپ را با همان نوع پراکسی سازگار می‌کنیم.
        import httpx
        with httpx.Client(proxy=PROXY_URL, timeout=timeout) as client:
            response = client.post(url, data=data) if data else client.get(url)
            response.raise_for_status()
            return response.content
    handlers = []
    if PROXY_URL:
        handlers.append(urllib.request.ProxyHandler({"https": PROXY_URL, "http": PROXY_URL}))
    opener = urllib.request.build_opener(*handlers)
    body = urllib.parse.urlencode(data).encode() if data else None
    with opener.open(urllib.request.Request(url, data=body), timeout=timeout) as r:
        return r.read()


def backup_chat_id():
    v = os.getenv("BACKUP_CHAT_ID", "").strip()
    if v.lstrip("-").isdigit():
        return int(v)
    return min(ADMIN_IDS) if ADMIN_IDS else None


def unpack_backup(raw):
    import gzip
    return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw


def validate_db_file(path):
    """(سالم؟، تعداد قهرمان‌ها) — فایل بکاپ قبل از جایگزینی حتماً بررسی می‌شه."""
    try:
        c = sqlite3.connect(path)
        try:
            ok = c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            n = c.execute("SELECT COUNT(*) FROM users WHERE cls<>''").fetchone()[0]
        finally:
            c.close()
        return ok, n
    except Exception:
        return False, 0


def try_auto_restore():
    """اگه فایل دیتابیس وجود نداره (دیسک پاک شده)، آخرین بکاپ پین‌شده‌ی چت ادمین رو برمی‌گردونه."""
    global _RESTORED_AT_BOOT
    if DB_PATH == ":memory:" or (os.path.isfile(DB_PATH) and os.path.getsize(DB_PATH) > 0):
        return False
    chat = backup_chat_id()
    if not TOKEN or not chat:
        return False
    try:
        info = json.loads(_tg_http(f"{TG_API_BASE}/bot{TOKEN}/getChat", {"chat_id": chat}))
        doc = ((info.get("result") or {}).get("pinned_message") or {}).get("document") or {}
        if not doc.get("file_id") or not str(doc.get("file_name", "")).startswith(BACKUP_PREFIX):
            logging.warning("بازیابی خودکار: بکاپ پین‌شده‌ای توی چت ادمین پیدا نشد.")
            return False
        f = json.loads(_tg_http(f"{TG_API_BASE}/bot{TOKEN}/getFile", {"file_id": doc["file_id"]}))
        raw = _tg_http(f"{TG_API_BASE}/file/bot{TOKEN}/{f['result']['file_path']}", timeout=180)
        folder = os.path.dirname(os.path.abspath(DB_PATH))
        os.makedirs(folder, exist_ok=True)
        tmp = DB_PATH + ".restore.tmp"
        with open(tmp, "wb") as fh:
            fh.write(unpack_backup(raw))
        ok, n = validate_db_file(tmp)
        if not ok or n < 1:
            os.remove(tmp)
            logging.error("بازیابی خودکار: فایل بکاپ معتبر نبود؛ دست‌نخورده رد شد.")
            return False
        os.replace(tmp, DB_PATH)
        _RESTORED_AT_BOOT = (doc.get("file_name"), n)
        logging.warning("دیتابیس از بکاپ پین‌شده‌ی تلگرام بازیابی شد: %s (%d قهرمان)", doc.get("file_name"), n)
        return True
    except Exception:
        logging.exception("بازیابی خودکار ناموفق بود")
        return False


try_auto_restore()

# ============================== دیتابیس ==============================
db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)  # autocommit
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA busy_timeout=5000")


def backup_before_migrations():
    """Snapshot an existing database before CREATE/ALTER migrations run."""
    if DB_PATH == ":memory:" or not os.path.isfile(DB_PATH) or os.path.getsize(DB_PATH) == 0:
        return False
    tmp_path = DB_PATH + ".pre_migration.tmp"
    dst = None
    try:
        dst = sqlite3.connect(tmp_path)
        with dst:
            db.backup(dst)
        dst.close()
        dst = None
        os.replace(tmp_path, DB_PATH + ".pre_migration.bak")
        logging.info("Pre-migration database backup completed: %s.pre_migration.bak", DB_PATH)
        return True
    except Exception as exc:
        logging.exception("Pre-migration backup failed")
        raise RuntimeError("از دیتابیس قبل از مهاجرت نسخه پشتیبان گرفته نشد؛ برای جلوگیری از ریسک، ربات اجرا نشد.") from exc
    finally:
        if dst is not None:
            dst.close()
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            logging.warning("Could not remove temporary pre-migration backup: %s", tmp_path)


backup_before_migrations()
db.executescript("""
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '', coins INTEGER NOT NULL DEFAULT 100);
CREATE TABLE IF NOT EXISTS items(
    user_id INTEGER, item TEXT, qty INTEGER DEFAULT 0, PRIMARY KEY(user_id, item));
CREATE TABLE IF NOT EXISTS cities(chat_id INTEGER PRIMARY KEY, level INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS last_point(
    user_id INTEGER, chat_id INTEGER, ts REAL, PRIMARY KEY(user_id, chat_id));
CREATE TABLE IF NOT EXISTS global_point_cooldown(user_id INTEGER PRIMARY KEY, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS banned(user_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS bank(
    user_id INTEGER PRIMARY KEY, amount INTEGER DEFAULT 0, ts REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS daily_stats(
    user_id INTEGER, day TEXT, work INTEGER DEFAULT 0, adv INTEGER DEFAULT 0,
    point INTEGER DEFAULT 0, claimed TEXT DEFAULT '', PRIMARY KEY(user_id, day));
CREATE TABLE IF NOT EXISTS equipped(
    user_id INTEGER NOT NULL, slot TEXT NOT NULL, item TEXT NOT NULL,
    PRIMARY KEY(user_id, slot));
CREATE TABLE IF NOT EXISTS friends(
    a INTEGER NOT NULL, b INTEGER NOT NULL, since REAL NOT NULL,
    PRIMARY KEY(a, b), CHECK(a < b));
CREATE TABLE IF NOT EXISTS friend_requests(
    from_id INTEGER NOT NULL, to_id INTEGER NOT NULL, chat_id INTEGER NOT NULL DEFAULT 0,
    ts REAL NOT NULL, PRIMARY KEY(from_id, to_id));
CREATE TABLE IF NOT EXISTS guilds(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    owner_id INTEGER NOT NULL, created REAL NOT NULL, description TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS guild_members(
    user_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL,
    role TEXT NOT NULL DEFAULT 'member', joined REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_guild_members_guild ON guild_members(guild_id);
CREATE TABLE IF NOT EXISTS guild_invites(
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
    inviter_id INTEGER NOT NULL, invitee_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', created REAL NOT NULL, expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_guild_invites_user ON guild_invites(invitee_id, status, expires);
CREATE TABLE IF NOT EXISTS guild_requests(
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', created REAL NOT NULL, decided REAL NOT NULL DEFAULT 0,
    UNIQUE(guild_id, user_id));
CREATE INDEX IF NOT EXISTS idx_guild_requests_pending ON guild_requests(guild_id, status, created);
CREATE TABLE IF NOT EXISTS city_resources(
    chat_id INTEGER PRIMARY KEY, wood INTEGER NOT NULL DEFAULT 0, stone INTEGER NOT NULL DEFAULT 0,
    iron INTEGER NOT NULL DEFAULT 0, coins INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS city_buildings(
    chat_id INTEGER NOT NULL, building TEXT NOT NULL, level INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(chat_id, building));
CREATE TABLE IF NOT EXISTS city_contributions(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, wood INTEGER NOT NULL DEFAULT 0,
    stone INTEGER NOT NULL DEFAULT 0, iron INTEGER NOT NULL DEFAULT 0, coins INTEGER NOT NULL DEFAULT 0,
    updated REAL NOT NULL DEFAULT 0, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS city_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_city_log_chat ON city_log(chat_id, id DESC);
CREATE TABLE IF NOT EXISTS city_profiles(
    chat_id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '', motto TEXT NOT NULL DEFAULT '',
    specialty TEXT NOT NULL DEFAULT '', renown INTEGER NOT NULL DEFAULT 0,
    founder_id INTEGER NOT NULL DEFAULT 0, founded_at REAL NOT NULL DEFAULT 0,
    completed_projects INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS city_projects(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, project_key TEXT NOT NULL,
    title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', resource TEXT NOT NULL,
    goal INTEGER NOT NULL, progress INTEGER NOT NULL DEFAULT 0,
    reward_renown INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active',
    started_at REAL NOT NULL, completed_at REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_city_projects_active ON city_projects(chat_id, status, id DESC);
CREATE TABLE IF NOT EXISTS city_achievements(
    chat_id INTEGER NOT NULL, achievement_key TEXT NOT NULL, unlocked_at REAL NOT NULL,
    PRIMARY KEY(chat_id, achievement_key));
CREATE TABLE IF NOT EXISTS duel_requests(
    id INTEGER PRIMARY KEY AUTOINCREMENT, challenger INTEGER NOT NULL, target INTEGER NOT NULL,
    stake INTEGER NOT NULL, chat_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
    created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dungeon_runs(
    user_id INTEGER PRIMARY KEY, stage INTEGER NOT NULL, hp INTEGER NOT NULL,
    loot INTEGER NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS marriages(
    a INTEGER NOT NULL, b INTEGER NOT NULL, since REAL NOT NULL,
    PRIMARY KEY(a, b), CHECK(a < b));
CREATE TABLE IF NOT EXISTS marriage_requests(
    from_id INTEGER NOT NULL, to_id INTEGER NOT NULL, chat_id INTEGER NOT NULL DEFAULT 0,
    ts REAL NOT NULL, PRIMARY KEY(from_id, to_id));
CREATE TABLE IF NOT EXISTS event_stickers(
    event TEXT NOT NULL, file_id TEXT NOT NULL, PRIMARY KEY(event, file_id));
CREATE TABLE IF NOT EXISTS chats(
    chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT '', username TEXT NOT NULL DEFAULT '',
    added REAL NOT NULL DEFAULT 0, last_active REAL NOT NULL DEFAULT 0, boss_next REAL NOT NULL DEFAULT 0,
    boss_kills INTEGER NOT NULL DEFAULT 0, score INTEGER NOT NULL DEFAULT 0,
    invited_by INTEGER NOT NULL DEFAULT 0, invite_paid INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS chat_players(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, ts REAL NOT NULL, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS bosses(
    chat_id INTEGER PRIMARY KEY, name TEXT NOT NULL, emoji TEXT NOT NULL, max_hp INTEGER NOT NULL,
    hp INTEGER NOT NULL, spawned REAL NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS boss_damage(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, dmg INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS achievements(
    user_id INTEGER NOT NULL, key TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY(user_id, key));
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notices(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_notices_user ON notices(user_id);
CREATE TABLE IF NOT EXISTS season_points(
    season INTEGER NOT NULL, user_id INTEGER NOT NULL, pts INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(season, user_id));
CREATE INDEX IF NOT EXISTS idx_sp_rank ON season_points(season, pts DESC);
CREATE TABLE IF NOT EXISTS season_results(
    season INTEGER NOT NULL, place INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL,
    pts INTEGER NOT NULL, PRIMARY KEY(season, place));
CREATE TABLE IF NOT EXISTS season_titles(
    user_id INTEGER NOT NULL, season INTEGER NOT NULL, place INTEGER NOT NULL, title TEXT NOT NULL,
    PRIMARY KEY(user_id, season));
CREATE TABLE IF NOT EXISTS road_claims(
    season INTEGER NOT NULL, user_id INTEGER NOT NULL, tier INTEGER NOT NULL, PRIMARY KEY(season, user_id, tier));
CREATE TABLE IF NOT EXISTS item_plus(
    user_id INTEGER NOT NULL, item TEXT NOT NULL, plus INTEGER NOT NULL DEFAULT 0,
    fails INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user_id, item));
CREATE TABLE IF NOT EXISTS market(
    id INTEGER PRIMARY KEY AUTOINCREMENT, seller INTEGER NOT NULL, item TEXT NOT NULL,
    price INTEGER NOT NULL, ts REAL NOT NULL, expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_market_seller ON market(seller);
CREATE TABLE IF NOT EXISTS pets(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, species TEXT NOT NULL, name TEXT NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0, fed_at REAL NOT NULL DEFAULT 0, played_at REAL NOT NULL DEFAULT 0,
    trip_kind INTEGER NOT NULL DEFAULT 0, trip_end REAL NOT NULL DEFAULT 0, born REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_pets_user ON pets(user_id);
CREATE TABLE IF NOT EXISTS incubator(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, tier INTEGER NOT NULL, ready REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_incubator_user ON incubator(user_id);
CREATE TABLE IF NOT EXISTS world_boss(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, emoji TEXT NOT NULL, max_hp INTEGER NOT NULL,
    hp INTEGER NOT NULL, t_start REAL NOT NULL, t_end REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS world_damage(
    boss_id INTEGER NOT NULL, user_id INTEGER NOT NULL, dmg INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(boss_id, user_id));
CREATE TABLE IF NOT EXISTS world_chat_damage(
    boss_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, dmg INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(boss_id, chat_id));
CREATE TABLE IF NOT EXISTS tutorial(
    user_id INTEGER NOT NULL, step TEXT NOT NULL, state INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user_id, step));
CREATE TABLE IF NOT EXISTS chests(
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, ts REAL NOT NULL, tier INTEGER NOT NULL,
    claimed_by INTEGER NOT NULL DEFAULT 0, claimed_ts REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_chests_chat ON chests(chat_id);
CREATE TABLE IF NOT EXISTS adventure_runs(
    user_id INTEGER PRIMARY KEY, zone INTEGER NOT NULL, step INTEGER NOT NULL, hp INTEGER NOT NULL,
    max_hp INTEGER NOT NULL, coins INTEGER NOT NULL DEFAULT 0, xp INTEGER NOT NULL DEFAULT 0,
    phase TEXT NOT NULL DEFAULT 'route', node TEXT NOT NULL DEFAULT '', loot TEXT NOT NULL DEFAULT '[]',
    stats TEXT NOT NULL DEFAULT '{}', ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS zone_progress(
    user_id INTEGER NOT NULL, zone INTEGER NOT NULL, clears INTEGER NOT NULL DEFAULT 0,
    boss_kills INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user_id, zone));
CREATE TABLE IF NOT EXISTS found_items(
    user_id INTEGER NOT NULL, item TEXT NOT NULL, PRIMARY KEY(user_id, item));
CREATE TABLE IF NOT EXISTS arena(
    user_id INTEGER PRIMARY KEY, week INTEGER NOT NULL, pts INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0, losses INTEGER NOT NULL DEFAULT 0, day INTEGER NOT NULL DEFAULT 0,
    tries INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_arena_rank ON arena(week, pts DESC);
CREATE TABLE IF NOT EXISTS guild_war(
    week INTEGER NOT NULL, guild_id INTEGER NOT NULL, pts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(week, guild_id));
CREATE TABLE IF NOT EXISTS guild_war_member(
    week INTEGER NOT NULL, user_id INTEGER NOT NULL, guild_id INTEGER NOT NULL, pts INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(week, user_id));
CREATE TABLE IF NOT EXISTS cosmetics(
    user_id INTEGER NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, PRIMARY KEY(user_id, kind, key));
""")
# مهاجرت کول‌داون قدیمی: آخرین زمان پوینت هر بازیکن از تمام گروه‌ها حفظ می‌شود.
db.execute("INSERT OR IGNORE INTO global_point_cooldown(user_id,ts) SELECT user_id,MAX(ts) FROM last_point GROUP BY user_id")

# ---------- ELDORIA: THE ABYSS — schema افزایشی و سازگار با دیتابیس قبلی ----------
db.executescript("""
CREATE TABLE IF NOT EXISTS abyss_players(
    user_id INTEGER PRIMARY KEY, floor INTEGER NOT NULL DEFAULT 1, progress INTEGER NOT NULL DEFAULT 0,
    energy INTEGER NOT NULL DEFAULT 8, energy_ts REAL NOT NULL DEFAULT 0,
    pickaxe_tier INTEGER NOT NULL DEFAULT 1, durability INTEGER NOT NULL DEFAULT 30,
    last_mine REAL NOT NULL DEFAULT 0, deepest INTEGER NOT NULL DEFAULT 1,
    bosses_defeated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS abyss_bag(
    user_id INTEGER PRIMARY KEY, stone INTEGER NOT NULL DEFAULT 0, iron INTEGER NOT NULL DEFAULT 0,
    crystal INTEGER NOT NULL DEFAULT 0, void_shard INTEGER NOT NULL DEFAULT 0, ancient_core INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS abyss_boss_state(
    user_id INTEGER NOT NULL, floor INTEGER NOT NULL, hp INTEGER NOT NULL, max_hp INTEGER NOT NULL,
    phase INTEGER NOT NULL DEFAULT 1, hits INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL, PRIMARY KEY(user_id, floor));
CREATE TABLE IF NOT EXISTS global_artifacts(
    artifact_key TEXT PRIMARY KEY, name TEXT NOT NULL, world_limit INTEGER NOT NULL, minted INTEGER NOT NULL DEFAULT 0,
    min_floor INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS artifact_owners(
    id INTEGER PRIMARY KEY AUTOINCREMENT, artifact_key TEXT NOT NULL, user_id INTEGER NOT NULL,
    acquired REAL NOT NULL, floor INTEGER NOT NULL, method TEXT NOT NULL DEFAULT 'abyss',
    UNIQUE(artifact_key, user_id));
CREATE INDEX IF NOT EXISTS idx_artifact_owners_user ON artifact_owners(user_id, id DESC);
CREATE TABLE IF NOT EXISTS artifact_history(
    id INTEGER PRIMARY KEY AUTOINCREMENT, artifact_key TEXT NOT NULL, user_id INTEGER NOT NULL,
    action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', ts REAL NOT NULL);
""")
for _key, _name, _limit, _floor in (
    ("first_dragon_heart", "قلب اژدهای نخستین", 3, 30),
    ("lost_crown", "تاج پادشاهی گمشده", 1, 50),
    ("abyss_heart_diamond", "الماس قلب پرتگاه", 2, 40),
    ("ancient_dragon_egg", "تخم اژدهای باستانی", 5, 35),
    ("eternal_phoenix_feather", "پر ققنوس جاودان", 7, 25),
):
    db.execute("INSERT OR IGNORE INTO global_artifacts(artifact_key,name,world_limit,min_floor) VALUES(?,?,?,?)",
               (_key, _name, _limit, _floor))


def ensure_columns(table, cols):
    """ستون‌های جدید رو به دیتابیس قدیمی اضافه می‌کنه (اطلاعات قبلی پاک نمی‌شه)."""
    have = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
    for name, decl in cols.items():
        if name not in have:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


_INT0 = "INTEGER NOT NULL DEFAULT 0"
_REAL0 = "REAL NOT NULL DEFAULT 0"
_TXT0 = "TEXT NOT NULL DEFAULT ''"
ensure_columns("global_point_cooldown", {"cooldown": "INTEGER NOT NULL DEFAULT 420"})
ensure_columns("users", {
    "xp": _INT0, "work_count": _INT0, "adv_count": _INT0, "streak": _INT0, "job": _TXT0,
    "gender": _TXT0, "cls": _TXT0, "created": _REAL0,
    "last_work": _REAL0, "last_adv": _REAL0, "last_daily": _REAL0, "last_rob": _REAL0,
    "last_robbed": _REAL0, "last_duel": _REAL0, "last_dungeon": _REAL0, "last_bet": _REAL0,
    "chat_reward_day": _TXT0, "chat_reward_total": _INT0, "chat_reward_ts": _REAL0,
    "duel_wins": _INT0, "duel_losses": _INT0, "last_love": _REAL0,
    "last_hit": _REAL0, "invites": _INT0, "boss_kills": _INT0,
    "last_wheel": _REAL0, "wheel_spins": _INT0, "market_sales": _INT0,
    "active_pet": _INT0, "last_world": _REAL0, "world_wins": _INT0, "trips": _INT0, "hatched": _INT0,
    "pet_gift": _INT0, "referred_by": _INT0, "ref_paid": _INT0, "refs": _INT0,
    "fal_day": _INT0, "fal_kind": _TXT0, "fal_n": _INT0, "chest_day": _INT0, "chest_n": _INT0,
    "race": _TXT0, "hero_code": _TXT0, "fame": _INT0, "loot_best": _INT0, "rare_found": _INT0,
    "adv_boss_kills": _INT0, "adv_chests": _INT0,
    "remind_on": "INTEGER NOT NULL DEFAULT 1", "rem_day": _INT0, "rem_n": _INT0, "rem_adv": _REAL0,
    "rem_dun": _REAL0, "rem_dly": _REAL0, "prestige": _INT0, "title_key": _TXT0, "frame_key": _TXT0,
    "guide_seen": _INT0,
})
ensure_columns("guilds", {"wars_won": _INT0, "min_level": "INTEGER NOT NULL DEFAULT 1"})
ensure_columns("abyss_boss_state", {"phase": "INTEGER NOT NULL DEFAULT 1", "hits": _INT0})
# انجمن‌های قدیمی با حالت آزاد شروع می‌شوند تا عضویت قبلی‌شان ناگهان مسدود نشود.
ensure_columns("guilds", {"join_mode": "TEXT NOT NULL DEFAULT 'open'"})
ensure_columns("guild_war_member", {"donated": _INT0})
ensure_columns("abyss_players", {"last_hit": _REAL0})
ensure_columns("chats", {"season_seen": _INT0, "world_spawn_seen": _INT0, "world_end_seen": _INT0,
                         "chest_next": _REAL0, "digest_day": _INT0, "digest_off": _INT0})
ensure_columns("daily_stats", {"sent": _INT0})
ensure_columns("friend_requests", {"chat_id": _INT0})
# Indexes are created after migrations because cls/gender/xp may be new columns
# in databases upgraded from older versions.
db.execute("CREATE INDEX IF NOT EXISTS idx_market_expires ON market(expires)")
db.execute("CREATE INDEX IF NOT EXISTS idx_duel_requests_created ON duel_requests(created)")
db.execute("CREATE INDEX IF NOT EXISTS idx_users_rank ON users(cls, gender, xp DESC, id)")
db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_hero_code ON users(hero_code) WHERE hero_code<>''")

_TIME_COLS = {"last_work", "last_adv", "last_daily", "last_rob", "last_duel",
              "last_dungeon", "last_bet", "last_love", "last_hit", "last_wheel", "last_world"}
_STAT_COLS = {"work", "adv", "point"}
_tx_depth = 0


@contextmanager
def tx():
    """تراکنش امن (BEGIN IMMEDIATE). داخلش هیچ‌وقت await نکن (اتصال و _tx_depth مشترک‌اند؛ await وسط تراکنش
    یعنی هندلر دیگه‌ای وسطش می‌پره و دیتابیس قاطی می‌شه). تو‌در‌تو هم مشکلی نداره."""
    global _tx_depth
    if _tx_depth:
        _tx_depth += 1
        try:
            yield
        finally:
            _tx_depth -= 1
        return
    db.execute("BEGIN IMMEDIATE")
    _tx_depth = 1
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    else:
        db.execute("COMMIT")
    finally:
        _tx_depth = 0


class _Early(Exception):
    """برای خروج زودهنگام از tx(): کوروتین پاسخ رو بعد از بستن تراکنش await می‌کنیم."""
    def __init__(self, coro):
        self.coro = coro


# ============================== v14: Migration امن (فقط افزایشی) ==============================
V14_SCHEMA_VERSION = 14
V14_DDL = (
    "CREATE TABLE IF NOT EXISTS v14_meta(k TEXT PRIMARY KEY, v TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS v14_abyss_fight(user_id INTEGER PRIMARY KEY, floor INTEGER NOT NULL, kind TEXT NOT NULL, "
    "turn INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS v14_pity(user_id INTEGER NOT NULL, kind TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, "
    "PRIMARY KEY(user_id, kind))",
    "CREATE TABLE IF NOT EXISTS v14_quests(user_id INTEGER NOT NULL, quest TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, "
    "done INTEGER NOT NULL DEFAULT 0, ts REAL NOT NULL DEFAULT 0, PRIMARY KEY(user_id, quest))",
    "CREATE TABLE IF NOT EXISTS v14_reward_log(user_id INTEGER NOT NULL, token TEXT NOT NULL, ts REAL NOT NULL, "
    "PRIMARY KEY(user_id, token))",
    "CREATE TABLE IF NOT EXISTS v14_abyss_daily(user_id INTEGER NOT NULL, day TEXT NOT NULL, "
    "rematches INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(user_id, day))",
    "CREATE TABLE IF NOT EXISTS v14_ultra_log(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, "
    "item TEXT NOT NULL, source TEXT NOT NULL, forced INTEGER NOT NULL DEFAULT 0, ts REAL NOT NULL)",
)


def v14_permanent_backup():
    """قبل از اولین اجرای v14 یک نسخه‌ی دائمی و تاریخ‌دار از دیتابیس می‌گیرد؛ این فایل هیچ‌وقت بازنویسی نمی‌شود.
    (فایل .pre_migration.bak در هر بوت بازنویسی می‌شود، پس به‌تنهایی برای برگشت کافی نیست.)"""
    if DB_PATH == ":memory:" or not os.path.isfile(DB_PATH) or os.path.getsize(DB_PATH) == 0:
        return None
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v14_meta'").fetchone():
        return None          # قبلاً مهاجرت شده؛ بکاپ دائمی همان موقع ساخته شده
    if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return None          # دیتابیس خالی؛ چیزی برای نگه‌داشتن نیست
    dst_path = f"{DB_PATH}.pre_v14_{time.strftime('%Y%m%d_%H%M%S')}.bak"
    dst = None
    try:
        dst = sqlite3.connect(dst_path)
        with dst:
            db.backup(dst)
        dst.close()
        dst = None
        logging.info("v14: permanent pre-upgrade backup created: %s", dst_path)
        return dst_path
    except Exception as exc:
        raise RuntimeError("بکاپ دائمی قبل از ارتقای v14 ساخته نشد؛ برای حفظ اطلاعات بازیکنان ربات اجرا نشد.") from exc
    finally:
        if dst is not None:
            dst.close()


def v14_migrate():
    """همه‌ی تغییرات دیتابیس v14 داخل یک تراکنش: یا کامل اعمال می‌شود یا هیچ. هیچ جدول/ستون قبلی حذف یا تغییر نمی‌کند."""
    backup = v14_permanent_backup()
    with tx():
        for ddl in V14_DDL:
            db.execute(ddl)
        ensure_columns("abyss_players", {"ab_kills": _INT0, "ab_deaths": _INT0, "ab_rematch": _INT0, "ab_flee": _INT0})
        db.execute("INSERT OR REPLACE INTO v14_meta(k,v) VALUES('schema',?)", (str(V14_SCHEMA_VERSION),))
    try:
        ok = db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.Error:
        ok = False
    if not ok:
        logging.error("v14: PRAGMA integrity_check ناموفق بود؛ از بکاپ pre_v14 استفاده کن.")
    return backup


v14_migrate()


_CODE_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # بدون حروف/ارقام قابل‌اشتباه
_sysrand = random.SystemRandom()


def ensure_hero_code(uid):
    """کد اختصاصی و یکتای قهرمان (مستقل از آیدی تلگرام). اگه نداشت می‌سازه."""
    r = db.execute("SELECT hero_code FROM users WHERE id=?", (uid,)).fetchone()
    if not r:
        return ""
    if r["hero_code"]:
        return r["hero_code"]
    for _ in range(60):
        code = "EL-" + "".join(_sysrand.choice(_CODE_ALPHA) for _ in range(6))
        try:
            cur = db.execute("UPDATE users SET hero_code=? WHERE id=? AND hero_code=''", (code, uid))
        except sqlite3.IntegrityError:
            continue
        if cur.rowcount:
            return code
        r = db.execute("SELECT hero_code FROM users WHERE id=?", (uid,)).fetchone()
        return r["hero_code"] if r else ""
    raise RuntimeError("could not generate unique hero code")


# مهاجرت امن: به همه‌ی قهرمان‌های قدیمی کد اختصاصی بده (بدون دست‌زدن به بقیه‌ی اطلاعات)
for _r in db.execute("SELECT id FROM users WHERE cls<>'' AND gender<>'' AND hero_code=''").fetchall():
    ensure_hero_code(_r["id"])


_backup_lock = threading.Lock()


def _snapshot(dst_path):
    """نسخه‌ی سازگار با WAL از دیتابیس. با اتصال جداگانه می‌خونه تا از thread دیگه هم امن باشه."""
    dst = sqlite3.connect(dst_path)
    try:
        if DB_PATH == ":memory:":
            db.backup(dst)
        else:
            src = sqlite3.connect(DB_PATH)
            try:
                src.backup(dst)
            finally:
                src.close()
        dst.commit()
    finally:
        dst.close()


def backup_db():
    """ساخت نسخه پشتیبان سازگار با WAL و جایگزینی اتمیک فایل قبلی (thread-safe)."""
    with _backup_lock:
        tmp_path = DB_PATH + ".bak.tmp"
        try:
            _snapshot(tmp_path)
            os.replace(tmp_path, DB_PATH + ".bak")
            logging.info("Database backup completed: %s.bak", DB_PATH)
            return True
        except Exception:
            logging.exception("backup failed")
            return False
        finally:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                logging.warning("Could not remove temporary database backup: %s", tmp_path)


def cleanup_old():
    t = time.time()
    db.execute("DELETE FROM duel_requests WHERE created<?", (t - 86400,))
    db.execute("DELETE FROM friend_requests WHERE ts<?", (t - 7 * 86400,))
    db.execute("DELETE FROM dungeon_runs WHERE ts<?", (t - 86400,))


# ============================== کمکی‌ها ==============================
def clean_name(s):
    return re.sub(r"\s+", " ", (s or "").strip())[:32] or "بازیکن"


def get_user(tg_user):
    name = clean_name(getattr(tg_user, "first_name", None))
    db.execute("INSERT INTO users(id, name) VALUES(?, ?) ON CONFLICT(id) DO NOTHING",
               (tg_user.id, name))
    # تا وقتی شخصیت نساخته، اسم از تلگرام همگام می‌شه؛ بعدش اسم شخصیت ثابته
    db.execute("UPDATE users SET name=? WHERE id=? AND cls='' AND name<>?",
               (name, tg_user.id, name))
    return user_by_id(tg_user.id)


def user_by_id(uid):
    return db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def uname(uid):
    """اسم بازیکن؛ اگه ردیفش نبود کرش نمی‌کنه."""
    u = user_by_id(uid)
    return u["name"] if u else "؟"


def uxp(uid):
    """XP بازیکن؛ اگه ردیفش نبود ۰."""
    u = user_by_id(uid)
    return u["xp"] if u else 0


def has_char(u):
    return bool(u) and u["gender"] in GENDERS and u["cls"] in CLASSES


_membership_ok_until = {}


async def check_membership(ctx, uid):
    """عضویت در کانال/گروه عمومی اجباری را با سیاست fail-closed بررسی می‌کند.

    اگر تلگرام پاسخ ندهد، دسترسی موقتاً داده نمی‌شود تا محدودیت با خطای شبکه دور زده نشود.
    گروه خصوصیِ دارای invite link به‌تنهایی قابل راستی‌آزمایی نیست؛ لینک آن صرفاً نمایش داده می‌شود.
    """
    now_mono = time.monotonic()
    if _membership_ok_until.get(uid, 0) > now_mono:
        return True, None
    if len(_membership_ok_until) > 50000:
        _membership_ok_until.clear()
    missing = []
    errors = []

    async def inspect(chat_ref, label):
        try:
            member = await ctx.bot.get_chat_member(chat_ref, uid)
            status = getattr(member, "status", "")
            is_member = status not in ("left", "kicked")
            if status == "restricted":
                is_member = bool(getattr(member, "is_member", False))
            if not is_member:
                missing.append(label)
        except Exception as exc:
            logging.warning("Membership check failed for %s (%s): %s", label, chat_ref, exc)
            errors.append(label)

    if REQUIRED_CHANNEL:
        await inspect(f"@{REQUIRED_CHANNEL}", f"کانال @{REQUIRED_CHANNEL}")
    if REQUIRED_GROUP:
        await inspect(f"@{REQUIRED_GROUP}", f"گروه @{REQUIRED_GROUP}")

    if errors:
        lines = ["⚠️ فعلاً نتونستم عضویتت رو از تلگرام تأیید کنم.",
                 "چند لحظه بعد دوباره امتحان کن. اگر مشکل ادامه داشت، مدیر ربات باید دسترسی ادمین ربات رو بررسی کنه."]
        buttons = []
        if REQUIRED_CHANNEL:
            buttons.append([Btn("📢 عضویت در کانال", url=f"https://t.me/{REQUIRED_CHANNEL}")])
        if REQUIRED_GROUP:
            buttons.append([Btn("👥 ورود به گروه", url=f"https://t.me/{REQUIRED_GROUP}")])
        elif REQUIRED_GROUP_INVITE:
            buttons.append([Btn("👥 ورود به گروه", url=REQUIRED_GROUP_INVITE)])
        return False, ("\n".join(lines), Markup(buttons) if buttons else None)

    if not missing:
        _membership_ok_until[uid] = now_mono + 60
        return True, None

    lines = ["🔒 برای ورود به سرزمین ماجراجویی باید عضو موارد زیر باشی:\n"]
    buttons = []
    if REQUIRED_CHANNEL and f"کانال @{REQUIRED_CHANNEL}" in missing:
        lines.append(f"• کانال رسمی: @{REQUIRED_CHANNEL}")
        buttons.append([Btn("📢 عضویت در کانال", url=f"https://t.me/{REQUIRED_CHANNEL}")])
    if REQUIRED_GROUP and f"گروه @{REQUIRED_GROUP}" in missing:
        lines.append(f"• گروه بازی: @{REQUIRED_GROUP}")
        buttons.append([Btn("👥 ورود به گروه", url=f"https://t.me/{REQUIRED_GROUP}")])
    elif not REQUIRED_GROUP and REQUIRED_GROUP_INVITE:
        lines.append("• گروه بازی (لینک دعوت)")
        buttons.append([Btn("👥 ورود به گروه", url=REQUIRED_GROUP_INVITE)])
    lines.append("\nبعد از عضویت دوباره دستور رو بزن ✅")
    return False, ("\n".join(lines), Markup(buttons) if buttons else None)


def is_admin(uid):
    return uid in ADMIN_IDS


def is_banned(uid):
    return db.execute("SELECT 1 FROM banned WHERE user_id=?", (uid,)).fetchone() is not None


def class_key(uid):
    u = user_by_id(uid)
    return u["cls"] if u and u["cls"] in CLASSES else ""


def xp_for_level(n):
    return 60 * (n - 1) ** 2


def level_of(xp):
    lvl = 1
    while lvl < LEVEL_CAP and xp >= xp_for_level(lvl + 1):
        lvl += 1
    return lvl


def title_of(level):
    t = TITLES[0][1]
    for lv, name in TITLES:
        if level >= lv:
            t = name
    return t


def grant_xp(uid, amount):
    """XP می‌ده (جادوگر +۱). برمی‌گردونه: (مقدار واقعی، متن لول‌آپ یا '')."""
    if class_key(uid) == "mage":
        amount += 1
    elif class_key(uid) == HIDDEN_CLASS:
        amount *= HIDDEN_MULT
    amount = max(1, int(round(amount * xp_mult() * race_mod(uid, "xp") * prestige_xp_mult(uid) * (1 + (pet_bonus(uid, "xp") + fal_bonus(uid, "xp")) / 100))))
    add_sp(uid, amount)
    pet_gain(uid, max(1, amount // 2))
    old = uxp(uid)
    new = old + amount
    db.execute("UPDATE users SET xp=? WHERE id=?", (new, uid))
    lo, ln = level_of(old), level_of(new)
    if ln <= lo:
        return amount, ""
    unlocked = [UNLOCK_TEXT[lv] for lv in range(lo + 1, ln + 1) if lv in UNLOCK_TEXT]
    flavor = LEVEL_UP_FLAVOR.get(ln) or LEVEL_UP_FLAVOR.get(max(k for k in LEVEL_UP_FLAVOR if k <= ln), "قوی‌تر شدی! ادامه بده 🔥")
    text = f"\n\n🎊🎉 لول‌آپ! 🎉🎊\n⭐ حالا لول {ln} هستی — لقب: {title_of(ln)}\n💬 {flavor}"
    if unlocked:
        text += "\n🔓 باز شد:\n• " + "\n• ".join(unlocked)
    # دستورهای مهم این لول
    cmds = {
        2: "«ماجراجویی» • «جایزه»",
        3: "«بانک» • «واریز» • «برداشت»",
        4: "«انتقال» (با ریپلای)",
        5: "«شغل»",
        6: "«ماموریت»",
        7: "«شهر»",
        8: "«دزدی» • «ازدواج» (با ریپلای)",
        9: "«سرداب»",
        10: "«دوئل» (با ریپلای)",
        12: "«شرط»",
    }
    new_cmds = [cmds[lv] for lv in range(lo + 1, ln + 1) if lv in cmds]
    if new_cmds:
        text += "\n🎮 دستورهای جدید: " + " | ".join(new_cmds)
    return amount, text


def fmt_time(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def bar(cur, total, n=10):
    filled = n if total <= 0 else max(0, min(n, int(n * cur / total)))
    return "█" * filled + "░" * (n - filled)


def cd_left(u, col, seconds):
    return u[col] + seconds - time.time()


def set_time(uid, col):
    assert col in _TIME_COLS
    db.execute(f"UPDATE users SET {col}=? WHERE id=?", (time.time(), uid))


def today():
    # همه‌ی محدودیت‌های روزانه با نیمه‌شب تهران هماهنگ هستند.
    return str(tehran_day())


def bump(uid, col):
    assert col in _STAT_COLS
    db.execute("INSERT OR IGNORE INTO daily_stats(user_id, day) VALUES(?, ?)", (uid, today()))
    db.execute(f"UPDATE daily_stats SET {col}={col}+1 WHERE user_id=? AND day=?", (uid, today()))


def parse_int(word):
    word = (word or "").translate(NORMALIZE)
    return int(word) if word.isascii() and word.isdigit() and len(word) <= 12 else None


def parse_amount(word, available):
    return available if word in ("همه", "all") else parse_int(word)


def add_coins(uid, delta):
    db.execute("UPDATE users SET coins=MAX(0, coins+?) WHERE id=?", (delta, uid))


def spend(uid, amount):
    cur = db.execute("UPDATE users SET coins=coins-? WHERE id=? AND coins>=?", (amount, uid, amount))
    return cur.rowcount == 1


def qty(uid, item):
    r = db.execute("SELECT qty FROM items WHERE user_id=? AND item=?", (uid, item)).fetchone()
    return r["qty"] if r else 0


def owned(uid):
    return {r["item"]: r["qty"] for r in
            db.execute("SELECT item, qty FROM items WHERE user_id=? AND qty>0", (uid,))}


def use_one(uid, item):
    db.execute("UPDATE items SET qty=qty-1 WHERE user_id=? AND item=? AND qty>0", (uid, item))


def req_text(key):
    req = ITEM_REQ.get(key)
    if not req:
        return ""
    kind, val = req
    return CLASSES[val][0] if kind == "cls" else f"شغل {val}"


def req_label(key):
    t = req_text(key)
    return f" [ویژه‌ی {t}]" if t else ""


# سلاح‌های شمشیری عمومی فقط برای جنگجو و نینجا (جادوگر عصا، شکارچی کمان، کیمیاگر قمقمه می‌خواد)
SWORD_KEYS = {"weap1", "weap2", "weap3", "weap4", "weap5", "weap6"}
SWORD_OK_CLASSES = {"warrior", "ninja"}


def item_usable(u, key):
    if not u:
        return True
    # محدودیت سلاح عمومی
    if key in SWORD_KEYS and u["cls"] not in SWORD_OK_CLASSES and u["cls"] in CLASSES:
        return False
    req = ITEM_REQ.get(key)
    if not req:
        return True
    kind, val = req
    return (u["cls"] if kind == "cls" else u["job"]) == val


def best_owned(uid, slot, have=None):
    have = owned(uid) if have is None else have
    u = user_by_id(uid)
    best = None
    for key in have:
        it = ITEMS.get(key)
        if it and it[1] == slot and item_usable(u, key) and (best is None or enhanced_power(uid, key) > enhanced_power(uid, best)):
            best = key
    return best


def equipped_items(uid):
    """تجهیزات فعال. اگه جایگاه خالی باشه و وسیله داشته باشه، بهترین رو خودکار فعال می‌کنه."""
    rows = {r["slot"]: r["item"] for r in
            db.execute("SELECT slot, item FROM equipped WHERE user_id=?", (uid,))}
    have = owned(uid)
    u_row = user_by_id(uid)
    for slot in SLOTS:
        key = rows.get(slot)
        if key and (key not in have or key not in ITEMS or ITEMS[key][1] != slot
                    or not item_usable(u_row, key)):
            db.execute("DELETE FROM equipped WHERE user_id=? AND slot=?", (uid, slot))
            rows.pop(slot, None)
            key = None
        if not key:
            cand = best_owned(uid, slot, have)
            if cand:
                db.execute("INSERT OR REPLACE INTO equipped(user_id, slot, item) VALUES(?,?,?)",
                           (uid, slot, cand))
                rows[slot] = cand
    return rows


def best_power(uid, slot):
    key = equipped_items(uid).get(slot)
    return enhanced_power(uid, key) if key in ITEMS else 0


def reward_mult(uid):
    return 1 + best_power(uid, "charm") / 100 + PRESTIGE_COIN_PER_STAR * prestige_of(uid)


def item_price(u, key):
    price = int(ITEMS[key][2] * season_perk("shop"))
    return int(price * 0.8) if u["cls"] == "alchemist" and ITEMS[key][1] == "misc" else price


def guild_of(uid):
    return db.execute("SELECT g.id, g.name, m.role FROM guild_members m "
                      "JOIN guilds g ON g.id=m.guild_id WHERE m.user_id=?", (uid,)).fetchone()


def guild_bonus(uid):
    """بونوس کار انجمن: هر ۳ عضو = ۱٪ (حداکثر ۱۰٪)."""
    n = db.execute("SELECT COUNT(*) FROM guild_members WHERE guild_id="
                   "(SELECT guild_id FROM guild_members WHERE user_id=?)", (uid,)).fetchone()[0]
    return min(10, n // 3)


async def safe_edit(q, text, kb=None, parse_mode=None):
    try:
        if getattr(q.message, "photo", None):
            await q.edit_message_caption(caption=text, reply_markup=kb, parse_mode=parse_mode)
        else:
            await q.edit_message_text(text, reply_markup=kb, parse_mode=parse_mode)
    except Exception as e:
        if "not modified" not in str(e):
            logging.warning("safe_edit failed: %s", e)


# ============================== استیکر ==============================
_sticker_cache = {}


async def _load_set(bot, name):
    if name in _sticker_cache:
        return _sticker_cache[name]
    try:
        st = await bot.get_sticker_set(name)
        _sticker_cache[name] = [(x.file_id, (x.emoji or "").replace("\ufe0f", "")) for x in st.stickers]
    except Exception as e:
        logging.info("پک استیکر %s در دسترس نیست: %s", name, e)
        _sticker_cache[name] = []
    return _sticker_cache[name]


async def pick_sticker(bot, event):
    rows = db.execute("SELECT file_id FROM event_stickers WHERE event=?", (event,)).fetchall()
    if rows:  # استیکرهایی که ادمین برای این رویداد ثبت کرده اولویت دارن
        return random.choice(rows)["file_id"]
    want = {e.replace("\ufe0f", "") for e in EVENT_EMOJI.get(event, ["🎉"])}
    pool = []
    for name in STICKER_SETS:
        pool += [fid for fid, em in await _load_set(bot, name) if em in want]
    return random.choice(pool) if pool else None


async def send_event_sticker(ctx, chat_id, event, chance=None):
    """استیکر مناسب رویداد رو می‌فرسته؛ هر خطایی بی‌صدا نادیده گرفته می‌شه."""
    chance = STICKER_CHANCE if chance is None else chance
    if chance < 1 and random.random() > chance:
        return
    try:
        fid = await pick_sticker(ctx.bot, event)
        if fid:
            await ctx.bot.send_sticker(chat_id, fid)
    except Exception as e:
        logging.info("ارسال استیکر ناموفق: %s", e)


async def reply_game(update, ctx, text, event=None, chance=None):
    """جواب بازی + استیکر خیلی کم (فقط رویدادهای مهم)."""
    await update.message.reply_text(text)
    # استیکر فقط برای لول‌آپ و چند رویداد خیلی خاص، با شانس پایین
    if "🎊🎉" in text:
        await send_event_sticker(ctx, update.effective_chat.id, "levelup", 0.35)
    elif event in ("marry", "bosswin", "worldwin", "created"):
        await send_event_sticker(ctx, update.effective_chat.id, event, chance if chance is not None else 0.25)


WELCOME_TEXT = (
    "👑 <b>به سرزمین افسانه‌ای ELDORIA خوش آمدید!</b>\n"
    "<i>اینجا نام قهرمانان در تاریخ حک می‌شود...</i>\n"
    "━━━━━━━━━━━━━━━━━━\n"
    "🏰 شهر بسازید و پادشاهی‌تان را شکوفا کنید.\n"
    "⚔️ به دل ماجراجویی بزنید و با باس‌های سهمگین روبه‌رو شوید.\n"
    "🛡 انجمن تشکیل دهید، متحد شوید و برای افتخار بجنگید.\n"
    "🐉 غول‌های جهان را شکست دهید و غنیمت افسانه‌ای به دست آورید.\n"
    "🏆 در فصل‌ها بدرخشید و نامتان را در تالار مشاهیر ثبت کنید.\n\n"
    "🌟 <b>آغاز سفر:</b>\n"
    "۱) دکمه‌ی پایین را بزن و در گفت‌وگوی خصوصی قهرمانت را بساز.\n"
    "۲) به گروه برگرد و دستور <b>سرآغاز</b> را اجرا کن.\n"
    "۳) ماجراجویی تو از همین‌جا آغاز می‌شود!\n\n"
    "💡 برای عملکرد کامل، مدیران گروه دسترسی‌های لازم را به ربات بدهند.")


async def on_bot_added(update, ctx):
    """وقتی ربات به گروهی اضافه می‌شه، خوش‌آمدگویی می‌کنه."""
    m = update.my_chat_member
    if not m or m.chat.type not in ("group", "supergroup"):
        return
    was_in = m.old_chat_member.status in ("member", "administrator", "creator", "restricted")
    now_in = m.new_chat_member.status in ("member", "administrator")
    if was_in or not now_in:
        return
    adder = getattr(m, "from_user", None)
    register_chat(m.chat, adder.id if adder and not adder.is_bot else 0)
    await send_event_sticker(ctx, m.chat.id, "welcome", 1.0)
    url = f"https://t.me/{ctx.bot.username}?start=create"
    try:
        await ctx.bot.send_message(m.chat.id, WELCOME_TEXT, parse_mode="HTML",
                                   reply_markup=Markup([[Btn("🎭 ساخت شخصیت", url=url)]]))
    except Exception as e:
        logging.warning("پیام خوش‌آمدگویی ارسال نشد: %s", e)


# ============================== ثبت دستورها و مسیریاب ==============================
class Cmd:
    __slots__ = ("fn", "args", "admin", "level")

    def __init__(self, fn, args, admin, level):
        self.fn, self.args, self.admin, self.level = fn, args, admin, level


REGISTRY = {}


def _key(s):
    return s.translate(NORMALIZE).replace("\u200c", "").replace("_", " ").strip().lower()


def command(*names, args=False, admin=False, level=0):
    """نام‌های انگلیسی فقط با اسلش کار می‌کنن (/work)؛ نام‌های فارسی بدون اسلش."""
    def deco(fn):
        c = Cmd(fn, args, admin, level)
        for n in names:
            REGISTRY[_key(n)] = c
        return fn
    return deco


def parse_command(text, bot_username):
    parts = text.translate(NORMALIZE).split()
    if not parts:
        return None
    first = parts[0]
    slash = first.startswith("/")
    first = first.lstrip("/")
    if "@" in first:
        first, _, target = first.partition("@")
        if target.lower() != (bot_username or "").lower():
            return None
        slash = True
    rest = parts[1:]
    if not (first.isascii() and not slash):
        if len(rest) >= 2:   # دستورهای سه‌کلمه‌ای مثل «احضار غول جهانی»
            c = REGISTRY.get(_key(first + " " + rest[0] + " " + rest[1]))
            if c and (c.args or not rest[2:]):
                return c, rest[2:]
        if rest:
            c = REGISTRY.get(_key(first + " " + rest[0]))
            if c and (c.args or not rest[1:]):
                return c, rest[1:]
    c = REGISTRY.get(_key(first))
    if not c or (first.isascii() and not slash):
        return None
    if rest and not c.args:
        return None  # کلمه‌ی عادی توی جمله؛ دستور حساب نمی‌شه
    return c, rest


_last_cmd, _nag = {}, {}


def flooding(uid):
    t = time.monotonic()
    if len(_last_cmd) > 5000:
        _last_cmd.clear()
    if t - _last_cmd.get(uid, -1e9) < FLOOD_GAP:
        return True
    _last_cmd[uid] = t
    return False


_member_nag = {}


def _member_nag_ok(uid, secs=300):
    """پیام «عضو شو» حداکثر هر ۵ دقیقه یک بار برای هر نفر."""
    t = time.monotonic()
    if t - _member_nag.get(uid, -1e9) < secs:
        return False
    if len(_member_nag) > 5000:
        _member_nag.clear()
    _member_nag[uid] = t
    return True


async def nag_create(update, ctx, force=False):
    uid, t = update.effective_user.id, time.monotonic()
    if not force and t - _nag.get(uid, -1e9) < 60:
        return
    if len(_nag) > 5000:
        _nag.clear()
    _nag[uid] = t
    await update.message.reply_text(
        f"⚔️ {clean_name(update.effective_user.first_name)} عزیز، به سرزمین ماجراجویی خوش اومدی!\n"
        "با ۲ تا کلیک همین‌جا شخصیتت رو بساز و شروع کن 👇\n\nجنسیتت؟",
        reply_markup=quick_gender_kb(uid))


def quick_gender_kb(uid):
    return Markup([[Btn(GENDERS["m"], f"qs_g:{uid}:m"), Btn(GENDERS["f"], f"qs_g:{uid}:f")]])


def quick_race_kb(uid, g):
    return Markup([[Btn(f"{v[0]} {v[1]} ({v[2]})", f"qs_r:{uid}:{g}:{k}")] for k, v in RACES.items()])


def quick_class_kb(uid, g, r):
    return Markup([[Btn(v[0], f"qs_c:{uid}:{g}:{r}:{k}")] for k, v in CLASSES.items()])


async def cb_quick_start(update, ctx):
    """ساخت سریع شخصیت داخل خود گروه (جنسیت ← نژاد ← کلاس)."""
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) < 3 or not parts[1].isdigit() or int(parts[1]) != q.from_user.id:
        return await q.answer("این منو برای کس دیگه‌ایه؛ خودت بنویس «شروع».", show_alert=True)
    u = get_user(q.from_user)
    if has_char(u):
        return await q.answer("شخصیتت قبلاً ساخته شده.", show_alert=True)
    g = parts[2]
    if parts[0] == "qs_g" and g in GENDERS:
        await q.answer()
        return await safe_edit(
            q, f"{GENDERS[g]} انتخاب شد.\n\nنژاد شخصیتت چی باشه؟ (انتخاب دائمیه)\n\n" + race_list_text(),
            quick_race_kb(q.from_user.id, g))
    if parts[0] == "qs_r" and len(parts) == 4 and g in GENDERS and parts[3] in RACES:
        r = parts[3]
        await q.answer()
        return await safe_edit(
            q, f"{GENDERS[g]} • {RACES[r][0]} {RACES[r][1]}\n\nکلاس شخصیتت چی باشه؟\n\n" +
            "\n".join(f"{v[0]} — {v[1]}" for v in CLASSES.values()), quick_class_kb(q.from_user.id, g, r))
    if parts[0] == "qs_c" and len(parts) == 5 and g in GENDERS and parts[3] in RACES and parts[4] in CLASSES:
        if create_character(q.from_user.id, g, parts[4], clean_name(q.from_user.first_name), parts[3]):
            await q.answer("شخصیت ساخته شد! 🎉")
            await safe_edit(q, created_text(user_by_id(q.from_user.id)), growth_kb(ctx, q.from_user.id))
            return await send_event_sticker(ctx, q.message.chat_id, "created", 1.0)
        return await q.answer("ساخت شخصیت انجام نشد.", show_alert=True)
    await q.answer()


def growth_kb(ctx, uid):
    """دکمه‌های رشد: افزودن ربات به گروه + دعوت دوستان با لینک رفرال (جایزه‌دار)."""
    bot = ctx.bot.username
    add_url = f"https://t.me/{bot}?startgroup=true"
    share_text = "⚔️ بیا توی سرزمین ماجراجویی! کار کن، غول بکش و با ما رقابت کن. با این لینک هدیه‌ی ویژه می‌گیری 🎁"
    share_url = f"https://t.me/share/url?url={quote(ref_link(bot, uid))}&text={quote(share_text)}"
    return Markup([[Btn("➕ افزودن ربات به گروه", url=add_url)],
                   [Btn("📣 دعوت دوستان (جایزه‌دار)", url=share_url)]])


async def router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg, user = update.message, update.effective_user
    if not msg or not msg.text or not user or user.is_bot:
        return
    chat = update.effective_chat
    if chat.type == "private":
        return await private_router(update, ctx)
    if chat.type not in ("group", "supergroup"):
        return
    if is_banned(user.id) and not is_admin(user.id):
        return
    parsed = parse_command(msg.text, ctx.bot.username)
    gated = bool(not is_admin(user.id) and (REQUIRED_CHANNEL or REQUIRED_GROUP))
    if not parsed:
        # پیام عادی: ربات هیچ جوابی نمی‌ده. فقط بازیکنِ عضو پاداش چت می‌گیره و تیک‌ها رو می‌چرخونه.
        if not has_char(user_by_id(user.id)):
            return
        if gated:
            ok, _payload = await check_membership(ctx, user.id)
            if not ok:
                return
        touch_chat(chat, user.id)
        await boss_tick(ctx, chat.id)
        await season_tick(ctx, chat.id)
        weekly_tick()
        await world_tick(ctx, chat.id)
        await chest_tick(ctx, chat.id)
        await digest_tick(ctx, chat.id)
        return chat_reward(user.id, msg.text)
    # کلمه‌ی عادی مثل «کار» از کسی که اصلاً بازی نمی‌کنه: بی‌صدا نادیده گرفته می‌شه.
    # فقط دستور صریح (/دستور یا @ربات) از غیربازیکن جواب می‌گیره.
    explicit = msg.text.lstrip().startswith(("/", "@"))
    if not explicit and not has_char(user_by_id(user.id)) and not is_admin(user.id):
        return
    if flooding(user.id):      # اسپم دستور قبل از هر کار سنگین (API عضویت، تیک‌ها) قطع می‌شه
        return
    if gated:
        ok, payload = await check_membership(ctx, user.id)
        if not ok:
            if _member_nag_ok(user.id):
                text, kb = payload
                await msg.reply_text(text, reply_markup=kb)
            return
    touch_chat(chat, user.id)
    await boss_tick(ctx, chat.id)
    await season_tick(ctx, chat.id)
    weekly_tick()
    await world_tick(ctx, chat.id)
    await chest_tick(ctx, chat.id)
    await digest_tick(ctx, chat.id)
    cmd, args = parsed
    if cmd.admin and not is_admin(user.id):
        return
    u = get_user(user)
    if cmd.fn is not cmd_start and not has_char(u) and not is_admin(user.id):
        return await nag_create(update, ctx)
    lvl = level_of(u["xp"])
    if cmd.level and lvl < cmd.level and not is_admin(user.id):
        return await msg.reply_text(
            f"🔒 این قابلیت از لول {cmd.level} باز می‌شه. لول تو: {lvl}\n"
            "با کار کردن، پوینت گرفتن و بازی XP جمع کن.")
    await cmd.fn(update, ctx, args)
    if cmd.fn is not cmd_race:
        await maybe_race_nudge(update, ctx)
    await ach_announce(ctx, chat.id, user.id)


async def private_router(update, ctx):
    msg, user = update.message, update.effective_user
    if is_banned(user.id) and not is_admin(user.id):
        return
    text = msg.text.translate(NORMALIZE).strip()
    parts = text.split()
    first = parts[0].lstrip("/").split("@")[0].lower() if parts else ""
    if text.startswith("/") and first in ("start", "شروع"):
        return await cmd_start(update, ctx, parts[1:])
    state = ctx.user_data.get("creating")
    if state and not text.startswith("/"):
        name = re.sub(r"\s+", " ", text)
        if not NAME_RE.fullmatch(name):
            return await msg.reply_text("اسم نامعتبره. ۲ تا ۱۶ حرف (فارسی/انگلیسی/عدد) بفرست.")
        ctx.user_data.pop("creating", None)
        u = get_user(user)
        if create_character(user.id, state["gender"], state["cls"], name, state.get("race", "")):
            await msg.reply_text(created_text(user_by_id(user.id)), reply_markup=growth_kb(ctx, user.id))
            return await send_event_sticker(ctx, update.effective_chat.id, "created", 1.0)
        return await msg.reply_text("شخصیتت قبلاً ساخته شده.")
    u = get_user(user)
    if has_char(u):
        return await msg.reply_text("🎮 بازی فقط داخل گروه‌ها انجام می‌شه. برای دیدن دستورها توی گروه «راهنما» رو بزن.\n"
                                    "گروه نداری؟ ربات رو به یه گروه اضافه کن 👇", reply_markup=growth_kb(ctx, user.id))
    await msg.reply_text("برای ساخت شخصیت /start رو بزن.")


async def callbacks(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q:
        return
    if not q.message:
        return await q.answer()
    if is_banned(q.from_user.id) and not is_admin(q.from_user.id):
        return await q.answer()
    data = q.data or ""
    chat = q.message.chat
    if chat.type == "private":
        if data.startswith("char_"):
            return await character_callbacks(update, ctx)
        return await q.answer("بازی فقط در گروه‌ها قابل اجراست.", show_alert=True)
    if chat.type not in ("group", "supergroup"):
        return await q.answer()
    if not is_admin(q.from_user.id) and (REQUIRED_CHANNEL or REQUIRED_GROUP):
        ok, payload = await check_membership(ctx, q.from_user.id)
        if not ok:
            text, kb = payload
            await q.answer("عضویتت هنوز تأیید نشده.", show_alert=True)
            return await q.message.reply_text(text, reply_markup=kb)
    if data.startswith("qs_"):
        return await cb_quick_start(update, ctx)
    u = get_user(q.from_user)
    if not has_char(u) and not is_admin(q.from_user.id):
        return await q.answer("اول شخصیت بساز: توی گروه بنویس «شروع».", show_alert=True)
    handler = CALLBACKS.get(data.split(":", 1)[0])
    if handler:
        await handler(update, ctx)
        return await ach_announce(ctx, chat.id, q.from_user.id)
    await q.answer()


async def on_error(update, ctx):
    logging.error("Unhandled error", exc_info=ctx.error)
    if isinstance(ctx.error, NetworkError):
        return
    try:
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text("⚠️ یه خطای داخلی پیش اومد. دوباره تلاش کن.")
    except Exception:
        logging.debug("on_error: reply failed", exc_info=True)


# ============================== ساخت شخصیت (فقط در پیوی) ==============================
def gender_kb():
    return Markup([[Btn(GENDERS["m"], "char_gender:m"), Btn(GENDERS["f"], "char_gender:f")]])


def race_kb(gender):
    return Markup([[Btn(f"{v[0]} {v[1]} ({v[2]})", f"char_race:{gender}:{k}")] for k, v in RACES.items()])


def class_kb(gender, race):
    return Markup([[Btn(v[0], f"char_class:{gender}:{race}:{k}")] for k, v in CLASSES.items()])


def create_character(uid, gender, cls, name, race):
    if gender not in GENDERS or cls not in CLASSES or race not in RACES:
        return False
    with tx():
        u = user_by_id(uid)
        if not u or has_char(u):
            return False
        db.execute("UPDATE users SET gender=?, cls=?, race=?, created=?, name=? WHERE id=?",
                   (gender, cls, race, time.time(), name, uid))
        ensure_hero_code(uid)
        if u["referred_by"]:   # با لینک دعوت یه دوست اومده: هدیه‌ی خوش‌آمد، و به دوستش خبر می‌دیم
            add_coins(uid, REF_WELCOME)
            give_item(uid, "egg1")
            notify(u["referred_by"], f"🤝 {name} با لینک دعوت تو شخصیت ساخت!\n"
                                     f"🏆 وقتی به لول ۵ برسه، جایزه‌ی دعوتت ({REF_REWARD:,} سکه + 🥚 تخم) می‌رسه.")
    return True


def created_text(u):
    code = ensure_hero_code(u["id"])
    race = RACES.get(u["race"])
    return (f"🎉 شخصیتت ساخته شد!\n━━━━━━━━━━━━━━\n"
            f"👤 {u['name']}  {GENDERS[u['gender']]}\n"
            f"🆔 کد قهرمان: {code}\n"
            + (f"🧬 {race[0]} {race[1]} ({race[2]})\n✅ {race[3]}\n⚠️ {race[4]}\n" if race else "")
            + f"🎭 {CLASSES[u['cls']][0]}\n✨ {CLASSES[u['cls']][1]}\n"
            "━━━━━━━━━━━━━━\n"
            "⭐ لول ۱ شدی!\n\n"
            "🔥 چطور پول و XP دربیاری؟\n"
            "• «کار» → سکه + XP (هر ۵ دقیقه)\n"
            "• «پوینت» → سکه رایگان\n"
            "• از لول ۲: «ماجراجویی» و «جایزه» روزانه\n\n"
            "🚀 قدم بعدی:\n"
            "۱. همین‌جا توی گروه بازی رو شروع کن\n"
            "۲. بنویس «سرآغاز» (جایزه‌های شروع) یا «راهنمای الدوریا»\n"
            "۳. «فروشگاه» رو ببین و تجهیزات کلاس خودت رو بخر\n"
            "۴. «وضعیت قهرمان» برای دیدن کارت کامل قهرمانت\n\n"
            "💡 کلاس تو وسایل مخصوص خودش رو داره — جادوگر عصا می‌گیره، جنگجو شمشیر!\n"
            "🔒 بازی فقط داخل گروه فعال هست.")


@command("start", "شروع")
async def cmd_start(update, ctx, args):
    user, msg = update.effective_user, update.message
    if not user or user.is_bot or not msg:
        return
    u = get_user(user)
    if update.effective_chat.type != "private":
        if has_char(u):
            return await msg.reply_text("✅ شخصیتت آماده‌ست؛ بازی رو همین‌جا با دستورهای گروه انجام بده.\nبنویس «راهنما» یا «سرآغاز».")
        return await nag_create(update, ctx, force=True)
    ctx.user_data.pop("creating", None)
    # عضویت اجباری اینجا چک نمی‌شه تا کاربر اول شخصیتش رو بسازه (ریزش کمتر)؛
    # اولین دستور داخل گروه عضویت رو چک می‌کنه.
    ref_note = ""
    if args and args[0].startswith("ref_") and args[0][4:].isdigit() and register_ref(u, int(args[0][4:])):
        ref_note = ("🤝 یه دوستت دعوتت کرده! با ساخت شخصیت هدیه‌ی ویژه می‌گیری "
                    f"({REF_WELCOME:,} سکه + 🥚 تخم) 🎁\n\n")
    if has_char(u):
        return await msg.reply_text(
            f"🏰 خوش برگشتی {u['name']}!\n━━━━━━━━━━━━━━\n"
            f"{GENDERS[u['gender']]} | {CLASSES[u['cls']][0]} | لول {level_of(u['xp'])}\n\n"
            "🎮 برو توی گروه و بازی کن.\n"
            "برای شروع سریع بنویس «سرآغاز» یا «راهنما».\n\n"
            "👥 بازی با دوستا جذاب‌تره! ربات رو به گروهت اضافه کن یا دوستات رو دعوت کن 👇",
            reply_markup=growth_kb(ctx, user.id))
    await msg.reply_text(
        ref_note +
        "⚔️ به سرزمین ماجراجویی خوش اومدی!\n━━━━━━━━━━━━━━\n"
        "اینجا کار می‌کنی، غول می‌کشی، همراه می‌پرورونی و با دوستات رقابت می‌کنی.\n\n"
        "🌟 اول شخصیتت رو بساز. جنسیت رو انتخاب کن:",
        reply_markup=gender_kb())


async def character_callbacks(update, ctx):
    q = update.callback_query
    u = get_user(q.from_user)
    if has_char(u):
        return await q.answer("شخصیتت قبلاً ساخته شده.", show_alert=True)
    parts = (q.data or "").split(":")
    action = parts[0]
    if action == "char_gender" and len(parts) == 2 and parts[1] in GENDERS:
        g = parts[1]
        await q.answer()
        return await safe_edit(
            q, f"{GENDERS[g]} انتخاب شد.\n\nحالا نژاد شخصیتت رو انتخاب کن (دائمیه):\n\n" + race_list_text(), race_kb(g))
    if action == "char_race" and len(parts) == 3 and parts[1] in GENDERS and parts[2] in RACES:
        g, r = parts[1], parts[2]
        await q.answer()
        return await safe_edit(
            q, f"{GENDERS[g]} • {RACES[r][0]} {RACES[r][1]}\n\nحالا کلاس شخصیتت رو انتخاب کن:\n\n" +
            "\n".join(f"{v[0]} — {v[1]}" for v in CLASSES.values()), class_kb(g, r))
    if action in ("char_class", "char_ask", "char_done") and len(parts) == 4 \
            and parts[1] in GENDERS and parts[2] in RACES and parts[3] in CLASSES:
        g, r, c = parts[1], parts[2], parts[3]
        tg_name = clean_name(q.from_user.first_name)
        if action == "char_class":
            await q.answer()
            kb = Markup([
                [Btn(f"✅ همین اسم: {tg_name[:20]}", f"char_done:{g}:{r}:{c}")],
                [Btn("✏️ اسم دلخواه", f"char_ask:{g}:{r}:{c}")],
                [Btn("↩️ برگشت", f"char_race:{g}:{r}")]])
            return await safe_edit(
                q, f"{GENDERS[g]} | {RACES[r][0]} {RACES[r][1]} | {CLASSES[c][0]}\n✨ {CLASSES[c][1]}\n\nاسم شخصیتت چی باشه؟", kb)
        if action == "char_ask":
            ctx.user_data["creating"] = {"gender": g, "race": r, "cls": c}
            await q.answer()
            return await safe_edit(q, "✏️ اسم شخصیتت رو بفرست (۲ تا ۱۶ حرف، فارسی/انگلیسی/عدد).")
        ctx.user_data.pop("creating", None)
        if create_character(q.from_user.id, g, c, tg_name, r):
            await q.answer("شخصیت ساخته شد! 🎉")
            await safe_edit(q, created_text(user_by_id(q.from_user.id)), growth_kb(ctx, q.from_user.id))
            return await send_event_sticker(ctx, q.message.chat_id, "created", 1.0)
        return await q.answer("ساخت شخصیت انجام نشد.", show_alert=True)
    await q.answer()


# ============================== راهنما و پروفایل ==============================
LINE = "━━━━━━━━━━━━━━"


def render_hero_card(u):
    """ساخت کارت تصویری قهرمان در حافظه؛ وابستگی Pillow در صورت نصب استفاده می‌شود."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None

    W, H = 1280, 720
    im = Image.new("RGB", (W, H))
    px = im.load()
    for y in range(H):
        t = y / max(1, H - 1)
        c = (int(10 + 13*t), int(17 + 15*t), int(39 + 34*t))
        for x in range(W):
            glow = max(0.0, 1 - (((x-1030)/620)**2 + ((y-70)/500)**2)**0.5) * 22
            px[x, y] = (min(255, c[0]+int(glow*.25)), min(255, c[1]+int(glow*.45)), min(255, c[2]+int(glow)))

    d = ImageDraw.Draw(im)
    # Fonts: RAQM shapes Persian text when the host has libraqm; graceful fallback otherwise.
    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    bold_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    def load_font(paths, size):
        for path in paths:
            if os.path.exists(path):
                try:
                    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
                except Exception:
                    try: return ImageFont.truetype(path, size)
                    except Exception: pass
        try:
            return ImageFont.load_default(size)      # Pillow 10.1+: فونت داخلی با اندازه‌ی دلخواه
        except Exception:
            return ImageFont.load_default()
    f_small = load_font(font_paths, 25)
    f_mid = load_font(font_paths, 31)
    f_big = load_font(bold_paths, 58)
    f_title = load_font(bold_paths, 34)
    # فونت TrueType و libraqm برای نوشتن درست متن فارسی لازمه؛ اگه سرور نداشت، کارت انگلیسی/ساده ساخته می‌شه.
    try:
        from PIL import features as _pil_features
        _raqm = bool(_pil_features.check("raqm"))
    except Exception:
        _raqm = False
    can_rtl = _raqm and isinstance(f_big, ImageFont.FreeTypeFont)

    def put(xy, text, **kw):
        """متن‌نویسی ضدخطا: اگه فونت/راکم پارامتری رو نپذیرفت، بدون اون پارامتر دوباره تلاش می‌کنه."""
        for drop in ((), ("direction", "features", "language"), ("direction", "features", "language", "anchor")):
            args = {k: v for k, v in kw.items() if k not in drop}
            try:
                d.text(xy, text, **args)
                return
            except Exception:
                continue

    # Decorative frame and header
    d.rounded_rectangle((34, 34, W-34, H-34), radius=34, outline=frame_color(u),
                        width=3 if u["frame_key"] in ("", "classic") else 7)
    d.rounded_rectangle((65, 65, W-65, 165), radius=25, fill=(22, 35, 73), outline=(79, 104, 170), width=2)
    put((W-95, 94), "ELDORIA  /  HERO ARCHIVE", font=f_title, fill=(235, 220, 170), anchor="ra")

    name = str(u["name"] or "Hero")[:28]
    lvl = level_of(u["xp"])
    rank = _hero_rank(u, "xp")
    bal = db.execute("SELECT amount FROM bank WHERE user_id=?", (u["id"],)).fetchone()
    power = int(duel_power(u))
    ach_count = db.execute("SELECT COUNT(*) FROM achievements WHERE user_id=?", (u["id"],)).fetchone()[0]
    class_name = CLASSES.get(u["cls"], ("Adventurer",))[0]

    if can_rtl:
        put((W-100, 225), name, font=f_big, fill=(255, 255, 255), anchor="ra", direction="rtl")
        put((W-100, 300), f"{class_name}   •   {title_of(lvl)}", font=f_mid, fill=(177, 197, 239), anchor="ra", direction="rtl")
    else:
        en_cls = {"warrior": "Warrior", "mage": "Mage", "hunter": "Hunter", "ninja": "Ninja", "alchemist": "Alchemist"}
        race = RACES.get(u["race"])
        put((W-100, 225), name if name.isascii() else f"Hero {ensure_hero_code(u['id'])}", font=f_big,
            fill=(255, 255, 255), anchor="ra")
        put((W-100, 300), f"{en_cls.get(u['cls'], 'Adventurer')}" + (f"  -  {race[2]}" if race else "")
            + f"  -  Level {lvl}", font=f_mid, fill=(177, 197, 239), anchor="ra")
    d.rounded_rectangle((95, 215, 390, 565), radius=28, fill=(25, 40, 82), outline=(112, 133, 194), width=2)
    put((242, 285), "LEVEL", font=f_mid, fill=(180, 197, 232), anchor="mm")
    put((242, 365), str(lvl), font=load_font(bold_paths, 92), fill=(255, 221, 139), anchor="mm")
    put((242, 465), f"GLOBAL RANK  #{rank}", font=f_small, fill=(210, 222, 246), anchor="mm")
    if u["prestige"]:
        put((242, 520), f"REBIRTH  x{u['prestige']}", font=f_small, fill=(255, 221, 139), anchor="mm")

    stats = [
        ("COMBAT POWER", f"{power:,}"),
        ("COINS", f"{u['coins']:,}"),
        ("BANK", f"{(bal['amount'] if bal else 0):,}"),
        ("DUEL WINS", f"{u['duel_wins']:,}"),
        ("BOSS WINS", f"{u['boss_kills']:,}"),
        ("MEDALS", f"{ach_count}/{len(ACHS)}"),
    ]
    x0, y0, cw, ch, gap = 445, 375, 220, 112, 22
    for i, (label, value) in enumerate(stats):
        col, row = i % 3, i // 3
        x, y = x0 + col*(cw+gap), y0 + row*(ch+18)
        d.rounded_rectangle((x, y, x+cw, y+ch), radius=20, fill=(26, 43, 87), outline=(70, 94, 154), width=2)
        put((x+cw//2, y+33), label, font=f_small, fill=(164, 185, 226), anchor="mm")
        put((x+cw//2, y+78), value, font=f_title, fill=(255, 255, 255), anchor="mm")

    put((W-95, H-88), "YOUR LEGEND IS STILL BEING WRITTEN", font=f_small, fill=(157, 178, 218), anchor="ra")
    out = BytesIO()
    im.save(out, format="PNG", optimize=True)
    out.seek(0)
    out.name = "eldoria_hero_card.png"
    return out


@command("کارت تصویری", "پروفایل تصویری", "profilecard")
async def cmd_profile_card(update, ctx, args):
    msg = update.message
    rt = msg.reply_to_message
    if rt and rt.from_user and not rt.from_user.is_bot and rt.from_user.id != update.effective_user.id:
        u = user_by_id(rt.from_user.id)
        if not has_char(u):
            return await msg.reply_text("این بازیکن هنوز شخصیت نساخته.")
    else:
        u = get_user(update.effective_user)
    try:
        card = render_hero_card(u)
    except Exception:
        logging.exception("hero card render failed")
        card = False
    if card is None:
        return await msg.reply_text("برای ساخت کارت تصویری، کتابخانه Pillow را نصب کن: pip install Pillow")
    if card is False:
        text, kb = status_view(update.effective_user.id, u["id"], 1, ctx.bot.username)
        return await msg.reply_text("🖼 ساخت کارت تصویری روی این سرور ممکن نشد؛ اینم وضعیت قهرمان:\n\n" + text,
                                    parse_mode="HTML", reply_markup=kb)
    await msg.reply_photo(photo=card, caption=f"🌌 کارت قهرمان {u['name']} در الدوریا")


# ============================== کار، پوینت، ماجراجویی، جایزه ==============================
@command("کار", "work")
async def cmd_work(update, ctx, args):
    u = get_user(update.effective_user)
    uid = u["id"]
    left = cd_left(u, "last_work", WORK_COOLDOWN)
    if left > 0:
        return await update.message.reply_text(f"⏳ {fmt_time(left)} دیگه می‌تونی کار کنی.")
    gain = (random.randint(8, 14) + level_of(u["xp"]) + best_power(uid, "tool")
            + JOB_WORK.get(u["job"], 0) + (2 if u["cls"] == "hunter" else 0))
    if u["cls"] == HIDDEN_CLASS:
        gain = int(gain * HIDDEN_MULT)
    gain = int(gain * race_mod(uid, "work") * prestige_coin_mult(uid))
    bonus = guild_bonus(uid)
    gain = int(gain * (1 + bonus / 100))
    ev_mult, ev_label = event_mult()
    pet_c, fal_c = pet_bonus(uid, "coins"), fal_bonus(uid, "coins")
    gain = int(gain * ev_mult * season_perk("work_coins") * (1 + (pet_c + fal_c) / 100))
    chat_id = update.effective_chat.id
    forge_level = city_building_level(chat_id, "آهنگری") if update.effective_chat.type in ("group", "supergroup") else 0
    academy_level = city_building_level(chat_id, "آکادمی") if update.effective_chat.type in ("group", "supergroup") else 0
    mine_level = city_building_level(chat_id, "معدن") if update.effective_chat.type in ("group", "supergroup") else 0
    if forge_level:
        gain = int(gain * (1 + min(0.20, forge_level * 0.02)))
    married = spouse_of(uid) is not None
    if married:
        gain = int(gain * (1 + MARRY_BONUS / 100))
    city_project_note = ""
    with tx():
        db.execute("UPDATE users SET coins=coins+?, last_work=?, work_count=work_count+1 WHERE id=?",
                   (gain, time.time(), uid))
        bump(uid, "work")
        city_profile = ensure_city_profile(chat_id) if update.effective_chat.type in ("group", "supergroup") and city_level(chat_id) > 0 else None
        specialty_xp = 1 if city_profile and city_profile["specialty"] == "academy" else 0
        xp, note = grant_xp(uid, 6 + min(5, academy_level) + specialty_xp)
        if mine_level:
            resource_col = random.choices(["wood", "stone", "iron"], [50, 35, 15])[0]
            profile = ensure_city_profile(chat_id)
            resource_gain = random.randint(1, max(1, mine_level))
            if profile["specialty"] == "industry":
                resource_gain += 1
            city_resources(chat_id)
            cap = city_capacity(chat_id, resource_col)
            current = db.execute(f"SELECT {resource_col} AS amount FROM city_resources WHERE chat_id=?", (chat_id,)).fetchone()["amount"]
            actual_gain = max(0, min(resource_gain, cap - current))
            if actual_gain:
                db.execute(f"UPDATE city_resources SET {resource_col}={resource_col}+? WHERE chat_id=?", (actual_gain, chat_id))
                db.execute(f"INSERT INTO city_contributions(chat_id,user_id,{resource_col},updated) VALUES(?,?,?,?) "
                           f"ON CONFLICT(chat_id,user_id) DO UPDATE SET {resource_col}={resource_col}+excluded.{resource_col},updated=excluded.updated",
                           (chat_id,uid,actual_gain,time.time()))
                if city_level(chat_id) > 0:
                    project_result = city_project_progress(chat_id, resource_col, actual_gain)
                    if project_result and project_result.get("completed"):
                        city_project_note = f"\n🎉 پروژه‌ی {project_result['title']} تکمیل شد! +{project_result['renown']} آوازه‌ی شهر"
            resource_gain = actual_gain
    perks = []
    if bonus:
        perks.append(f"🏰 انجمن +{bonus}٪")
    if married:
        perks.append(f"💍 همسر +{MARRY_BONUS}٪")
    if pet_c:
        perks.append(f"🐾 همراه +{pet_c:.0f}٪")
    if fal_c:
        perks.append(f"🔮 فال +{fal_c:.0f}٪")
    if ev_mult > 1:
        perks.append(f"{ev_label} ×{ev_mult:g}")
    if season_perk("work_coins") > 1:
        perks.append(f"{season_theme(season_now()['no'])[0]} مزیت فصل +{int(round((season_perk('work_coins') - 1) * 100))}٪")
    if forge_level:
        perks.append(f"⚒️ آهنگری شهر +{min(20, forge_level * 2)}٪ سکه")
    if academy_level:
        perks.append(f"📚 آکادمی شهر +{min(5, academy_level)} XP")
    if mine_level:
        resource_label = {"wood":"چوب","stone":"سنگ","iron":"آهن"}[resource_col]
        perks.append(f"⛏ معدن شهر +{resource_gain} {resource_label}")
    story = random.choice(WORK_STORIES.get(u["job"], WORK_STORIES[""]))
    text = f"{story}\n━━━━━━━━━━━━━━\n💰 +{gain:,} سکه\n✨ +{xp} XP"
    if perks:
        text += "\n" + "  ".join(perks)
    chat_score(update.effective_chat.id, 2)
    await reply_game(update, ctx, text + note + city_project_note, "work")


def city_level(chat_id):
    r = db.execute("SELECT level FROM cities WHERE chat_id=?", (chat_id,)).fetchone()
    return r["level"] if r else 0


def point_cooldown(level):
    return max(POINT_MIN, POINT_BASE - POINT_STEP * level)


def upgrade_cost(level):
    return 1500 * (level + 1)


@command("پوینت", "point")
async def cmd_point(update, ctx, args):
    chat_id = update.effective_chat.id
    u = get_user(update.effective_user)
    uid = u["id"]
    cd = point_cooldown(city_level(chat_id))
    # کول‌داون پوینت سراسری است؛ تعویض گروه راه دورزدن زمان انتظار نیست.
    r = db.execute("SELECT ts, cooldown FROM global_point_cooldown WHERE user_id=?", (uid,)).fetchone()
    left = (r["ts"] if r else 0) + (r["cooldown"] if r else cd) - time.time()
    if left > 0:
        return await update.message.reply_text(f"⏳ {fmt_time(left)} دیگه می‌تونی پوینت بگیری.")
    gain = random.randint(3, 7) + level_of(u["xp"]) // 5
    if u["job"] == "تاجر":
        gain *= 2
    with tx():
        db.execute("UPDATE users SET coins=coins+? WHERE id=?", (gain, uid))
        now_point = time.time()
        db.execute("INSERT INTO global_point_cooldown(user_id,ts,cooldown) VALUES(?,?,?) "
                   "ON CONFLICT(user_id) DO UPDATE SET ts=excluded.ts,cooldown=excluded.cooldown",
                   (uid, now_point, cd))
        # جدول قدیمی برای سازگاری با نسخه‌های قبلی حفظ می‌شود.
        db.execute("INSERT INTO last_point(user_id, chat_id, ts) VALUES(?,?,?) "
                   "ON CONFLICT(user_id, chat_id) DO UPDATE SET ts=excluded.ts",
                   (uid, chat_id, now_point))
        bump(uid, "point")
        xp, note = grant_xp(uid, 4)
    await reply_game(update, ctx, f"⭐ پوینت گرفتی!\n━━━━━━━━━━━━━━\n💰 +{gain} سکه\n✨ +{xp} XP" + note, "point", STICKER_CHANCE * 0.6)
    chat_score(update.effective_chat.id, 1)


@command("جایزه", "daily", level=2)
async def cmd_daily(update, ctx, args):
    u = get_user(update.effective_user)
    uid = u["id"]
    left = cd_left(u, "last_daily", DAILY_COOLDOWN)
    if left > 0:
        return await update.message.reply_text(f"⏳ {fmt_time(left)} دیگه می‌تونی جایزه بگیری.")
    streak = u["streak"] + 1 if time.time() - u["last_daily"] < 48 * 3600 else 1
    coins = 30 + 10 * min(streak - 1, 6)
    with tx():
        db.execute("UPDATE users SET coins=coins+?, last_daily=?, streak=? WHERE id=?",
                   (coins, time.time(), streak, uid))
        xp, note = grant_xp(uid, 20)
    await reply_game(
        update, ctx,
        f"🎁 جایزه‌ی روزانه‌ت رسید!\n━━━━━━━━━━━━━━\n💰 +{coins} سکه\n✨ +{xp} XP\n"
        f"{'🔥' * min(streak, 7)} {streak} روز پشت‌سرهم\n💡 فردا هم بیا تا جایزه بزرگ‌تر بشه!" + note,
        "daily", 1.0)
    chat_score(update.effective_chat.id, 3)


# ============================== شغل و ماموریت ==============================
@command("شغل", "job", args=True, level=5)
async def cmd_job(update, ctx, args):
    u = get_user(update.effective_user)
    lvl = level_of(u["xp"])
    if not args:
        lines = [f"{n} (از لول {lv}) — {d}" for n, (lv, d) in JOBS.items()]
        return await update.message.reply_text(
            f"💼 شغل فعلی: {u['job'] or 'بیکار'}\n\n" + "\n".join(lines) +
            f"\n\nبرای انتخاب بنویس: شغل کارگر\n(تغییر شغل {JOB_CHANGE_COST} سکه هزینه داره)")
    name = args[0]
    if name not in JOBS:
        return await update.message.reply_text("این شغل وجود نداره. بنویس «شغل» تا لیست رو ببینی.")
    need = JOBS[name][0]
    if lvl < need and not is_admin(u["id"]):
        return await update.message.reply_text(f"🔒 این شغل از لول {need} باز می‌شه.")
    if u["job"] == name:
        return await update.message.reply_text("همین الان همین شغل رو داری.")
    cost = JOB_CHANGE_COST if u["job"] else 0
    with tx():
        if cost and not spend(u["id"], cost):
            ok = False
        else:
            db.execute("UPDATE users SET job=? WHERE id=?", (name, u["id"]))
            ok = True
    if not ok:
        return await update.message.reply_text(f"برای تغییر شغل {cost} سکه لازمه.")
    await update.message.reply_text(f"💼 حالا {name} هستی! ({JOBS[name][1]})")


@command("ماموریت", "missions", level=6)
async def cmd_missions(update, ctx, args):
    uid = get_user(update.effective_user)["id"]
    with tx():
        db.execute("INSERT OR IGNORE INTO daily_stats(user_id, day) VALUES(?, ?)", (uid, today()))
        row = db.execute("SELECT * FROM daily_stats WHERE user_id=? AND day=?", (uid, today())).fetchone()
        claimed = set(filter(None, row["claimed"].split(",")))
        lines, got_coins, got_xp = [], 0, 0
        for key, target, label, coins, xp in MISSIONS:
            prog = row[key]
            if key in claimed:
                status = "✅ جایزه‌ش رو گرفتی"
            elif prog >= target:
                claimed.add(key)
                got_coins += coins
                got_xp += xp
                status = f"🎉 تموم شد! +{coins} سکه و +{xp} XP"
            else:
                status = f"{prog}/{target}"
            lines.append(f"• {label} ({coins} سکه): {status}")
        note = ""
        if got_coins:
            db.execute("UPDATE daily_stats SET claimed=? WHERE user_id=? AND day=?",
                       (",".join(sorted(claimed)), uid, today()))
            add_coins(uid, got_coins)
            _, note = grant_xp(uid, got_xp)
    await update.message.reply_text("📋 ماموریت‌های امروز\n\n" + "\n".join(lines) + note)


# ============================== فروشگاه و کوله ==============================
SHOP_PER_PAGE = 5


def shop_main_view(uid):
    u = user_by_id(uid)
    cls_name = CLASSES.get(u["cls"], ("",))[0] if u else ""
    race = RACES.get(u["race"]) if u else None
    race_name = f"{race[0]} {race[1]}" if race else "—"
    kb = [[Btn(label, f"shop:{uid}:{cat}:0")] for cat, label in CATEGORIES.items()]
    rar = "  ".join(f"{v[0]} {v[1]}" for v in RARITY.values())
    text = (f"🏪 بازار بزرگ الدوریا\n━━━━━━━━━━━━━━\n"
            f"💰 سکه‌ات: {u['coins']:,}   ⭐ لول: {level_of(u['xp'])}\n"
            f"🎭 کلاس: {cls_name}   🧬 نژاد: {race_name}\n\n"
            f"📖 درجه‌های کمیابی:\n{rar}\n\n"
            "دسته‌ی مورد نظرت رو انتخاب کن:\n"
            "💡 وسایل مخصوص کلاس خودت فقط برای تو نمایش داده می‌شه.\n"
            "🗺 غنیمت‌های ویژه فقط از ماجراجویی و سرداب میان.")
    return text, Markup(kb)


def shop_cat_view(cat, u, page=0):
    uid, lvl, have = u["id"], level_of(u["xp"]), owned(u["id"])
    entries, hidden = [], 0
    for key, (name, c, _p, minlvl, power, desc) in sorted(ITEMS.items(), key=lambda kv: (kv[1][3], kv[1][2])):
        if c != cat or key in HIDDEN_ITEMS:
            continue
        if not item_usable(u, key):
            hidden += 1
            continue
        entries.append((key, name, minlvl, power, desc))
    pages = max(1, (len(entries) + SHOP_PER_PAGE - 1) // SHOP_PER_PAGE)
    page = max(0, min(page, pages - 1))
    lines = [f"{CATEGORIES[cat]}   (صفحه {page + 1}/{pages})", "━━━━━━━━━━━━━━",
             f"💰 سکه‌ات: {u['coins']:,}   ⭐ لول: {lvl}", ""]
    kb = []
    for key, name, minlvl, power, desc in entries[page * SHOP_PER_PAGE:(page + 1) * SHOP_PER_PAGE]:
        price = item_price(u, key)
        stats = f"💰 {price:,} • ⭐ لول {minlvl}" + (f" • 💪 قدرت {power}" if cat != "misc" else "")
        lines.append(f"{rarity_label(key)}  {name}{req_label(key)}\n   {stats}\n   ✨ {desc}")
        if lvl < minlvl and not is_admin(uid):
            lines.append(f"   🔒 قفله — با رسیدن به لول {minlvl} باز می‌شه\n")
        elif cat != "misc" and key in have:
            lines.append("   ✅ داری\n")
        else:
            lines.append("")
            kb.append([Btn(f"🛒 {name} • {price:,}", f"buy:{uid}:{key}:{page}")])
    if not entries:
        lines.append("هیچ وسیله‌ای برای کلاس/شغل تو در این دسته نیست.")
    if hidden:
        lines.append(f"🔐 {hidden} وسیله‌ی مخصوص کلاس یا شغل‌های دیگه مخفیه.")
    nav = []
    if page > 0:
        nav.append(Btn("◀️ قبلی", f"shop:{uid}:{cat}:{page - 1}"))
    if page < pages - 1:
        nav.append(Btn("بعدی ▶️", f"shop:{uid}:{cat}:{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([Btn("⬅️ برگشت", f"shop:{uid}:main:0")])
    return "\n".join(lines), Markup(kb)


@command("فروشگاه", "shop")
async def cmd_shop(update, ctx, args):
    uid = get_user(update.effective_user)["id"]
    text, kb = shop_main_view(uid)
    await update.message.reply_text(text, reply_markup=kb)


async def _own_panel(q, owner):
    """دکمه‌های پنل‌های شخصی فقط برای صاحب پیام کار می‌کنن."""
    if q.from_user.id != owner:
        await q.answer("این پنل برای تو نیست؛ خودت دستورش رو بزن.", show_alert=True)
        return False
    return True


async def cb_shop(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) not in (3, 4) or parts[1] != str(q.from_user.id):
        return await q.answer("این پنل برای تو نیست؛ خودت «فروشگاه» رو بزن.", show_alert=True)
    cat = parts[2]
    if cat != "main" and cat not in CATEGORIES:
        return await q.answer()
    page = int(parts[3]) if len(parts) == 4 and parts[3].isdigit() else 0
    u = get_user(q.from_user)
    text, kb = shop_main_view(u["id"]) if cat == "main" else shop_cat_view(cat, u, page)
    await q.answer()
    await safe_edit(q, text, kb)


def buy_item(uid, key):
    if key not in ITEMS or key in HIDDEN_ITEMS:
        return False, "🚫 این وسیله نامعتبره."
    name, cat, _, minlvl, power, _ = ITEMS[key]
    with tx():
        u = user_by_id(uid)
        if not item_usable(u, key):
            who = req_text(key) or "جنگجو و نینجا"
            return False, f"🔐 این وسیله فقط برای {who} قابل خریده."
        if level_of(u["xp"]) < minlvl and not is_admin(uid):
            return False, f"🔒 این وسیله از لول {minlvl} باز می‌شه؛ هنوز زوده!"
        if cat == "misc":
            if qty(uid, key) >= CONSUMABLE_MAX:
                return False, f"🎒 کوله‌ات پره! حداکثر {CONSUMABLE_MAX} تا از این رو می‌تونی داشته باشی."
        elif qty(uid, key) > 0:
            return False, "✅ این وسیله رو قبلاً داری."
        elif db.execute("SELECT 1 FROM market WHERE seller=? AND item=?", (uid, key)).fetchone():
            return False, "🏷 این وسیله رو الان توی بازار گذاشتی."
        price = item_price(u, key)
        if not spend(uid, price):
            return False, f"💸 سکه‌ات کافی نیست! قیمت: {price:,} • کمبود: {price - u['coins']:,}"
        db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                   "ON CONFLICT(user_id, item) DO UPDATE SET qty=qty+1", (uid, key))
        msg = f"🛍✨ {name} مال توئه! (−{price:,} سکه)\n{rarity_label(key)}"
        if cat in SLOTS:
            cur = db.execute("SELECT item FROM equipped WHERE user_id=? AND slot=?", (uid, cat)).fetchone()
            if not cur or cur["item"] not in ITEMS or enhanced_power(uid, cur["item"]) < enhanced_power(uid, key):
                db.execute("INSERT INTO equipped(user_id, slot, item) VALUES(?,?,?) "
                           "ON CONFLICT(user_id, slot) DO UPDATE SET item=excluded.item", (uid, cat, key))
                msg += " — خودکار فعال شد ⚡"
    return True, msg


async def cb_buy(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) not in (3, 4) or parts[1] != str(q.from_user.id):
        return await q.answer("این پنل برای تو نیست؛ خودت «فروشگاه» رو بزن.", show_alert=True)
    ok, msg = buy_item(q.from_user.id, parts[2])
    await q.answer(msg, show_alert=True)
    if ok:
        page = int(parts[3]) if len(parts) == 4 and parts[3].isdigit() else 0
        text, kb = shop_cat_view(ITEMS[parts[2]][1], user_by_id(q.from_user.id), page)
        await safe_edit(q, text, kb)


def inventory_view(uid):
    have, eq = owned(uid), equipped_items(uid)
    u_row = user_by_id(uid)
    lines, kb = ["🎒 کوله‌پشتی و تجهیزات", "━━━━━━━━━━━━━━", ""], []
    for slot in SLOTS:
        lines.append(SLOT_LABELS[slot])
        keys = sorted((k for k in have if k in ITEMS and ITEMS[k][1] == slot),
                      key=lambda k: ITEMS[k][4], reverse=True)
        if not keys:
            lines.append("— خالی")
        for key in keys:
            active = eq.get(slot) == key
            ok = item_usable(u_row, key)
            mark = "🟢 فعال: " if active else ("▫️ " if ok else "🔒 ")
            lines.append(mark + f"{gear_name(uid, key)}{req_label(key)} — قدرت {enhanced_power(uid, key)}")
            if not active:
                row = [Btn(f"فعال‌سازی {ITEMS[key][0]}", f"equip:{uid}:{key}")] if ok else []
                row.append(Btn(f"فروش +{sell_price(uid, key):,}", f"sell:{uid}:{key}"))
                kb.append(row)
        lines.append("")
    misc = [(k, n) for k, n in have.items() if k in ITEMS and ITEMS[k][1] == "misc"]
    lines.append("🧰 مصرفی‌ها")
    lines.extend(f"{ITEMS[k][0]} × {n}" for k, n in misc) if misc else lines.append("— خالی")
    if kb:
        kb.append([Btn("🔄 تازه‌سازی", f"inv:{uid}:refresh")])
    return "\n".join(lines), (Markup(kb) if kb else None)


@command("کوله", "موجودی", "تجهیزات", "inventory")
async def cmd_inventory(update, ctx, args):
    uid = get_user(update.effective_user)["id"]
    text, kb = inventory_view(uid)
    await update.message.reply_text(text, reply_markup=kb)


def sell_item(uid, key):
    if key not in ITEMS or ITEMS[key][1] not in SLOTS:
        return False, "این وسیله قابل فروش نیست."
    slot = ITEMS[key][1]
    with tx():
        if qty(uid, key) <= 0:
            return False, "این وسیله رو نداری."
        if equipped_items(uid).get(slot) == key:
            return False, "وسیله‌ی فعال رو نمی‌تونی بفروشی؛ اول یه وسیله‌ی دیگه فعال کن."
        price = sell_price(uid, key)
        db.execute("UPDATE items SET qty=0 WHERE user_id=? AND item=?", (uid, key))
        db.execute("DELETE FROM found_items WHERE user_id=? AND item=?", (uid, key))
        db.execute("DELETE FROM item_plus WHERE user_id=? AND item=?", (uid, key))   # تقویت همراه وسیله می‌ره
        add_coins(uid, price)
    return True, f"{ITEMS[key][0]} فروخته شد: +{price:,} سکه"


def equip_item(uid, key):
    if key not in ITEMS or ITEMS[key][1] not in SLOTS:
        return False, "وسیله قابل تجهیز نیست."
    if qty(uid, key) <= 0:
        return False, "این وسیله رو نداری."
    if not item_usable(user_by_id(uid), key):
        return False, f"🔐 این وسیله ویژه‌ی {req_text(key)} هست و برای تو قابل استفاده نیست."
    db.execute("INSERT INTO equipped(user_id, slot, item) VALUES(?,?,?) "
               "ON CONFLICT(user_id, slot) DO UPDATE SET item=excluded.item",
               (uid, ITEMS[key][1], key))
    return True, "تجهیزات فعال تغییر کرد! ✅"


async def cb_inventory(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not await _own_panel(q, int(parts[1]) if parts[1].isdigit() else -1):
        return
    action, uid, arg = parts[0], q.from_user.id, parts[2]
    msg = ""
    if action == "equip":
        ok, msg = equip_item(uid, arg)
    elif action == "sell":
        ok, msg = sell_item(uid, arg)
    await q.answer(msg or None, show_alert=bool(msg and action == "sell"))
    text, kb = inventory_view(uid)
    await safe_edit(q, text, kb)


# ============================== بانک ==============================
def bank_cap(level):
    return BANK_CAP_PER_LEVEL * level


def bank_balance(uid):
    """موجودی بانک با اعمال سود ساعتی (داخل تراکنش صدا بزن اگه می‌خوای تغییر بدی)."""
    r = db.execute("SELECT amount, ts FROM bank WHERE user_id=?", (uid,)).fetchone()
    if not r:
        return 0
    amount, ts, now = r["amount"], r["ts"], time.time()
    hours = int((now - ts) // 3600)
    if hours > 0:
        if amount > 0:
            amount = int(amount * (1 + BANK_RATE) ** min(hours, BANK_MAX_HOURS))
        new_ts = ts + hours * 3600 if hours <= BANK_MAX_HOURS else now
        db.execute("UPDATE bank SET amount=?, ts=? WHERE user_id=?", (amount, new_ts, uid))
    return amount


@command("بانک", "bank", level=3)
async def cmd_bank(update, ctx, args):
    u = get_user(update.effective_user)
    lvl = level_of(u["xp"])
    await update.message.reply_text(
        f"🏦 بانک\n\n💰 پول دستت: {u['coins']:,}\n🏦 تو بانک: {bank_balance(u['id']):,}\n"
        f"📦 ظرفیت بانک: {bank_cap(lvl):,} (با بالا رفتن لول بیشتر می‌شه)\n"
        f"📈 سود: {BANK_RATE * 100:.1f}٪ در هر ساعت\n\n"
        "واریز 100 — گذاشتن پول تو بانک\nبرداشت 100 — برداشتن از بانک\n"
        "(به جای عدد می‌تونی بنویسی: همه)")


@command("واریز", "deposit", args=True, level=3)
async def cmd_deposit(update, ctx, args):
    uid = get_user(update.effective_user)["id"]
    try:
        with tx():
            u = user_by_id(uid)
            lvl = level_of(u["xp"])
            bal = bank_balance(uid)
            room = max(0, bank_cap(lvl) - bal)
            if room <= 0:
                raise _Early(update.message.reply_text(
                    f"🏦 بانکت پره! ظرفیتت {bank_cap(lvl):,} سکه‌ست. با بالا رفتن لول بیشتر می‌شه."))
            amt = parse_amount(args[0], min(u["coins"], room)) if args else None
            if not amt or amt <= 0:
                raise _Early(update.message.reply_text("مثال: واریز 100  یا  واریز همه"))
            if amt > u["coins"]:
                raise _Early(update.message.reply_text("پول دستت کافی نیست."))
            if amt > room:
                raise _Early(update.message.reply_text(f"ظرفیت بانکت فقط {room:,} سکه جا داره."))
            db.execute("UPDATE users SET coins=coins-? WHERE id=?", (amt, uid))
            db.execute("INSERT INTO bank(user_id, amount, ts) VALUES(?,?,?) "
                       "ON CONFLICT(user_id) DO UPDATE SET amount=amount+excluded.amount, ts=excluded.ts",
                       (uid, amt, time.time()))
    except _Early as _e:
        return await _e.coro
    await update.message.reply_text(f"🏦 {amt:,} سکه واریز شد.")


@command("برداشت", "withdraw", args=True, level=3)
async def cmd_withdraw(update, ctx, args):
    uid = get_user(update.effective_user)["id"]
    with tx():
        bal = bank_balance(uid)
        amt = parse_amount(args[0], bal) if args else None
        if not amt or amt <= 0:
            err = "مثال: برداشت 100  یا  برداشت همه"
        elif amt > bal:
            err = "موجودی بانکت کافی نیست."
        else:
            err = None
            db.execute("UPDATE bank SET amount=amount-? WHERE user_id=?", (amt, uid))
            add_coins(uid, amt)
    await update.message.reply_text(err or f"💵 {amt:,} سکه برداشتی.")


# ============================== انتقال پول و جدول‌ها ==============================
def do_transfer(me_id, to_id, amount):
    fee = max(1, int(amount * TRANSFER_FEE))
    with tx():
        me = user_by_id(me_id)
        cap = TRANSFER_DAILY_PER_LEVEL * level_of(me["xp"])
        db.execute("INSERT OR IGNORE INTO daily_stats(user_id, day) VALUES(?, ?)", (me_id, today()))
        sent = db.execute("SELECT sent FROM daily_stats WHERE user_id=? AND day=?",
                          (me_id, today())).fetchone()["sent"]
        if sent + amount > cap:
            return f"سقف انتقال روزانه‌ی تو {cap:,} سکه‌ست (امروز {sent:,} فرستادی)."
        if not spend(me_id, amount + fee):
            return f"پول دستت کافی نیست. ({amount} + {fee} کارمزد)"
        add_coins(to_id, amount)
        db.execute("UPDATE daily_stats SET sent=sent+? WHERE user_id=? AND day=?", (amount, me_id, today()))
    return None


@command("انتقال", "pay", args=True, level=4)
async def cmd_pay(update, ctx, args):
    msg = update.message
    amount = parse_int(args[0]) if args else None
    if not msg.reply_to_message or amount is None:
        return await msg.reply_text("روی پیام طرف ریپلای کن و بنویس: انتقال 50")
    to = msg.reply_to_message.from_user
    me = get_user(update.effective_user)
    if to.is_bot or to.id == me["id"] or amount < 10:
        return await msg.reply_text("انتقال نامعتبره (حداقل ۱۰ سکه).")
    target = user_by_id(to.id)
    if not has_char(target) or is_banned(to.id):
        return await msg.reply_text("این بازیکن نمی‌تونه پول دریافت کنه (شخصیت نساخته).")
    err = do_transfer(me["id"], to.id, amount)
    if err:
        return await msg.reply_text(err)
    fee = max(1, int(amount * TRANSFER_FEE))
    await msg.reply_text(f"💸 {amount} سکه به {target['name']} منتقل شد. (کارمزد: {fee})")


_PLAYER = "cls<>'' AND gender<>'' AND id NOT IN (SELECT user_id FROM banned)"


@command("برترین", "top")
async def cmd_top(update, ctx, args):
    rows = db.execute(f"SELECT name, xp, prestige FROM users WHERE {_PLAYER} ORDER BY prestige DESC, xp DESC, id LIMIT 10").fetchall()
    text = "🏆 برترین‌ها (ستاره‌ی تولد دوباره، بعد لول)\n\n" + "\n".join(
        f"{i}. {r['name']}{(' ' + stars(r['prestige'])) if r['prestige'] else ''} — لول {level_of(r['xp'])} ({r['xp']:,} XP)"
        for i, r in enumerate(rows, 1))
    await update.message.reply_text(text if rows else "هنوز بازیکنی نیست.")


@command("ثروتمندان", "rich")
async def cmd_rich(update, ctx, args):
    rows = db.execute(
        "SELECT name, coins + COALESCE((SELECT amount FROM bank WHERE user_id=users.id), 0) AS total "
        f"FROM users WHERE {_PLAYER} ORDER BY total DESC, id LIMIT 10").fetchall()
    text = "💎 ثروتمندان (پول + بانک)\n\n" + "\n".join(
        f"{i}. {r['name']} — {r['total']:,}" for i, r in enumerate(rows, 1))
    await update.message.reply_text(text if rows else "هنوز بازیکنی نیست.")


@command("برترین دوئل", "duels")
async def cmd_top_duels(update, ctx, args):
    rows = db.execute(f"SELECT name, duel_wins, duel_losses FROM users WHERE {_PLAYER} "
                      "AND duel_wins>0 ORDER BY duel_wins DESC, duel_losses ASC, id LIMIT 10").fetchall()
    if not rows:
        return await update.message.reply_text("هنوز کسی دوئل نبرده.")
    await update.message.reply_text("⚔️ برترین دوئل‌بازها\n\n" + "\n".join(
        f"{i}. {r['name']} — {r['duel_wins']} برد / {r['duel_losses']} باخت" for i, r in enumerate(rows, 1)))


# ============================== پادشاهی و شهرسازی ==============================
CITY_BUILDINGS = {
    "تالار": ("🏛 تالار فرمانروایی", "قلب شهر؛ سطح آن سقف رشد دیگر ساختمان‌ها را بالا می‌برد"),
    "آهنگری": ("⚒️ آهنگری سلطنتی", "هر سطح: +۲٪ سکه‌ی کار (تا ۲۰٪)"),
    "آکادمی": ("📚 آکادمی دانش", "هر سطح: +۱ XP برای کار (تا +۵)"),
    "پادگان": ("🛡 پادگان نگهبانان", "هر سطح: +۲٪ آسیب به غول گروه (تا ۲۰٪)"),
    "بازار": ("🏪 بازار بزرگ", "هر سطح: نیم‌درصد کاهش کارمزد بازار (تا ۳٪)"),
    "درمانگاه": ("🏥 درمانگاه سپیده‌دم", "هر سطح: +۲ جان آغازین در ماجراجویی"),
    "معدن": ("⛏ معدن ژرف", "هنگام کار، منابع شهری تولید می‌کند"),
    "خزانه": ("🏦 خزانه‌ی زرین", "افزایش ظرفیت ذخیره‌ی منابع و سکه"),
}
CITY_BUILDING_MAX = 10
CITY_RESOURCE_COST = {"چوب": ("wood", 100), "سنگ": ("stone", 140), "آهن": ("iron", 220), "سکه": ("coins", 1)}
CITY_SPECIALTIES = {
    "balanced": ("⚖️ متعادل", "پادشاهی‌ای همه‌فن‌حریف؛ بدون امتیاز ویژه و بدون نقطه‌ضعف"),
    "industry": ("⚒️ صنعتی", "معدن شهر در هر بار کار، منابع بیشتری استخراج می‌کند"),
    "academy": ("📚 دانش‌محور", "هر بار کار، یک XP اضافه برای قهرمانان گروه"),
    "fortress": ("🛡 دژ مستحکم", "آسیب اعضای شهر به غول‌های گروه و جهان کمی افزایش می‌یابد"),
    "trade": ("🏪 بازرگانی", "کارمزد بازار بازیکنان اندکی کاهش می‌یابد"),
}
CITY_DISTRICTS = [
    ("🏛", "قلب فرمانروایی", "تالار و خزانه", "تالار", "خزانه"),
    ("⚒️", "منطقه‌ی صنعت", "آهنگری و معدن", "آهنگری", "معدن"),
    ("📚", "محله‌ی دانش", "آکادمی و درمانگاه", "آکادمی", "درمانگاه"),
    ("🛡", "سنگرهای دفاعی", "پادگان و نگهبانان", "پادگان", None),
    ("🏪", "بازارگاه بزرگ", "بازار و بازرگانان", "بازار", None),
]
CITY_PROJECTS = [
    ("royal_road", "🛤 جاده‌ی شاهانه", "راه‌های شهر را سنگ‌فرش کنید تا بازرگانان و قهرمانان آسان‌تر رفت‌وآمد کنند.", "wood", 600, 120),
    ("stone_bridge", "🌉 پل سنگی", "پل بزرگی بر فراز رودخانه بسازید؛ نشانه‌ای از اتحاد همه‌ی شهروندان.", "stone", 500, 150),
    ("iron_foundry", "🔥 کوره‌ی آهنگری", "کوره‌ای عظیم برای شکوفایی صنعت و ساخت ابزارهای بهتر برپا کنید.", "iron", 250, 180),
    ("royal_festival", "🎪 جشن پادشاهی", "میدان شهر را برای جشنی باشکوه آماده کنید؛ آوازه‌ی شهر را به دوردست‌ها برسانید.", "coins", 25000, 220),
    ("grand_library", "📖 کتابخانه‌ی بزرگ", "دانش‌های کهن را گردآوری کنید و چراغ دانایی را در شهر روشن نگه دارید.", "wood", 1200, 300),
    ("citadel_gate", "🚪 دروازه‌ی دژ", "دروازه‌ای باشکوه بسازید تا نماد استواری و شکوه سرزمینتان باشد.", "stone", 1500, 350),
]
CITY_RESOURCE_LABEL = {"wood": "چوب", "stone": "سنگ", "iron": "آهن", "coins": "سکه"}
CITY_RESOURCE_EMOJI = {"wood": "🌲", "stone": "🪨", "iron": "⛓", "coins": "💰"}
CITY_ACHIEVEMENTS = [
    ("first_building", "🧱 نخستین سنگ‌بنا", "اولین ساختمان شهر را ارتقا دهید.", 50),
    ("first_project", "🧭 معماران آینده", "نخستین پروژه‌ی عمرانی را کامل کنید.", 100),
    ("five_projects", "🏗 استادان سازندگی", "پنج پروژه‌ی عمرانی را به پایان برسانید.", 250),
    ("city_level_5", "🏙 شهرنشینان نامدار", "پادشاهی را به سطح ۵ برسانید.", 100),
    ("city_level_10", "👑 تاج زرین", "پادشاهی را به سطح ۱۰ برسانید.", 300),
    ("master_builders", "⚒️ دست‌های توانمند", "مجموع سطح ساختمان‌ها را به ۲۵ برسانید.", 200),
    ("many_hands", "🤝 اتحاد شهروندان", "دست‌کم ۱۰ شهروند در آبادانی شهر مشارکت کنند.", 100),
    ("all_buildings", "🏛 تمدن کامل", "تمام هشت ساختمان شهر را دست‌کم یک‌بار ارتقا دهید.", 350),
]


def city_resources(chat_id):
    db.execute("INSERT OR IGNORE INTO city_resources(chat_id) VALUES(?)", (chat_id,))
    return db.execute("SELECT * FROM city_resources WHERE chat_id=?", (chat_id,)).fetchone()


def city_building_level(chat_id, key):
    r = db.execute("SELECT level FROM city_buildings WHERE chat_id=? AND building=?", (chat_id, key)).fetchone()
    return r["level"] if r else 0


def ensure_city_profile(chat_id, founder_id=0):
    row = db.execute("SELECT * FROM city_profiles WHERE chat_id=?", (chat_id,)).fetchone()
    if row:
        if founder_id and not row["founder_id"]:
            db.execute("UPDATE city_profiles SET founder_id=? WHERE chat_id=? AND founder_id=0", (founder_id, chat_id))
            row = db.execute("SELECT * FROM city_profiles WHERE chat_id=?", (chat_id,)).fetchone()
        return row
    chat = db.execute("SELECT title FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
    default_name = (chat["title"] if chat and chat["title"] else "سرزمین نوپا")[:40]
    db.execute("INSERT OR IGNORE INTO city_profiles(chat_id,name,motto,founder_id,founded_at) VALUES(?,?,?,?,?)",
               (chat_id, default_name, "از اتحاد ما، شکوه این سرزمین ساخته می‌شود.", founder_id, time.time()))
    return db.execute("SELECT * FROM city_profiles WHERE chat_id=?", (chat_id,)).fetchone()


def city_active_project(chat_id):
    return db.execute("SELECT * FROM city_projects WHERE chat_id=? AND status='active' ORDER BY id DESC LIMIT 1", (chat_id,)).fetchone()


def ensure_city_project(chat_id):
    active = city_active_project(chat_id)
    if active:
        return active
    profile = ensure_city_profile(chat_id)
    completed = int(profile["completed_projects"] or 0)
    idx = completed % len(CITY_PROJECTS)
    cycle = completed // len(CITY_PROJECTS)
    key, title, desc, resource, goal, renown = CITY_PROJECTS[idx]
    # پروژه‌ها پس از یک دور کامل تکرار می‌شوند؛ هر دور دشوارتر و پاداش‌دارتر است.
    scale = min(3.0, (1 + max(0, city_level(chat_id)-1) * 0.12) * (1 + cycle * 0.15))
    goal = int(goal * scale)
    db.execute("INSERT INTO city_projects(chat_id,project_key,title,description,resource,goal,reward_renown,started_at) VALUES(?,?,?,?,?,?,?,?)",
               (chat_id,key,title,desc,resource,goal,renown + city_level(chat_id)*10,time.time()))
    return city_active_project(chat_id)


def city_project_progress(chat_id, resource, amount):
    project = city_active_project(chat_id)
    if not project or project["resource"] != resource or amount <= 0:
        return None
    new_progress = min(project["goal"], project["progress"] + amount)
    db.execute("UPDATE city_projects SET progress=? WHERE id=? AND status='active'", (new_progress, project["id"]))
    if new_progress < project["goal"]:
        return {"completed": False, "progress": new_progress, "goal": project["goal"]}
    db.execute("UPDATE city_projects SET status='completed',completed_at=? WHERE id=? AND status='active'",
               (time.time(), project["id"]))
    db.execute("UPDATE city_profiles SET renown=renown+?,completed_projects=completed_projects+1 WHERE chat_id=?",
               (project["reward_renown"], chat_id))
    db.execute("INSERT INTO city_log(chat_id,user_id,action,detail,ts) VALUES(?,?,?,?,?)",
               (chat_id,0,"project",f"پروژه‌ی {project['title']} تکمیل شد؛ +{project['reward_renown']} آوازه",time.time()))
    return {"completed": True, "progress": new_progress, "goal": project["goal"],
            "title": project["title"], "renown": project["reward_renown"]}


def city_capacity(chat_id, col):
    treasury_level = city_building_level(chat_id, "خزانه")
    return (100000 + treasury_level * 50000) if col == "coins" else (5000 + treasury_level * 2500)


def city_building_limit(chat_id, key):
    lvl = city_level(chat_id)
    if lvl <= 0:
        return 0
    if key == "تالار":
        return min(CITY_BUILDING_MAX, lvl)
    hall_level = city_building_level(chat_id, "تالار")
    return min(CITY_BUILDING_MAX, lvl + hall_level)


def city_check_achievements(chat_id):
    if city_level(chat_id) <= 0:
        return []
    profile = ensure_city_profile(chat_id)
    building_total = db.execute("SELECT COALESCE(SUM(level),0) FROM city_buildings WHERE chat_id=?", (chat_id,)).fetchone()[0]
    building_count = db.execute("SELECT COUNT(*) FROM city_buildings WHERE chat_id=? AND level>0", (chat_id,)).fetchone()[0]
    contributors = db.execute("SELECT COUNT(*) FROM city_contributions WHERE chat_id=?", (chat_id,)).fetchone()[0]
    completed = int(profile["completed_projects"] or 0)
    conditions = {
        "first_building": building_total >= 1,
        "first_project": completed >= 1,
        "five_projects": completed >= 5,
        "city_level_5": city_level(chat_id) >= 5,
        "city_level_10": city_level(chat_id) >= 10,
        "master_builders": building_total >= 25,
        "many_hands": contributors >= 10,
        "all_buildings": building_count >= len(CITY_BUILDINGS),
    }
    unlocked = []
    for key, title, desc, reward in CITY_ACHIEVEMENTS:
        if not conditions.get(key):
            continue
        cur = db.execute("INSERT OR IGNORE INTO city_achievements(chat_id,achievement_key,unlocked_at) VALUES(?,?,?)",
                         (chat_id,key,time.time()))
        if cur.rowcount:
            db.execute("UPDATE city_profiles SET renown=renown+? WHERE chat_id=?", (reward,chat_id))
            db.execute("INSERT INTO city_log(chat_id,user_id,action,detail,ts) VALUES(?,?,?,?,?)",
                       (chat_id,0,"achievement",f"{title} — +{reward} آوازه",time.time()))
            unlocked.append((title,reward))
    return unlocked


def city_view(chat_id, page="home"):
    lvl = city_level(chat_id)
    res = city_resources(chat_id)
    profile = ensure_city_profile(chat_id)
    newly_unlocked = city_check_achievements(chat_id) if lvl > 0 else []
    profile = ensure_city_profile(chat_id)
    members = db.execute("SELECT COUNT(*) FROM chat_players WHERE chat_id=?", (chat_id,)).fetchone()[0]
    contributors = db.execute("SELECT COUNT(*) FROM city_contributions WHERE chat_id=?", (chat_id,)).fetchone()[0]
    total_building_levels = db.execute("SELECT COALESCE(SUM(level),0) FROM city_buildings WHERE chat_id=?", (chat_id,)).fetchone()[0]
    treasury_level = city_building_level(chat_id, "خزانه")
    project = ensure_city_project(chat_id) if lvl > 0 else None
    capacity_wood = city_capacity(chat_id, "wood")
    capacity_coins = city_capacity(chat_id, "coins")
    name = html.escape(profile["name"] or "سرزمین نوپا")
    motto = html.escape(profile["motto"] or "از اتحاد ما، شکوه این سرزمین ساخته می‌شود.")
    spec = CITY_SPECIALTIES.get(profile["specialty"] or "balanced", CITY_SPECIALTIES["balanced"])
    kb_rows = [
        [Btn("🏰 قلب پادشاهی", "ct:home"), Btn("🏗 مناطق و بناها", "ct:buildings")],
        [Btn("🧭 طرح‌های عمرانی", "ct:project"), Btn("🤝 معماران شهر", "ct:contributors")],
        [Btn("📜 سالنامه‌ی شهر", "ct:history"), Btn("🏆 پادشاهی‌ها", "ct:rank")],
        [Btn("🏅 افتخارات شهر", "ct:achievements")],
    ]
    if page == "home":
        if lvl <= 0:
            lines = ["🌄 <b>سرزمینی در انتظار نخستین پادشاه...</b>", "━━━━━━━━━━━━━━━━━━",
                     "در اینجا هنوز پرچمی برافراشته نشده است.",
                     "با گردآوری سکه در خزانه، نخستین سنگ بنای پادشاهی را بگذارید.",
                     "هر شهروند می‌تواند در ساخت آینده‌ی این سرزمین سهم داشته باشد.", "",
                     "🎖 <b>آغاز فرمانروایی</b>", f"هزینه‌ی تأسیس و ارتقای شهر: <b>{upgrade_cost(0):,} سکه</b>",
                     "برای کمک: <code>کمک شهر سکه 1000</code>"]
        else:
            lines = ["🌌 <b>سالنامه‌ی پادشاهی الدوریا</b>", "━━━━━━━━━━━━━━━━━━",
                     f"👑 <b>{name}</b>  •  سطح <b>{lvl}/{MAX_CITY}</b>",
                     f"🏙 جایگاه: <b>{CITY_LEVEL_TITLES.get(lvl, 'پادشاهی')}</b>",
                     f"<i>«{motto}»</i>",
                     f"🎖 گرایش پادشاهی: <b>{html.escape(spec[0])}</b>\n<i>{html.escape(spec[1])}</i>",
                     f"✨ آوازه: <b>{profile['renown']:,}</b>  •  🏗 شکوه بناها: <b>{total_building_levels}</b>",
                     f"👥 شهروندان فعال ثبت‌شده: <b>{members:,}</b>  •  🤝 حامیان: <b>{contributors:,}</b>",
                     "━━━━━━━━━━━━━━━━━━",
                     f"🌲 چوب <b>{res['wood']:,}/{capacity_wood:,}</b>  •  🪨 سنگ <b>{res['stone']:,}/{capacity_wood:,}</b>",
                     f"⛓ آهن <b>{res['iron']:,}/{capacity_wood:,}</b>  •  💰 سکه <b>{res['coins']:,}/{capacity_coins:,}</b>",
                     "━━━━━━━━━━━━━━━━━━",
                     f"🧭 پروژه‌ی جاری: <b>{html.escape(project['title']) if project else 'در انتظار طرح تازه'}</b>"]
            if project:
                pct = int(project["progress"] * 100 / max(1, project["goal"]))
                lines += [f"{bar(project['progress'], project['goal'], 12)}  {pct}%",
                          f"نیاز: {CITY_RESOURCE_EMOJI[project['resource']]} {project['goal']:,} {CITY_RESOURCE_LABEL[project['resource']]} | انجام‌شده: {project['progress']:,}"]
            lines += ["", "<i>هر کمک، یک آجر؛ هر همکاری، یک افسانه.</i>",
                      "برای تغییر نام و شعار: <code>نام شهر ...</code> و <code>شعار شهر ...</code>",
                      "برای دیدن راهنمای کامل شهرسازی: «راهنما» ← «شهرسازی و پادشاهی»"]
        if lvl < MAX_CITY:
            lines += ["", f"🏛 گام بعدی فرمانروایی: <b>{upgrade_cost(lvl):,} سکه</b> از خزانه"]
            kb_rows.insert(0, [Btn(f"👑 ارتقای پادشاهی • {upgrade_cost(lvl):,} سکه", "city_up")])
    elif page == "buildings":
        lines = ["🏗 <b>مناطق و سازه‌های پادشاهی</b>", "━━━━━━━━━━━━━━━━━━",
                 "هر بنا بخشی از روح شهر است؛ با هم بسازید تا همه از شکوه آن بهره‌مند شوند.", ""]
        for emoji, district, desc, b1, b2 in CITY_DISTRICTS:
            lines.append(f"{emoji} <b>{district}</b> — <i>{desc}</i>")
            for key in (b1,b2):
                if not key:
                    continue
                label, effect = CITY_BUILDINGS[key]
                bl = city_building_level(chat_id,key)
                limit = city_building_limit(chat_id,key)
                lines.append(f"  {label}  <b>{bl}/{limit}</b>\n  <i>{effect}</i>")
            lines.append("")
        lines += ["📐 <b>قانون توسعه:</b> سطح تالار نمی‌تواند از سطح شهر بیشتر شود؛ تالار، سقف سایر بناها را افزایش می‌دهد.",
                  "برای ارتقا: <code>ارتقای ساختمان آهنگری</code>",
                  "نام و شعار: <code>نام شهر نام تازه</code> | <code>شعار شهر متن شعار</code>",
                  "تخصص شهر: <code>تخصص شهر industry</code> (فقط یک‌بار قابل انتخاب است)"]
    elif page == "project":
        lines = ["🧭 <b>کارگاه بزرگ طرح‌های عمرانی</b>", "━━━━━━━━━━━━━━━━━━"]
        if lvl <= 0:
            lines += ["ابتدا پادشاهی را تأسیس کنید تا نخستین پروژه آغاز شود."]
        else:
            project = ensure_city_project(chat_id)
            pct = int(project["progress"] * 100 / max(1,project["goal"]))
            lines += [f"📜 <b>{html.escape(project['title'])}</b>", html.escape(project["description"]), "",
                      f"{bar(project['progress'],project['goal'],14)}  <b>{pct}%</b>",
                      f"{CITY_RESOURCE_EMOJI[project['resource']]} نیاز پروژه: <b>{project['goal']:,} {CITY_RESOURCE_LABEL[project['resource']]}</b>",
                      f"📦 پیشرفت: <b>{project['progress']:,}</b> از {project['goal']:,}",
                      f"🏅 پاداش تکمیل: <b>{project['reward_renown']:,} آوازه</b>", "",
                      f"برای مشارکت: <code>کمک پروژه {CITY_RESOURCE_LABEL[project['resource']]} 100</code>",
                      "منابع پروژه به خزانه‌ی شهر نیز افزوده می‌شوند."]
            if project["progress"] >= project["goal"]:
                lines.append("\n🎉 این طرح تکمیل شده؛ پروژه‌ی بعدی پس از ثبت پایان آن آغاز می‌شود.")
    elif page == "contributors":
        rows = db.execute("SELECT c.user_id,u.name,c.wood,c.stone,c.iron,c.coins,"
                          "(c.wood*100+c.stone*140+c.iron*220+c.coins) AS value "
                          "FROM city_contributions c LEFT JOIN users u ON u.id=c.user_id "
                          "WHERE c.chat_id=? ORDER BY value DESC,c.updated LIMIT 10", (chat_id,)).fetchall()
        lines = ["🤝 <b>تالار معماران و نیکوکاران</b>", "━━━━━━━━━━━━━━━━━━",
                 "اینجا نام کسانی ثبت می‌شود که برای آینده‌ی شهر از دارایی خود گذشته‌اند.", ""]
        medals = ["🥇","🥈","🥉"]
        if not rows:
            lines.append("هنوز نامی بر دیوار افتخار حک نشده است؛ اولین معمار باش!")
        for i,r in enumerate(rows):
            mark = medals[i] if i < 3 else f"{i+1}."
            lines.append(f"{mark} <b>{html.escape(r['name'] or 'قهرمان')}</b> — <b>{r['value']:,}</b> ارزش مشارکت\n   🌲 {r['wood']:,}  🪨 {r['stone']:,}  ⛓ {r['iron']:,}  💰 {r['coins']:,}")
    elif page == "history":
        rows = db.execute("SELECT l.*,u.name FROM city_log l LEFT JOIN users u ON u.id=l.user_id WHERE l.chat_id=? ORDER BY l.id DESC LIMIT 12", (chat_id,)).fetchall()
        lines = ["📜 <b>سالنامه‌ی رویدادهای شهر</b>", "━━━━━━━━━━━━━━━━━━"]
        if not rows:
            lines.append("این دفتر هنوز سفید است؛ نخستین برگ تاریخ را شما بنویسید.")
        for r in rows:
            action = {"donate":"🎁 بخشش به خزانه", "building":"🏗 ساخت‌وساز", "city_level":"👑 شکوه پادشاهی",
                      "اهدای پرتگاه":"🌌 هدیه‌ی پرتگاه", "project":"🧭 تکمیل طرح عمرانی"}.get(r["action"],"📜 رویداد شهر")
            lines.append(f"{action} — <b>{html.escape(r['name'] or 'شهروندان')}</b>\n└ {html.escape(r['detail'])}")
    elif page == "rank":
        rows = db.execute("SELECT c.chat_id,COALESCE(NULLIF(h.title,''),'سرزمین ناشناس') AS title,c.level,"
                          "COALESCE(p.name,'') AS city_name,COALESCE(p.renown,0) AS renown,"
                          "COALESCE((SELECT SUM(level) FROM city_buildings b WHERE b.chat_id=c.chat_id),0) AS buildings,"
                          "COALESCE((SELECT SUM(d.wood*100+d.stone*140+d.iron*220+d.coins) FROM city_contributions d WHERE d.chat_id=c.chat_id),0) AS support "
                          "FROM cities c LEFT JOIN chats h ON h.chat_id=c.chat_id "
                          "LEFT JOIN city_profiles p ON p.chat_id=c.chat_id "
                          "ORDER BY renown DESC,c.level DESC,buildings DESC,support DESC LIMIT 15").fetchall()
        lines = ["🏆 <b>مجلس پادشاهی‌های نام‌آور</b>", "━━━━━━━━━━━━━━━━━━",
                 "رتبه‌ها با آوازه، سطح پادشاهی و تلاش جمعی تعیین می‌شوند.", ""]
        medals = ["🥇","🥈","🥉"]
        for i,r in enumerate(rows):
            mark = medals[i] if i < 3 else f"{i+1}."
            lines.append(f"{mark} <b>{html.escape(r['city_name'] or r['title'])}</b>\n   🏙 سطح {r['level']} • ✨ {r['renown']:,} آوازه • 🏗 {r['buildings']} سطح بنا • 🤝 {r['support']:,} ارزش مشارکت")
        if not rows:
            lines.append("هنوز پادشاهی‌ای در دفتر تاریخ ثبت نشده است.")
    elif page == "achievements":
        unlocked = {r["achievement_key"]: r["unlocked_at"] for r in db.execute("SELECT achievement_key,unlocked_at FROM city_achievements WHERE chat_id=?", (chat_id,)).fetchall()}
        lines = ["🏅 <b>تالار افتخارات پادشاهی</b>", "━━━━━━━━━━━━━━━━━━",
                 "هر نشان، یادگار یک تلاش جمعی است؛ آوازه‌ی هر افتخار به نام تمام شهروندان ثبت می‌شود.", ""]
        for key,title,desc,reward in CITY_ACHIEVEMENTS:
            mark = "✅" if key in unlocked else "🔒"
            lines.append(f"{mark} <b>{title}</b> — +{reward} آوازه\n   <i>{desc}</i>")
        lines.append(f"\n✨ افتخارات گشوده‌شده: <b>{len(unlocked)}/{len(CITY_ACHIEVEMENTS)}</b>")
    else:
        return city_view(chat_id,"home")
    if newly_unlocked:
        lines += ["", "🎊 <b>افتخار تازه در تالار شهر ثبت شد!</b>"]
        lines += [f"{title} — +{reward} آوازه" for title,reward in newly_unlocked]
    kb_rows.append([Btn("🔄 تازه‌سازی", f"ct:{page}"), Btn("🏰 بازگشت به قلب شهر", "ct:home")])
    return "\n".join(lines), Markup(kb_rows)


@command("شهر", "city")
async def cmd_city(update, ctx, args):
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup"):
        return await update.message.reply_text("🏰 شهرسازی فقط در تالار یک گروه قابل اجراست.")
    text, kb = city_view(chat.id)
    await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")


@command("کمک شهر", "citydonate", args=True)
async def cmd_city_donate(update, ctx, args):
    if update.effective_chat.type not in ("group", "supergroup"):
        return await update.message.reply_text("🌍 کمک به خزانه فقط در تالار گروه خودت امکان‌پذیره.")
    if len(args) < 2:
        return await update.message.reply_text("نمونه: کمک شهر چوب 10\nچوب هر واحد ۱۰۰، سنگ ۱۴۰ و آهن ۲۲۰ سکه است.")
    key = args[0]
    amount = parse_int(args[1])
    if key not in CITY_RESOURCE_COST or amount is None or not 1 <= amount <= 10000:
        return await update.message.reply_text("منبع یا مقدار نامعتبره. منابع: چوب، سنگ، آهن، سکه. مقدار: ۱ تا ۱۰۰۰۰.")
    col, price = CITY_RESOURCE_COST[key]
    cost = amount * price
    uid, chat_id = update.effective_user.id, update.effective_chat.id
    with tx():
        res = city_resources(chat_id)
        cap = city_capacity(chat_id, col)
        if res[col] + amount > cap:
            donated, error = False, f"گنجایش خزانه پر شده؛ ظرفیت فعلی {cap:,} واحد است. خزانه را ارتقا بده."
        elif not spend(uid, cost):
            donated, error = False, f"برای این کمک به {cost:,} سکه نیاز داری."
        else:
            donated, error = True, ""
            db.execute(f"UPDATE city_resources SET {col}={col}+? WHERE chat_id=?", (amount, chat_id))
            db.execute(f"INSERT INTO city_contributions(chat_id,user_id,{col},updated) VALUES(?,?,?,?) "
                       f"ON CONFLICT(chat_id,user_id) DO UPDATE SET {col}={col}+excluded.{col},updated=excluded.updated",
                       (chat_id, uid, amount, time.time()))
            db.execute("INSERT INTO city_log(chat_id,user_id,action,detail,ts) VALUES(?,?,?,?,?)",
                       (chat_id, uid, "donate", f"{amount} {key} (هزینه {cost} سکه)", time.time()))
            project_result = city_project_progress(chat_id, col, amount) if city_level(chat_id) > 0 else None
    if not donated:
        return await update.message.reply_text("📦 " + error)
    project = city_active_project(chat_id)
    suffix = f"\n🧭 پیشرفت پروژه: {project['progress']:,}/{project['goal']:,}" if project and project["resource"] == col else ""
    if project_result and project_result.get("completed"):
        suffix = f"\n🎉 <b>پروژه‌ی {html.escape(project_result['title'])} تکمیل شد!</b>\n✨ آوازه‌ی پادشاهی +{project_result['renown']:,}"
    await update.message.reply_text(f"🌟 <b>{amount:,} واحد {key}</b> به خزانه‌ی شهر سپرده شد!\n💰 هزینه: {cost:,} سکه\n🧱 سهم تو در ساخت آینده‌ی شهر ثبت شد.{suffix}", parse_mode="HTML")


@command("کمک پروژه", "پروژه شهر", args=True)
async def cmd_city_project_donate(update, ctx, args):
    if update.effective_chat.type not in ("group", "supergroup"):
        return await update.message.reply_text("🧭 پروژه‌های شهر فقط در گروه انجام می‌شوند.")
    if city_level(update.effective_chat.id) <= 0:
        return await update.message.reply_text("ابتدا شهر را تأسیس کنید؛ سپس نخستین طرح عمرانی آغاز می‌شود.")
    if len(args) < 2:
        return await update.message.reply_text("نمونه: کمک پروژه چوب 100")
    project = ensure_city_project(update.effective_chat.id)
    key, amount = args[0], parse_int(args[1])
    if key not in CITY_RESOURCE_COST or amount is None or not 1 <= amount <= 10000:
        return await update.message.reply_text("منبع یا مقدار نامعتبر است.")
    col, unit_cost = CITY_RESOURCE_COST[key]
    if col != project["resource"]:
        return await update.message.reply_text(f"این پروژه فعلاً به {CITY_RESOURCE_LABEL[project['resource']]} نیاز دارد، نه {key}.")
    # پروژه از مسیر کمک شهر استفاده می‌کند تا خزانه، سقف ظرفیت و دفتر مشارکت یکپارچه بمانند.
    return await cmd_city_donate(update, ctx, [key, str(amount)])


async def _city_admin(update, ctx):
    chat = update.effective_chat
    if is_admin(update.effective_user.id):
        return True
    try:
        member = await ctx.bot.get_chat_member(chat.id, update.effective_user.id)
        return getattr(member, "status", "") in ("creator", "administrator")
    except Exception:
        return False


@command("نام شهر", "نام پادشاهی", args=True)
async def cmd_city_name(update, ctx, args):
    if update.effective_chat.type not in ("group", "supergroup"):
        return await update.message.reply_text("این فرمان فقط در گروه قابل استفاده است.")
    if not await _city_admin(update, ctx):
        return await update.message.reply_text("👑 فقط مدیران گروه می‌توانند نام پادشاهی را تعیین کنند.")
    # نام شهر تا ۴۰ نویسه پذیرفته می‌شود؛ ورودی خالی نباید به نام پیش‌فرض «بازیکن» تبدیل شود.
    name = re.sub(r"\s+", " ", " ".join(args).strip())[:40]
    if len(name) < 3:
        return await update.message.reply_text("نام شهر باید دست‌کم ۳ حرف داشته باشد.")
    ensure_city_profile(update.effective_chat.id, update.effective_user.id)
    db.execute("UPDATE city_profiles SET name=? WHERE chat_id=?", (name, update.effective_chat.id))
    await update.message.reply_text(f"📜 از امروز، نام این سرزمین <b>{html.escape(name)}</b> خواهد بود.", parse_mode="HTML")


@command("شعار شهر", "شعار پادشاهی", args=True)
async def cmd_city_motto(update, ctx, args):
    if update.effective_chat.type not in ("group", "supergroup"):
        return await update.message.reply_text("این فرمان فقط در گروه قابل استفاده است.")
    if not await _city_admin(update, ctx):
        return await update.message.reply_text("👑 فقط مدیران گروه می‌توانند شعار شهر را تغییر دهند.")
    # شعار شهر تا ۱۰۰ نویسه پذیرفته می‌شود؛ ورودی خالی نباید به متن پیش‌فرض تبدیل شود.
    motto = re.sub(r"\s+", " ", " ".join(args).strip())[:100]
    if len(motto) < 5:
        return await update.message.reply_text("شعار شهر باید حداقل ۵ حرف داشته باشد.")
    ensure_city_profile(update.effective_chat.id, update.effective_user.id)
    db.execute("UPDATE city_profiles SET motto=? WHERE chat_id=?", (motto, update.effective_chat.id))
    await update.message.reply_text("✨ شعار تازه‌ی شهر در سالنامه ثبت شد.")


@command("تخصص شهر", "تخصص پادشاهی", args=True)
async def cmd_city_specialty(update, ctx, args):
    if update.effective_chat.type not in ("group", "supergroup"):
        return await update.message.reply_text("این فرمان فقط در گروه قابل استفاده است.")
    if not await _city_admin(update, ctx):
        return await update.message.reply_text("👑 فقط مدیران گروه می‌توانند تخصص شهر را انتخاب کنند.")
    if city_level(update.effective_chat.id) <= 0:
        return await update.message.reply_text("ابتدا شهر را تأسیس کنید.")
    key = args[0] if args else ""
    if key not in CITY_SPECIALTIES:
        return await update.message.reply_text("تخصص‌ها:\nindustry — صنعتی: استخراج منابع بیشتر\nacademy — دانش‌محور: XP بیشتر در کار\nfortress — دژ مستحکم: آسیب بیشتر به غول گروه\ntrade — بازرگانی: کارمزد کمتر بازار\nbalanced — متعادل: بدون مزیت ویژه")
    profile = ensure_city_profile(update.effective_chat.id, update.effective_user.id)
    if profile["specialty"]:
        return await update.message.reply_text("تخصص شهر قبلاً انتخاب شده و تغییر آن در این نسخه دائمی است.")
    db.execute("UPDATE city_profiles SET specialty=? WHERE chat_id=?", (key, update.effective_chat.id))
    label = CITY_SPECIALTIES[key][0]
    await update.message.reply_text(f"🏛 سرنوشت شهر تعیین شد!\nاز این پس پادشاهی شما تخصص {label} دارد.\n{CITY_SPECIALTIES[key][1]}")


@command("ارتقای ساختمان", "ساختمان", args=True)
async def cmd_city_building(update, ctx, args):
    chat_id, uid = update.effective_chat.id, update.effective_user.id
    if update.effective_chat.type not in ("group", "supergroup"):
        return await update.message.reply_text("ساخت‌وساز فقط در شهر یک گروه ممکن است.")
    key = args[0] if args else ""
    if key not in CITY_BUILDINGS:
        return await update.message.reply_text("🏗 ساختمان را مشخص کن. نمونه: ارتقای ساختمان آهنگری\nساختمان‌ها: " + "، ".join(CITY_BUILDINGS))
    if city_level(chat_id) <= 0:
        return await update.message.reply_text("🏰 ابتدا با ارتقای شهر، پادشاهی را تأسیس کنید.")
    if level_of(uxp(uid)) < CITY_UPGRADE_LEVEL and not is_admin(uid):
        return await update.message.reply_text(f"🔒 از لول {CITY_UPGRADE_LEVEL} به بعد می‌توانی در ساخت‌وساز شهر مشارکت کنی.")
    old = city_building_level(chat_id, key)
    building_limit = city_building_limit(chat_id, key)
    if old >= CITY_BUILDING_MAX:
        return await update.message.reply_text("👑 این ساختمان به اوج شکوه خودش رسیده!")
    if old >= building_limit:
        return await update.message.reply_text(f"🔒 سقف فعلی {CITY_BUILDINGS[key][0]} سطح {building_limit} است. سطح شهر یا تالار فرمانروایی را ارتقا بده.")
    costs = {"wood": 80 + old * 35, "stone": 60 + old * 30, "iron": 20 + old * 15, "coins": 500 + old * 500}
    with tx():
        r = city_resources(chat_id)
        missing = [f"{label} {costs[col]-r[col]:,}" for col,label in (("wood","چوب"),("stone","سنگ"),("iron","آهن"),("coins","سکه")) if r[col] < costs[col]]
        if not missing:
            for col, amount in costs.items():
                db.execute(f"UPDATE city_resources SET {col}={col}-? WHERE chat_id=?", (amount, chat_id))
            db.execute("INSERT INTO city_buildings(chat_id,building,level) VALUES(?,?,1) ON CONFLICT(chat_id,building) DO UPDATE SET level=level+1", (chat_id,key))
            db.execute("INSERT INTO city_log(chat_id,user_id,action,detail,ts) VALUES(?,?,?,?,?)", (chat_id,uid,"building",f"{key} به سطح {old+1} رسید",time.time()))
    if missing:
        return await update.message.reply_text("📦 منابع خزانه هنوز کافی نیست. کمبود: " + "، ".join(missing))
    await update.message.reply_text(f"🏗✨ <b>{html.escape(CITY_BUILDINGS[key][0])}</b> به سطح {old+1} ارتقا یافت!\n\nسنگی دیگر بر پیکره‌ی تمدن شما نشست. نامت در سالنامه‌ی معماران ثبت شد.\n🌟 شکوه یک شهر، حاصل دست‌های بسیار است.", parse_mode="HTML")


@command("سازندگان شهر", "حامیان شهر", "citycontributors")
async def cmd_city_contributors(update, ctx, args):
    text, kb = city_view(update.effective_chat.id, "contributors")
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


@command("شهرهای برتر", "رتبه شهرها", "topcities")
async def cmd_top_cities(update, ctx, args):
    text, kb = city_view(update.effective_chat.id, "rank")
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


@command("تاریخچه شهر", "دفتر شهر", "citylog")
async def cmd_city_log(update, ctx, args):
    text, kb = city_view(update.effective_chat.id, "history")
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


def upgrade_city(chat_id, uid):
    with tx():
        u = user_by_id(uid)
        if level_of(u["xp"]) < CITY_UPGRADE_LEVEL and not is_admin(uid):
            return False, f"🔒 ارتقای شهر از لول {CITY_UPGRADE_LEVEL} باز می‌شود."
        lvl = city_level(chat_id)
        if lvl >= MAX_CITY:
            return False, "پادشاهی به بالاترین سطح خود رسیده است."
        cost = upgrade_cost(lvl)
        r = city_resources(chat_id)
        if r["coins"] < cost:
            return False, f"خزانه به {cost:,} سکه نیاز دارد؛ موجودی فعلی {r['coins']:,} سکه است."
        db.execute("UPDATE city_resources SET coins=coins-? WHERE chat_id=?", (cost, chat_id))
        db.execute("INSERT INTO cities(chat_id,level) VALUES(?,1) ON CONFLICT(chat_id) DO UPDATE SET level=level+1", (chat_id,))
        ensure_city_profile(chat_id, uid)
        db.execute("INSERT INTO city_log(chat_id,user_id,action,detail,ts) VALUES(?,?,?,?,?)", (chat_id,uid,"city_level",f"پادشاهی به سطح {lvl+1} رسید",time.time()))
        if lvl == 0:
            ensure_city_project(chat_id)
    return True, "👑 پرچم پادشاهی برافراشته شد! سرزمین شما وارد فصل تازه‌ای از شکوه شد."


async def cb_city_up(update, ctx):
    q = update.callback_query
    chat_id = q.message.chat.id
    ok, msg = upgrade_city(chat_id, q.from_user.id)
    await q.answer(msg, show_alert=True)
    if ok:
        text, kb = city_view(chat_id)
        await safe_edit(q, text, kb, parse_mode="HTML")


async def cb_city(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":", 1)
    page = parts[1] if len(parts) == 2 else "home"
    if page not in {"home","buildings","project","contributors","history","rank","achievements"}:
        page = "home"
    text, kb = city_view(q.message.chat_id, page)
    await q.answer()
    await safe_edit(q, text, kb, parse_mode="HTML")


# ============================== دزدی ==============================
def do_rob(me_id, v_id, v_name):
    with tx():
        me, v = user_by_id(me_id), user_by_id(v_id)
        left = cd_left(me, "last_rob", ROB_COOLDOWN)
        if left > 0:
            return f"⏳ {fmt_time(left)} دیگه می‌تونی دزدی کنی."
        if not has_char(v):
            return "این بازیکن هنوز شخصیت نساخته."
        if level_of(v["xp"]) < 5:
            return "نمی‌تونی از تازه‌کارها (زیر لول ۵) دزدی کنی 😅"
        if v["coins"] < 100:
            return "جیبش تقریباً خالیه، ارزش نداره!"
        safe_left = v["last_robbed"] + ROB_PROTECT - time.time()
        if safe_left > 0:
            return f"🛡 {v_name} تازه دزدی شده؛ تا {fmt_time(safe_left)} دیگه امنه."
        set_time(me_id, "last_rob")
        if qty(v_id, "lock2") > 0:
            use_one(v_id, "lock2")
            fine = min(me["coins"], 120)
            add_coins(me_id, -fine)
            add_coins(v_id, fine)
            return f"🔐 {v_name} قفل آهنین داشت! دزدی شکست خورد و {fine} سکه جریمه شدی و به او رسید."
        if qty(v_id, "lock") > 0:
            use_one(v_id, "lock")
            fine = min(me["coins"], 30)
            add_coins(me_id, -fine)
            return f"🔒 {v_name} قفل داشت! دزدی شکست خورد و {fine} سکه جریمه شدی."
        lvl_me, lvl_v = level_of(me["xp"]), level_of(v["xp"])
        chance = (0.35 + best_power(me_id, "weapon") / 100 - best_power(v_id, "armor") / 200
                  + max(-0.1, min(0.1, (lvl_me - lvl_v) * 0.01)))
        if me["job"] == "راهزن":
            chance += 0.10
        if me["cls"] == "ninja":
            chance += 0.05
        chance += race_mod(me_id, "rob")
        if v["job"] == "نگهبان":
            chance -= 0.10
        chance = max(0.10, min(0.70, chance))
        if random.random() < chance:
            amount = max(1, min(int(v["coins"] * random.uniform(0.08, 0.15)), 300 * lvl_me))
            add_coins(v_id, -amount)
            add_coins(me_id, amount)
            db.execute("UPDATE users SET last_robbed=? WHERE id=?", (time.time(), v_id))
            xp, note = grant_xp(me_id, 15)
            return f"🥷 موفق شدی! {amount} سکه از {v_name} دزدیدی.\n✨ +{xp} XP" + note
        if me["cls"] == "ninja" and random.random() < 0.25:
            xp, note = grant_xp(me_id, 3)
            return f"💨 نینجا بودی و از دست نگهبان‌ها فرار کردی؛ جریمه نشدی.\n✨ +{xp} XP" + note
        fine = min(me["coins"], max(30, int(me["coins"] * 0.10)))
        add_coins(me_id, -fine)
        add_coins(v_id, fine)
        xp, note = grant_xp(me_id, 3)
        return f"🚨 گرفتنت! {fine} سکه جریمه دادی و به {v_name} رسید.\n✨ +{xp} XP" + note


@command("دزدی", "rob", level=8)
async def cmd_rob(update, ctx, args):
    msg = update.message
    if not msg.reply_to_message:
        return await msg.reply_text("روی پیام کسی که می‌خوای ازش دزدی کنی ریپلای کن و بنویس: دزدی")
    vt = msg.reply_to_message.from_user
    me = get_user(update.effective_user)
    if vt.is_bot or vt.id == me["id"]:
        return await msg.reply_text("هدف نامعتبره.")
    victim = user_by_id(vt.id)
    await msg.reply_text(do_rob(me["id"], vt.id, victim["name"] if victim else vt.first_name))


# ============================== دوئل ==============================
def duel_power(u):
    return (best_power(u["id"], "weapon") + best_power(u["id"], "armor") / 2
            + level_of(u["xp"]) / 2 + (5 if u["cls"] == "warrior" else 0)
            + (HIDDEN_DUEL if u["cls"] == HIDDEN_CLASS else 0) + race_mod(u["id"], "duel"))


@command("دوئل", "duel", args=True, level=10)
async def cmd_duel(update, ctx, args):
    msg = update.message
    stake = parse_int(args[0]) if args else None
    if not msg.reply_to_message or stake is None:
        return await msg.reply_text("روی پیام طرف ریپلای کن و بنویس: دوئل 100")
    target = msg.reply_to_message.from_user
    me = get_user(update.effective_user)
    if target.is_bot or target.id == me["id"]:
        return await msg.reply_text("حریف نامعتبره.")
    cap = min(5000, 300 * level_of(me["xp"]))
    if stake < 20 or stake > cap:
        return await msg.reply_text(f"مبلغ دوئل باید بین ۲۰ تا {cap} سکه باشه.")
    if me["coins"] < stake:
        return await msg.reply_text("پول دستت کافی نیست.")
    left = cd_left(me, "last_duel", DUEL_COOLDOWN)
    if left > 0:
        return await msg.reply_text(f"⏳ {fmt_time(left)} دیگه می‌تونی دوئل بدی.")
    t = user_by_id(target.id)
    if not has_char(t) or is_banned(target.id):
        return await msg.reply_text("حریف هنوز شخصیت نساخته.")
    if level_of(t["xp"]) < 10:
        return await msg.reply_text("حریف باید لول ۱۰ یا بالاتر باشه.")
    with tx():
        set_time(me["id"], "last_duel")
        db.execute("UPDATE duel_requests SET status='expired' WHERE challenger=? AND status='pending'",
                   (me["id"],))
        rid = db.execute(
            "INSERT INTO duel_requests(challenger, target, stake, chat_id, status, created) "
            "VALUES(?,?,?,?, 'pending', ?)",
            (me["id"], target.id, stake, update.effective_chat.id, time.time())).lastrowid
    kb = Markup([[Btn("✅ قبول", f"duel:y:{rid}"), Btn("❌ رد", f"duel:n:{rid}")]])
    await msg.reply_text(
        f"⚔️ {me['name']} به {t['name']} پیشنهاد دوئل با {stake} سکه داد!\n"
        f"{t['name']}، قبول می‌کنی؟ (۵ دقیقه وقت داری)", reply_markup=kb)


def resolve_duel(rid, clicker, answer):
    """برمی‌گردونه: (kind, text) که kind یکی از alert/edit هست."""
    with tx():
        r = db.execute("SELECT * FROM duel_requests WHERE id=?", (rid,)).fetchone()
        if not r:
            return "alert", "دعوت نامعتبره."
        if clicker != r["target"]:
            return "alert", "این دعوت برای تو نیست."
        if r["status"] != "pending":
            return "alert", "این دوئل قبلاً تعیین تکلیف شده."
        c, t = user_by_id(r["challenger"]), user_by_id(r["target"])
        if answer == "n":
            db.execute("UPDATE duel_requests SET status='declined' WHERE id=?", (rid,))
            return "edit", f"❌ {t['name']} دوئل با {c['name']} رو رد کرد."
        if time.time() - r["created"] > DUEL_TTL:
            db.execute("UPDATE duel_requests SET status='expired' WHERE id=?", (rid,))
            return "edit", "⌛ این دعوت منقضی شد."
        stake = r["stake"]
        if c["coins"] < stake or t["coins"] < stake:
            db.execute("UPDATE duel_requests SET status='cancelled' WHERE id=?", (rid,))
            return "edit", "یکی از طرفین سکه‌ی کافی نداره؛ دوئل لغو شد."
        chance = max(0.20, min(0.80, 0.5 + (duel_power(c) - duel_power(t)) / 200))
        win, lose = (c, t) if random.random() < chance else (t, c)
        prize = int(stake * 0.95)  # ۵٪ کارمزد
        db.execute("UPDATE users SET coins=coins-?, duel_losses=duel_losses+1 WHERE id=?", (stake, lose["id"]))
        db.execute("UPDATE users SET coins=coins+?, duel_wins=duel_wins+1 WHERE id=?", (prize, win["id"]))
        db.execute("UPDATE duel_requests SET status='done' WHERE id=?", (rid,))
        _, nw = grant_xp(win["id"], 25)
        add_fame(win["id"], 3)
        _, nl = grant_xp(lose["id"], 8)
    return "edit", (f"⚔️ نتیجه‌ی دوئل\n\n🏆 {win['name']} برنده شد و {prize} سکه گرفت!\n"
                    f"😵 {lose['name']} باخت و {stake} سکه از دست داد.{nw}{nl}")


async def cb_duel(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or parts[1] not in ("y", "n") or not parts[2].isdigit():
        return await q.answer("دعوت نامعتبره.", show_alert=True)
    kind, text = resolve_duel(int(parts[2]), q.from_user.id, parts[1])
    if kind == "alert":
        return await q.answer(text, show_alert=True)
    await q.answer()
    await safe_edit(q, text)
    if "نتیجه‌ی دوئل" in text:
        await send_event_sticker(ctx, q.message.chat_id, "duel", 1.0)


# ============================== شرط‌بندی ==============================
@command("شرط", "bet", args=True, level=12)
async def cmd_bet(update, ctx, args):
    u = get_user(update.effective_user)
    cap = 200 * level_of(u["xp"])
    amount = parse_int(args[0]) if args else None
    if amount is None:
        return await update.message.reply_text(f"مثال: شرط 100\n(حداکثر شرط تو: {cap}، شانس برد ۴۵٪)")
    if amount < 10 or amount > cap:
        return await update.message.reply_text(f"مبلغ شرط باید بین ۱۰ تا {cap} باشه.")
    if u["coins"] < amount:
        return await update.message.reply_text("پول دستت کافی نیست.")
    left = cd_left(u, "last_bet", BET_COOLDOWN)
    if left > 0:
        return await update.message.reply_text(f"⏳ {fmt_time(left)} دیگه می‌تونی شرط ببندی.")
    won = random.random() < 0.45
    broke = False
    with tx():
        set_time(u["id"], "last_bet")
        if won:
            add_coins(u["id"], amount)
        elif not spend(u["id"], amount):
            broke = True
        else:
            pass
        if not broke:
            _, note = grant_xp(u["id"], 2)
    if broke:
        return await update.message.reply_text("پول دستت کافی نیست.")
    await reply_game(update, ctx, (f"🎰 شانس باهات یار بود! 🤑\n━━━━━━━━━━━━━━\n💰 +{amount:,} سکه" if won
                                   else f"🎰 این دفعه شانس نیاوردی 😢\n━━━━━━━━━━━━━━\n💸 -{amount:,} سکه") + note,
                     "win" if won else "lose")


# ============================== سرداب (وضعیت سمت سرور) ==============================
# سرداب = نبرد مرحله‌ای ۳‌تایی با ریسک مرگ و از دست رفتن غنیمت. دشمن‌ها با لول قهرمان بزرگ می‌شن.
DUNGEON_ENEMIES = {
    1: [("💀", "اسکلت نگهبان", 1.0), ("🕷", "عنکبوت غول‌پیکر", 1.0), ("👺", "گابلین قاتل", 1.1), ("🦇", "خفاش‌های وحشی", 0.9)],
    2: [("🧟", "غول مرده‌ی متحرک", 1.2), ("👻", "روح سرگردان", 1.1), ("🗿", "نگهبان سنگی", 1.3), ("🐍", "مار سیاه", 1.2)],
    3: [("🧛", "ارباب تاریکی", 1.7), ("🐲", "اژدهای زنجیری", 1.8), ("😈", "دیو سرداب", 1.6)],
}
DUNGEON_W = [14, 36, 34, 14, 2]   # شانس درجه‌ی کمیابی غنیمت سرداب (Common..Legendary)


def dungeon_enemy(uid, stage, ts):
    rng = random.Random("dg:%d:%d:%d" % (uid, stage, int(ts)))
    return rng.choice(DUNGEON_ENEMIES[min(max(stage, 1), 3)])


def dungeon_enemy_power(u, mult):
    # سختی دشمن هم از لول و هم از قدرت رزمی قهرمان تأثیر می‌گیره (هماهنگ با قدرت بازیکن)
    return (level_of(u["xp"]) * 0.5 + 8 + duel_power(u) * 0.5) * mult


def dungeon_fight_chance(uid, u, mult):
    c = (0.55 + (duel_power(u) - dungeon_enemy_power(u, mult)) * 0.012
         + (pet_bonus(uid, "luck") + fal_bonus(uid, "luck")) / 100)
    return max(0.20, min(0.92, c))


def dungeon_view(uid, stage, hp, loot, ts):
    u = user_by_id(uid)
    em, nm, mult = dungeon_enemy(uid, stage, ts)
    boss = " 👑 (باس سرداب)" if stage >= 3 else ""
    chance = int(dungeon_fight_chance(uid, u, mult) * 100)
    text = (f"🕳 سرداب — مرحله {stage}/3\n❤️ جان: {hp}   💰 غنیمت: {loot}\n\n"
            f"{em} {nm}{boss} جلوته!\n💪 قدرت دشمن: {dungeon_enemy_power(u, mult):.0f} • قدرت تو: {duel_power(u):.0f}\n"
            f"🎯 شانس پیروزی در نبرد: {chance}٪\n\nچیکار می‌کنی؟")
    kb = Markup([[Btn("⚔️ نبرد (ریسک بالا)", f"dg:{uid}:{stage}:f"),
                  Btn("🕵️ دزدکی (امن‌تر)", f"dg:{uid}:{stage}:s")]])
    return text, kb


@command("سرداب", "dungeon", level=9)
async def cmd_dungeon(update, ctx, args):
    u = get_user(update.effective_user)
    uid = u["id"]
    left = cd_left(u, "last_dungeon", DUNGEON_COOLDOWN)
    if left > 0:
        return await update.message.reply_text(f"⏳ {fmt_time(left)} دیگه می‌تونی بری سرداب.")
    hp = 100 + best_power(uid, "armor") + level_of(u["xp"]) * 3
    ts = time.time()
    with tx():
        set_time(uid, "last_dungeon")
        db.execute("UPDATE users SET adv_count=adv_count+1 WHERE id=?", (uid,))
        bump(uid, "adv")
        db.execute("INSERT OR REPLACE INTO dungeon_runs(user_id, stage, hp, loot, ts) VALUES(?,1,?,0,?)",
                   (uid, hp, ts))
    text, kb = dungeon_view(uid, 1, hp, 0, ts)
    _, enemy_name, _ = dungeon_enemy(uid, 1, ts)
    await send_creature_photo(ctx, update.effective_chat.id, enemy_name, text, reply_markup=kb)


def dungeon_step(uid, stage, choice):
    with tx():
        run = db.execute("SELECT * FROM dungeon_runs WHERE user_id=?", (uid,)).fetchone()
        if not run or run["stage"] != stage or time.time() - run["ts"] > DUNGEON_TTL:
            return {"kind": "alert", "text": "این مرحله دیگه معتبر نیست."}
        hp, loot = run["hp"], run["loot"]
        u = user_by_id(uid)
        lvl = level_of(u["xp"])
        em, nm, mult = dungeon_enemy(uid, stage, run["ts"])
        scale = 1 + lvl * 0.03
        dscale = (1 + lvl * 0.035) * mult                     # خسارت با لول و قدرت دشمن بزرگ می‌شه (باس خطرناک‌تره)
        armor = best_power(uid, "armor")
        found_lines = []
        if choice == "f":
            if random.random() < dungeon_fight_chance(uid, u, mult):
                loot += int(random.randint(40, 90) * scale * (0.8 + 0.2 * mult))
                dmg, log = random.randint(5, 20), f"⚔️ {em} {nm} رو شکست دادی و غنیمت گرفتی!"
                if stage < 3 and random.random() < 0.10:
                    key = roll_item(u, DUNGEON_W, 0.1 + race_mod(uid, "rare"))
                    if key:
                        found_lines.append(grant_loot_item(uid, key)[0])
            else:
                dmg, log = random.randint(20, 45), f"💥 {nm} زخمیت کرد و غنیمتی نگرفتی."
        else:
            if random.random() < max(0.45, min(0.88, 0.85 - (mult - 1) * 0.35)):
                loot += int(random.randint(10, 30) * scale)
                dmg, log = random.randint(0, 8), "🕵️ بی‌صدا رد شدی و یه چیزی پیدا کردی."
            else:
                dmg, log = random.randint(10, 25), f"👀 {nm} دیدت و بهت حمله کرد."
        red = min(0.75, armor / 200 + (0.05 if u["cls"] == "warrior" else 0) + race_mod(uid, "def"))
        dmg = max(0, int(dmg * dscale * (1 - red)))
        hp -= dmg
        log += f"\n💔 -{dmg} جان"
        if found_lines:
            log += "\n" + "\n".join(found_lines)
        if hp <= 0:
            if qty(uid, "potion2") > 0:
                use_one(uid, "potion2")
                hp = 75 if u["cls"] == "alchemist" else 60
                log += f"\n🧪✨ معجون بزرگ خوردی و با قدرت برگشتی! (جان: {hp})"
            elif qty(uid, "potion") > 0:
                use_one(uid, "potion")
                hp = 40 if u["cls"] == "alchemist" else 25
                log += f"\n🧪 معجون خوردی و از مرگ نجات پیدا کردی! (جان: {hp})"
            else:
                db.execute("DELETE FROM dungeon_runs WHERE user_id=?", (uid,))
                xp, note = grant_xp(uid, 5)
                return {"kind": "end", "text": f"{log}\n\n💀 تو سرداب مردی و غنیمت‌ها از دست رفت.\n✨ +{xp} XP{note}"}
        if stage >= 3:
            total = int((loot + random.randint(30, 80) * scale) * reward_mult(uid))
            db.execute("DELETE FROM dungeon_runs WHERE user_id=?", (uid,))
            add_coins(uid, total)
            xp, note = grant_xp(uid, 40)
            add_fame(uid, 8)
            war_add(uid, 8)
            drops = []
            luck = 0.1 + race_mod(uid, "rare")
            for _ in range(2):
                if random.random() < 0.5:
                    key = roll_item(u, DUNGEON_W, luck)
                    if key:
                        drops.append(grant_loot_item(uid, key)[0])
            if random.random() < 0.18:
                relic = [k for k in ("dgn1", "dgn2") if ITEMS[k][3] <= lvl]
                if relic:
                    drops.append("🌟 غنیمت ویژه‌ی سرداب!\n" + grant_loot_item(uid, random.choice(relic))[0])
            text = f"{log}\n\n🏆 از سرداب زنده بیرون اومدی!\n💰 جایزه: {total} سکه\n✨ +{xp} XP{note}"
            if drops:
                text += "\n\n📦 غنیمت سرداب:\n" + "\n".join(drops)
            return {"kind": "end", "text": text}
        ts2 = time.time()
        db.execute("UPDATE dungeon_runs SET stage=?, hp=?, loot=?, ts=? WHERE user_id=?",
                   (stage + 1, hp, loot, ts2, uid))
        return {"kind": "next", "log": log, "stage": stage + 1, "hp": hp, "loot": loot, "ts": ts2}


async def cb_dungeon(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 4 or not parts[1].isdigit() or not parts[2].isdigit() or parts[3] not in ("f", "s"):
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این سرداب مال تو نیست.", show_alert=True)
    res = dungeon_step(uid, int(parts[2]), parts[3])
    if res["kind"] == "alert":
        return await q.answer(res["text"], show_alert=True)
    await q.answer()
    if res["kind"] == "end":
        await safe_edit(q, res["text"])
        return await send_event_sticker(ctx, q.message.chat_id, "win" if "🏆" in res["text"] else "lose", 1.0)
    text, kb = dungeon_view(uid, res["stage"], res["hp"], res["loot"], res["ts"])
    await safe_edit(q, f"{res['log']}\n\n{text}", kb)
    _, enemy_name, _ = dungeon_enemy(uid, res["stage"], res["ts"])
    await send_creature_photo(ctx, q.message.chat_id, enemy_name, text, reply_markup=kb)


# ============================== دوستان ==============================
def are_friends(a, b):
    x, y = sorted((a, b))
    return db.execute("SELECT 1 FROM friends WHERE a=? AND b=?", (x, y)).fetchone() is not None


@command("دوست", "friend")
async def cmd_friend(update, ctx, args):
    msg = update.message
    target = msg.reply_to_message.from_user if msg.reply_to_message else None
    if not target or target.is_bot or target.id == update.effective_user.id:
        return await msg.reply_text("برای درخواست دوستی، روی پیام بازیکن موردنظر ریپلای کن و بنویس: دوست")
    me, other = get_user(update.effective_user), user_by_id(target.id)
    if not has_char(other):
        return await msg.reply_text("این بازیکن هنوز شخصیت نساخته.")
    if are_friends(me["id"], other["id"]):
        return await msg.reply_text("شما از قبل دوست هستید.")
    db.execute("INSERT OR REPLACE INTO friend_requests(from_id, to_id, chat_id, ts) VALUES(?,?,?,?)",
               (me["id"], other["id"], msg.chat_id, time.time()))
    kb = Markup([[Btn("✅ قبول دوستی", f"friend_accept:{me['id']}:{other['id']}"),
                  Btn("❌ رد", f"friend_reject:{me['id']}:{other['id']}")]])
    await msg.reply_text(f"🤝 {me['name']} برای {other['name']} درخواست دوستی فرستاد.", reply_markup=kb)


async def cb_friend(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return await q.answer()
    action, from_id, to_id = parts[0], int(parts[1]), int(parts[2])
    if q.from_user.id != to_id:
        return await q.answer("این درخواست برای تو نیست.", show_alert=True)
    try:
        with tx():
            req = db.execute("SELECT ts FROM friend_requests WHERE from_id=? AND to_id=?", (from_id, to_id)).fetchone()
            if not req:
                raise _Early(q.answer("این درخواست قبلاً تعیین تکلیف شده.", show_alert=True))
            db.execute("DELETE FROM friend_requests WHERE from_id=? AND to_id=?", (from_id, to_id))
            expired = time.time() - req["ts"] > 86400
            if action == "friend_accept" and not expired:
                a, b = sorted((from_id, to_id))
                db.execute("INSERT OR IGNORE INTO friends(a, b, since) VALUES(?,?,?)", (a, b, time.time()))
    except _Early as _e:
        return await _e.coro
    if expired:
        await q.answer("درخواست منقضی شده بود.")
        return await safe_edit(q, "⌛ درخواست دوستی منقضی شد.")
    if action == "friend_accept":
        await q.answer("درخواست دوستی قبول شد! ❤️")
        return await safe_edit(q, f"🤝 دوستی بین {uname(from_id)} و {uname(to_id)} ثبت شد.")
    await q.answer("درخواست رد شد.")
    await safe_edit(q, "❌ درخواست دوستی رد شد.")


@command("دوستان", "friends")
async def cmd_friends(update, ctx, args):
    uid = update.effective_user.id
    rows = db.execute("SELECT u.* FROM friends f JOIN users u ON u.id=CASE WHEN f.a=? THEN f.b ELSE f.a END "
                      "WHERE f.a=? OR f.b=? ORDER BY u.name", (uid, uid, uid)).fetchall()
    if not rows:
        return await update.message.reply_text("🤝 هنوز دوستی نداری. روی پیام یه بازیکن ریپلای کن و بنویس «دوست».")
    await update.message.reply_text("🤝 فهرست دوستان\n\n" + "\n".join(
        f"• {r['name']} — لول {level_of(r['xp'])} | {CLASSES.get(r['cls'], ('—',))[0]}" for r in rows))


@command("حذف دوست", "unfriend")
async def cmd_unfriend(update, ctx, args):
    rm = update.message.reply_to_message
    if not rm:
        return await update.message.reply_text("برای حذف دوست، روی پیام او ریپلای کن و بنویس: حذف دوست")
    a, b = sorted((update.effective_user.id, rm.from_user.id))
    cur = db.execute("DELETE FROM friends WHERE a=? AND b=?", (a, b))
    await update.message.reply_text("دوستی حذف شد." if cur.rowcount else "این بازیکن توی فهرست دوستانت نیست.")


# ============================== زیرساخت: متا، رویداد، صندوق پیام ==============================
def meta_get(k, default=None):
    r = db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default


def meta_set(k, v):
    db.execute("INSERT INTO meta(k, v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


_EVENT = {}


def _event_load():
    if not _EVENT:
        _EVENT.update(mult=float(meta_get("event_mult", 1) or 1), until=float(meta_get("event_until", 0) or 0),
                      name=meta_get("event_name", "") or "🎉 رویداد ویژه")
    return _EVENT


def is_golden_friday(now=None):
    now = time.time() if now is None else now
    return time.gmtime(now + 3.5 * 3600).tm_wday == 4   # جمعه به وقت ایران (UTC+3:30)


def xp_mult():
    return event_mult()[0] * season_perk("xp")


# ---------- صندوق پیام: خبر دادن به بازیکن‌هایی که آنلاین نیستن ----------
def notify(uid, text):
    db.execute("INSERT INTO notices(user_id, text, ts) VALUES(?,?,?)", (uid, text, time.time()))


async def deliver_notices(ctx, chat_id, uid):
    rows = db.execute("SELECT id, text FROM notices WHERE user_id=? ORDER BY id LIMIT 5", (uid,)).fetchall()
    if not rows:
        return
    name = (user_by_id(uid) or {"name": ""})["name"]
    await ctx.bot.send_message(chat_id, f"📬 پیام‌های تازه برای {name}\n━━━━━━━━━━━━━━\n" +
                               "\n\n".join(r["text"] for r in rows))
    db.execute(f"DELETE FROM notices WHERE id IN ({','.join('?' * len(rows))})", [r["id"] for r in rows])


def give_item(uid, key):
    """وسیله رو می‌ده؛ اگه جا نداشت یا قبلاً داشت، معادل نصف قیمتش سکه می‌ده. متن نتیجه رو برمی‌گردونه."""
    cap = CONSUMABLE_MAX if ITEMS[key][1] == "misc" else 1
    if qty(uid, key) < cap:
        db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                   "ON CONFLICT(user_id, item) DO UPDATE SET qty=qty+1", (uid, key))
        if ITEMS[key][1] in SLOTS:
            auto_equip(uid, key)
        return f"🎁 {ITEMS[key][0]}"
    cash = ITEMS[key][2] // 2
    add_coins(uid, cash)
    return f"🎁 {ITEMS[key][0]} (قبلاً داشتی؛ {cash:,} سکه گرفتی)"


def auto_equip(uid, key):
    cat = ITEMS[key][1]
    cur = db.execute("SELECT item FROM equipped WHERE user_id=? AND slot=?", (uid, cat)).fetchone()
    if not cur or cur["item"] not in ITEMS or enhanced_power(uid, cur["item"]) < enhanced_power(uid, key):
        db.execute("INSERT INTO equipped(user_id, slot, item) VALUES(?,?,?) "
                   "ON CONFLICT(user_id, slot) DO UPDATE SET item=excluded.item", (uid, cat, key))
        return True
    return False


def fmt_days(sec):
    d, rem = divmod(max(0, int(sec)), 86400)
    h = rem // 3600
    return f"{d} روز و {h} ساعت" if d else f"{h} ساعت و {rem % 3600 // 60} دقیقه"


# ============================== فصل‌ها 🌟 ==============================
SEASON_THEMES = [  # (ایموجی، اسم، داستان، نوع مزیت، مقدار، توضیح مزیت)
    ("🔥", "فصل آتش", "شعله‌ها بیدار شدن و غول‌ها سوزان‌تر از همیشه‌ان!", "boss_dmg", 1.10, "+۱۰٪ آسیب به غول‌ها"),
    ("💰", "فصل زر", "بازارها پر از طلاست؛ هر کار سکه‌ی بیشتری داره!", "work_coins", 1.10, "+۱۰٪ سکه‌ی کار"),
    ("⛈", "فصل طوفان", "آسمون غرش می‌کنه و ماجراجوها غنیمت بیشتری می‌برن!", "adv_coins", 1.10, "+۱۰٪ غنیمت ماجراجویی"),
    ("🌠", "فصل ستاره", "ستاره‌ها راه رو روشن کردن؛ یادگیری سریع‌تر می‌شه!", "xp", 1.10, "+۱۰٪ XP"),
    ("🍀", "فصل شانس", "شانس همراه توئه؛ چرخ شانس سخاوتمندتر می‌چرخه!", "wheel", 1.15, "+۱۵٪ جایزه‌ی سکه‌ی چرخ شانس"),
    ("🏪", "فصل بازرگانان", "تجار تخفیف می‌دن و بازار داغه!", "shop", 0.92, "۸٪ تخفیف فروشگاه و کارمزد کمتر بازار"),
    ("🌑", "فصل سایه", "تاریکی همه‌جا رو گرفته؛ ضربه‌های مرگبار از سایه می‌رسن!", "crit", 0.10, "+۱۰٪ شانس ضربه‌ی بحرانی روی غول‌ها"),
]
_SEASON = {}


def season_now():
    if not _SEASON:
        no = meta_get("season_no")
        if no is None:
            end = time.time() + SEASON_DAYS * 86400
            meta_set("season_no", 1)
            meta_set("season_end", end)
            _SEASON.update(no=1, end=end)
        else:
            _SEASON.update(no=int(no), end=float(meta_get("season_end")))
    return _SEASON


def season_theme(no):
    return SEASON_THEMES[(no - 1) % len(SEASON_THEMES)]


def season_perk(kind):
    th = season_theme(season_now()["no"])
    if th[3] == kind:
        return th[4]
    return 0.0 if kind == "crit" else 1.0


def add_sp(uid, pts):
    if pts > 0:
        db.execute("INSERT INTO season_points(season, user_id, pts) VALUES(?,?,?) "
                   "ON CONFLICT(season, user_id) DO UPDATE SET pts=season_points.pts+excluded.pts",
                   (season_now()["no"], uid, pts))


def sp_of(uid, no=None):
    r = db.execute("SELECT pts FROM season_points WHERE season=? AND user_id=?",
                   (no or season_now()["no"], uid)).fetchone()
    return r["pts"] if r else 0


def sp_rank(uid, no=None):
    no = no or season_now()["no"]
    return db.execute("SELECT COUNT(*)+1 FROM season_points WHERE season=? AND pts>?",
                      (no, sp_of(uid, no))).fetchone()[0]


def season_title(uid):
    r = db.execute("SELECT title FROM season_titles WHERE user_id=? ORDER BY season DESC LIMIT 1", (uid,)).fetchone()
    return r["title"] if r else ""


RANK_REWARD = {1: (25000, "champ1"), 2: (15000, "champ2"), 3: (10000, "champ2")}


def settle_season():
    """فصل جاری رو می‌بنده: رتبه‌ها، جایزه‌ها، لقب‌ها؛ بعد فصل بعدی رو شروع می‌کنه."""
    s = season_now()
    no, th = s["no"], season_theme(s["no"])
    with tx():
        rows = db.execute(
            "SELECT p.user_id, p.pts, u.name FROM season_points p JOIN users u ON u.id=p.user_id "
            "WHERE p.season=? AND p.pts>=? ORDER BY p.pts DESC, p.user_id", (no, SEASON_MIN_PTS)).fetchall()
        for i, r in enumerate(rows):
            place, uid = i + 1, r["user_id"]
            coins, extra = min(5000, r["pts"] // 2), ""
            if place in RANK_REWARD:
                bonus, key = RANK_REWARD[place]
                coins += bonus
                db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                           "ON CONFLICT(user_id, item) DO UPDATE SET qty=1", (uid, key))
                extra = f"\n🎖 جایزه‌ی ویژه: {ITEMS[key][0]}"
            elif place <= 10:
                coins += 4000
            if coins:
                add_coins(uid, coins)
            add_fame(uid, {1: 100, 2: 60, 3: 40}.get(place, 15 if place <= 10 else 3))
            if place <= 10:
                db.execute("INSERT OR REPLACE INTO season_results(season, place, user_id, name, pts) VALUES(?,?,?,?,?)",
                           (no, place, uid, r["name"], r["pts"]))
            if place <= 3:
                db.execute("INSERT OR REPLACE INTO season_titles(user_id, season, place, title) VALUES(?,?,?,?)",
                           (uid, no, place, f"{'🥇🥈🥉'[place - 1]} قهرمان {th[1]}"))
            if coins or place <= 10:
                notify(uid, f"{th[0]} فصل {no} ({th[1]}) تموم شد!\n🏅 رتبه‌ی تو: {place} با {r['pts']:,} امتیاز\n"
                            f"💰 جایزه: +{coins:,} سکه{extra}")
        meta_set("season_no", no + 1)
        now = time.time()
        # بسته شدن به‌موقع: ریتم فصل‌ها حفظ می‌شه؛ بسته شدن زودتر (دستی) یا بعد از قطعی طولانی: از همین الان
        end = s["end"] + SEASON_DAYS * 86400 if s["end"] <= now else now + SEASON_DAYS * 86400
        if end <= now:
            end = now + SEASON_DAYS * 86400
        meta_set("season_end", end)
    _SEASON.update(no=no + 1, end=end)


def season_result_text(prev):
    th = season_theme(prev)
    rows = db.execute("SELECT * FROM season_results WHERE season=? ORDER BY place LIMIT 5", (prev,)).fetchall()
    lines = [f"{th[0]} فصل {prev} ({th[1]}) تموم شد!", "━━━━━━━━━━━━━━", "🏆 برترین‌های فصل:"]
    lines += [f"{'🥇🥈🥉🏅🏅'[r['place'] - 1]} {r['name']} — {r['pts']:,} امتیاز" for r in rows]
    return "\n".join(lines) + "\n\n🎁 جایزه‌ها به صندوق پیام برنده‌ها رفت."


def season_intro_text():
    s = season_now()
    th = season_theme(s["no"])
    return (f"🌟 فصل {s['no']} شروع شد! {th[0]} {th[1]}\n━━━━━━━━━━━━━━\n{th[2]}\n\n"
            f"✨ مزیت فصل: {th[5]}\n⏳ مدت: {fmt_days(s['end'] - time.time())}\n\n"
            "📊 امتیاز فصل = XP که توی این فصل جمع می‌کنی.\n"
            "🏆 سه نفر اول لقب و آیتم افسانه‌ای می‌گیرن، ده نفر اول جایزه‌ی سکه.\n"
            "🛣 با «جاده» پله‌پله جایزه بگیر و با «فصل» رتبه‌ات رو ببین!")


_season_tick, _market_sweep_t = {}, [0.0]


async def season_tick(ctx, chat_id):
    """پایان فصل، اعلام نتیجه توی هر گروه (فقط یک بار) و جارو کردن بازار؛ خطاها بی‌صدا."""
    try:
        if time.time() >= season_now()["end"]:
            settle_season()
        now = time.monotonic()
        if now - _market_sweep_t[0] > 300:
            _market_sweep_t[0] = now
            market_sweep()
            db.execute("DELETE FROM notices WHERE ts<?", (time.time() - 14 * 86400,))
        last = _season_tick.get(chat_id)
        if last is not None and now - last < 60:
            return
        if len(_season_tick) > 20000:
            _season_tick.clear()
        _season_tick[chat_id] = now
        c = db.execute("SELECT season_seen FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
        no = season_now()["no"]
        if not c or c["season_seen"] >= no:
            return
        text = season_intro_text()
        if c["season_seen"] > 0 and db.execute("SELECT 1 FROM season_results WHERE season=?", (no - 1,)).fetchone():
            text = season_result_text(no - 1) + "\n\n" + text
        await send_event_sticker(ctx, chat_id, "season", 1.0)
        await ctx.bot.send_message(chat_id, text)
        db.execute("UPDATE chats SET season_seen=? WHERE chat_id=?", (no, chat_id))
    except Exception as e:
        logging.warning("season_tick: %s", e)


@command("فصل", "season")
async def cmd_season(update, ctx, args):
    u = get_user(update.effective_user)
    s = season_now()
    th = season_theme(s["no"])
    top = db.execute("SELECT p.pts, u.name FROM season_points p JOIN users u ON u.id=p.user_id "
                     "WHERE p.season=? AND p.pts>0 ORDER BY p.pts DESC LIMIT 5", (s["no"],)).fetchall()
    lines = [f"🌟 فصل {s['no']} — {th[0]} {th[1]}", "━━━━━━━━━━━━━━", th[2], "",
             f"✨ مزیت فصل: {th[5]}", f"⏳ مونده: {fmt_days(s['end'] - time.time())}"] + \
            (["🔥 فصل داره تموم می‌شه! آخرین فرصت برای بالا رفتن توی جدول!"] if s["end"] - time.time() < 2 * 86400 else []) + [""] + [
             f"📊 امتیاز تو: {sp_of(u['id']):,}  (رتبه‌ی {sp_rank(u['id'])})"]
    if top:
        lines += ["", "🏆 برترین‌های فصل:"] + [f"{'🥇🥈🥉🏅🏅'[i]} {r['name']} — {r['pts']:,}" for i, r in enumerate(top)]
    lines += ["", "🎁 جایزه‌ی پایان فصل: ۳ نفر اول لقب و آیتم افسانه‌ای، ۱۰ نفر اول سکه",
              "🛣 «جاده» = جایزه‌های پله‌ای  |  «برترین فصل» = جدول ۱۰ نفر"]
    await update.message.reply_text("\n".join(lines))


@command("برترین فصل", "رتبه فصل", "seasontop")
async def cmd_season_top(update, ctx, args):
    s = season_now()
    u = get_user(update.effective_user)
    rows = db.execute("SELECT p.pts, u.name FROM season_points p JOIN users u ON u.id=p.user_id "
                      "WHERE p.season=? AND p.pts>0 ORDER BY p.pts DESC LIMIT 10", (s["no"],)).fetchall()
    if not rows:
        return await update.message.reply_text("🏆 هنوز کسی امتیاز فصل نگرفته. اولین نفر باش!")
    lines = [f"🏆 برترین‌های فصل {s['no']} ({season_theme(s['no'])[1]})", "━━━━━━━━━━━━━━"]
    lines += [f"{'🥇🥈🥉'[i] if i < 3 else str(i + 1) + '.'} {r['name']} — {r['pts']:,}" for i, r in enumerate(rows)]
    lines += ["", f"📍 تو: رتبه‌ی {sp_rank(u['id'])} با {sp_of(u['id']):,} امتیاز"]
    await update.message.reply_text("\n".join(lines))


@command("پایان فصل", "endseason", admin=True)
async def cmd_end_season(update, ctx, args):
    settle_season()
    _season_tick.pop(update.effective_chat.id, None)
    await update.message.reply_text("🔚 فصل به‌صورت دستی بسته شد.")
    await season_tick(ctx, update.effective_chat.id)


# ---------- جاده‌ی فصل: ۱۰ پله جایزه ----------
ROAD = [  # (امتیاز لازم، نوع، مقدار)
    (150, "coins", 1500), (400, "item", "lock"), (800, "coins", 3500), (1300, "item", "potion2"),
    (2000, "coins", 6000), (3000, "item", "lock2"), (4200, "coins", 10000), (5600, "item", "potion2"),
    (7200, "coins", 16000), (9000, "item", "road1"),
]


def road_label(kind, val):
    return f"💰 {val:,} سکه" if kind == "coins" else ITEMS[val][0]


def road_claimed(uid, no=None):
    return {r["tier"] for r in db.execute("SELECT tier FROM road_claims WHERE season=? AND user_id=?",
                                          (no or season_now()["no"], uid))}


def road_view(u, note=""):
    uid, no = u["id"], season_now()["no"]
    th, pts, claimed = season_theme(no), sp_of(uid), road_claimed(uid)
    lines = ([note, ""] if note else []) + [f"🛣 جاده‌ی فصل {no} — {th[0]} {th[1]}", f"🌟 امتیاز تو: {pts:,}", "━━━━━━━━━━━━━━"]
    claimable = []
    for i, (need, kind, val) in enumerate(ROAD):
        if i in claimed:
            mark = "✅"
        elif pts >= need:
            mark, _ = "🎁", claimable.append(i)
        else:
            mark = "🔒"
        lines.append(f"{mark} پله {i + 1} — {need:,}: {road_label(kind, val)}")
    nxt = next((i for i, t in enumerate(ROAD) if t[0] > pts), None)
    if nxt is not None:
        base = ROAD[nxt - 1][0] if nxt else 0
        lines += ["", f"🎯 تا پله‌ی {nxt + 1}: [{bar(pts - base, ROAD[nxt][0] - base)}] {ROAD[nxt][0] - pts:,} امتیاز"]
    else:
        lines += ["", "🏁 همه‌ی پله‌ها رو رد کردی! افسانه‌ای!"]
    kb = [[Btn(f"🎁 پله {i + 1}", f"road_claim:{uid}:{i}") for i in claimable[j:j + 3]] for j in range(0, len(claimable), 3)]
    if len(claimable) > 1:
        kb.append([Btn("🎁 دریافت همه", f"road_claim:{uid}:all")])
    return "\n".join(lines), Markup(kb) if kb else None


def road_claim(uid, idx):
    with tx():
        no = season_now()["no"]
        if not 0 <= idx < len(ROAD):
            return False, "پله‌ی نامعتبره."
        need, kind, val = ROAD[idx]
        if sp_of(uid) < need:
            return False, "هنوز به این پله نرسیدی."
        if not db.execute("INSERT OR IGNORE INTO road_claims(season, user_id, tier) VALUES(?,?,?)",
                          (no, uid, idx)).rowcount:
            return False, "این پله رو قبلاً گرفتی."
        if kind == "coins":
            add_coins(uid, val)
            return True, f"💰 +{val:,} سکه"
        return True, give_item(uid, val)


@command("جاده", "road")
async def cmd_road(update, ctx, args):
    text, kb = road_view(get_user(update.effective_user))
    await update.message.reply_text(text, reply_markup=kb)


async def cb_road(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit():
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این دکمه برای تو نیست 😅", show_alert=True)
    claimed_before = road_claimed(uid)
    idxs = [i for i, t in enumerate(ROAD) if i not in claimed_before and sp_of(uid) >= t[0]] if parts[2] == "all" \
        else ([int(parts[2])] if parts[2].isdigit() else [])
    got, errors = [], []
    for i in idxs:
        ok_, text = road_claim(uid, i)
        (got if ok_ else errors).append(text)
    if not got:
        return await q.answer(errors[0] if errors else "چیزی برای دریافت نیست.", show_alert=True)
    await q.answer("🎁 دریافت شد!")
    note = "🎉 دریافت شد:\n" + "\n".join(got)
    text, kb = road_view(user_by_id(uid), note)
    await safe_edit(q, text, kb)
    await send_event_sticker(ctx, q.message.chat_id, "daily", 1.0)


# ============================== آهنگری ⚒ ==============================
FORGE_STEP = {"weapon": 0.08, "armor": 0.06, "tool": 0.08, "charm": 0.04}


def plus_row(uid, key):
    r = db.execute("SELECT plus, fails FROM item_plus WHERE user_id=? AND item=?", (uid, key)).fetchone()
    return (r["plus"], r["fails"]) if r else (0, 0)


def forge_step(key):
    return max(1, math.ceil(ITEMS[key][4] * FORGE_STEP.get(ITEMS[key][1], 0.05)))


def enhanced_power(uid, key):
    return ITEMS[key][4] + plus_row(uid, key)[0] * forge_step(key)


def gear_name(uid, key):
    plus = plus_row(uid, key)[0]
    return f"{ITEMS[key][0]} +{plus}" if plus else ITEMS[key][0]


def forge_cost(key, plus):
    return max(200, int(ITEMS[key][2] * 0.06 * (plus + 1)))


def do_forge(uid, slot):
    with tx():
        key = equipped_items(uid).get(slot)
        if not key:
            return {"error": "توی این اسلات وسیله‌ی فعالی نداری."}
        plus, fails = plus_row(uid, key)
        if plus >= FORGE_MAX:
            return {"error": "این وسیله به حداکثر تقویت رسیده 🔥"}
        cost = forge_cost(key, plus)
        if not spend(uid, cost):
            return {"error": f"سکه‌ی کافی نداری (هزینه: {cost:,})"}
        chance = min(100, FORGE_CHANCE[plus] + 5 * fails)
        success = random.random() * 100 < chance
        note = ""
        if success:
            db.execute("INSERT INTO item_plus(user_id, item, plus, fails) VALUES(?,?,?,0) "
                       "ON CONFLICT(user_id, item) DO UPDATE SET plus=excluded.plus, fails=0", (uid, key, plus + 1))
            _, note = grant_xp(uid, 5 + plus)
            if plus + 1 in (5, 10):
                add_fame(uid, 10 if plus + 1 == 5 else 40)
        else:
            db.execute("INSERT INTO item_plus(user_id, item, plus, fails) VALUES(?,?,?,1) "
                       "ON CONFLICT(user_id, item) DO UPDATE SET fails=item_plus.fails+1", (uid, key, plus))
    return {"ok": success, "key": key, "plus": plus + (1 if success else 0), "cost": cost, "chance": chance, "note": note}


def forge_view(u, note=""):
    uid, eq = u["id"], equipped_items(u["id"])
    lines = ([note, ""] if note else []) + ["⚒ آهنگری", "━━━━━━━━━━━━━━", f"💰 سکه‌ات: {u['coins']:,}", ""]
    kb = []
    for sl in SLOTS:
        key = eq.get(sl)
        if not key:
            lines.append(f"{SLOT_LABELS[sl]}: —")
            continue
        plus, fails = plus_row(uid, key)
        lines.append(f"{SLOT_LABELS[sl]}: {gear_name(uid, key)} • قدرت {enhanced_power(uid, key)}")
        if plus >= FORGE_MAX:
            lines.append("   🔥 حداکثر تقویت!")
            continue
        cost, chance = forge_cost(key, plus), min(100, FORGE_CHANCE[plus] + 5 * fails)
        pity = f" (+{5 * fails}٪ جبرانی)" if fails else ""
        lines.append(f"   ⚒ بعدی: +{plus + 1} — {cost:,} سکه — شانس {chance}٪{pity}")
        kb.append([Btn(f"⚒ تقویت {SLOT_LABELS[sl]} ({cost:,})", f"forge:{uid}:{sl}")])
    lines += ["", "💡 شکست فقط هزینه رو می‌گیره و وسیله هیچ‌وقت خراب نمی‌شه؛ هر شکست شانس بعدی رو بیشتر می‌کنه!"]
    return "\n".join(lines), Markup(kb) if kb else None


@command("آهنگری", "forge", level=5)
async def cmd_forge(update, ctx, args):
    text, kb = forge_view(get_user(update.effective_user))
    await update.message.reply_text(text, reply_markup=kb)


async def cb_forge(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit() or parts[2] not in SLOTS:
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این دکمه برای تو نیست 😅", show_alert=True)
    if level_of(uxp(uid)) < 5 and not is_admin(uid):
        return await q.answer("آهنگری از لول ۵ باز می‌شه.", show_alert=True)
    res = do_forge(uid, parts[2])
    if "error" in res:
        return await q.answer(res["error"], show_alert=True)
    name = ITEMS[res["key"]][0]
    if res["ok"]:
        await q.answer(f"✅ +{res['plus']} شد!")
        note = f"✅ تقویت موفق! {name} حالا +{res['plus']} شد 🔥" + res["note"]
        await send_event_sticker(ctx, q.message.chat_id, "levelup" if "🎊🎉" in res["note"] else "forge",
                                 1.0 if res["plus"] >= 5 else None)
    else:
        await q.answer("💥 نشد! ولی دفعه‌ی بعد شانست بیشتره")
        note = f"💥 تقویت ناموفق! ({res['cost']:,} سکه رفت)\nوسیله سالمه و شانس بعدی‌ت +۵٪ بیشتره 💪"
        await send_event_sticker(ctx, q.message.chat_id, "lose")
    text, kb = forge_view(user_by_id(uid), note)
    await safe_edit(q, text, kb)


# ============================== بازار بازیکن‌ها 🏪 ==============================
MARKET_CATS = [("all", "🏪 همه"), ("weapon", "⚔️"), ("armor", "🛡"), ("tool", "⛏"), ("charm", "🍀")]


def tradeable(key):
    return key in ITEMS and ITEMS[key][1] in SLOTS and key not in HIDDEN_ITEMS


def market_fee(chat_id=0):
    base = 0.02 if season_perk("shop") < 1 else MARKET_FEE
    market_level = city_building_level(chat_id, "بازار") if chat_id else 0
    specialty_discount = 0.005 if chat_id and city_level(chat_id) > 0 and ensure_city_profile(chat_id)["specialty"] == "trade" else 0
    return max(0.01, base - min(0.03, market_level * 0.005) - specialty_discount)


def market_sweep():
    """آگهی‌های منقضی رو می‌بنده و وسیله رو به فروشنده برمی‌گردونه."""
    rows = db.execute("SELECT * FROM market WHERE expires<=?", (time.time(),)).fetchall()
    if not rows:
        return 0
    with tx():
        for r in rows:
            if db.execute("DELETE FROM market WHERE id=?", (r["id"],)).rowcount:
                give_item(r["seller"], r["item"])
                notify(r["seller"], f"⌛ آگهی {ITEMS[r['item']][0]} منقضی شد و وسیله به کوله‌ات برگشت.")
    return len(rows)


def list_item(uid, key, pct):
    with tx():
        if not tradeable(key):
            return False, "این وسیله قابل عرضه نیست."
        if pct not in MARKET_PCTS:
            return False, "قیمت نامعتبره."
        if qty(uid, key) <= 0:
            return False, "این وسیله رو نداری."
        if db.execute("SELECT COUNT(*) FROM market WHERE seller=?", (uid,)).fetchone()[0] >= MARKET_MAX_LIST:
            return False, f"حداکثر {MARKET_MAX_LIST} آگهی فعال می‌تونی داشته باشی."
        price, now = max(50, ITEMS[key][2] * pct // 100), time.time()
        db.execute("UPDATE items SET qty=qty-1 WHERE user_id=? AND item=?", (uid, key))
        db.execute("INSERT INTO market(seller, item, price, ts, expires) VALUES(?,?,?,?,?)",
                   (uid, key, price, now, now + MARKET_TTL))
    return True, price


def cancel_listing(uid, lid):
    with tx():
        row = db.execute("SELECT * FROM market WHERE id=? AND seller=?", (lid, uid)).fetchone()
        if not row:
            return False, "این آگهی دیگه وجود نداره."
        db.execute("DELETE FROM market WHERE id=?", (lid,))
        give_item(uid, row["item"])
    return True, f"{ITEMS[row['item']][0]} به کوله‌ات برگشت."


def market_buy(uid, lid, chat_id=0):
    with tx():
        row = db.execute("SELECT * FROM market WHERE id=?", (lid,)).fetchone()
        if not row:
            return False, "این آگهی دیگه وجود نداره (فروخته یا لغو شد)."
        if row["expires"] <= time.time():
            return False, "این آگهی منقضی شده."
        key, seller, price, u = row["item"], row["seller"], row["price"], user_by_id(uid)
        if seller == uid:
            return False, "نمی‌تونی آگهی خودت رو بخری."
        if not item_usable(u, key):
            return False, f"🔐 این وسیله ویژه‌ی {req_text(key)} هست."
        if level_of(u["xp"]) < ITEMS[key][3] and not is_admin(uid):
            return False, f"🔒 این وسیله از لول {ITEMS[key][3]} باز می‌شه."
        if qty(uid, key) > 0 or db.execute("SELECT 1 FROM market WHERE seller=? AND item=?", (uid, key)).fetchone():
            return False, "این وسیله رو قبلاً داری."
        premium = max(0, price - item_price(u, key))   # مبلغِ بالاتر از قیمت فعلی فروشگاه، یعنی عملاً انتقال پول
        if premium:
            cap = TRANSFER_DAILY_PER_LEVEL * level_of(u["xp"])
            db.execute("INSERT OR IGNORE INTO daily_stats(user_id, day) VALUES(?, ?)", (uid, today()))
            sent = db.execute("SELECT sent FROM daily_stats WHERE user_id=? AND day=?", (uid, today())).fetchone()["sent"]
            if sent + premium > cap:
                return False, (f"این آگهی {premium:,} سکه بالاتر از قیمت فروشگاهه و به سقف انتقال روزانه‌ات "
                               f"({cap:,}) حساب می‌شه؛ امروز {sent:,} مصرف کردی.")
        if not spend(uid, price):
            return False, f"سکه‌ات کافی نیست! (قیمت: {price:,})"
        if premium:
            db.execute("UPDATE daily_stats SET sent=sent+? WHERE user_id=? AND day=?", (premium, uid, today()))
        fee = int(price * market_fee(chat_id))
        add_coins(seller, price - fee)
        db.execute("DELETE FROM market WHERE id=?", (lid,))
        db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                   "ON CONFLICT(user_id, item) DO UPDATE SET qty=qty+1", (uid, key))
        auto_equip(uid, key)
        db.execute("UPDATE users SET market_sales=market_sales+1 WHERE id=?", (seller,))
        # آیتمِ پیداشده از غنیمت با انتقال هم «پیداشده» می‌مونه؛ وگرنه با خریدِ ساختگی توی بازار می‌شد
        # با نرخ ۵۰٪ (به‌جای ۲٪) فروختش و سکه از هیچ ساخت.
        if db.execute("SELECT 1 FROM found_items WHERE user_id=? AND item=?", (seller, key)).fetchone():
            db.execute("INSERT OR IGNORE INTO found_items(user_id, item) VALUES(?,?)", (uid, key))
        db.execute("DELETE FROM found_items WHERE user_id=? AND item=?", (seller, key))
        db.execute("DELETE FROM item_plus WHERE user_id=? AND item=?", (seller, key))  # خریدار نسخه‌ی تقویت‌نشده می‌گیره؛ تقویت فروشنده نباید بمونه
        notify(seller, f"🏷 {u['name']} وسیله‌ی {ITEMS[key][0]} تو رو {price:,} سکه خرید!\n"
                       f"💰 +{price - fee:,} سکه به حسابت اومد (کارمزد بازار: {fee:,})")
    return True, f"{ITEMS[key][0]} رو {price:,} سکه خریدی! ✅"


def _listing_line(i, r, viewer):
    key = r["item"]
    tag = ITEM_RARITY.get(key, "")
    pct = int(100 * r["price"] / max(1, ITEMS[key][2]))
    lock = "" if level_of(viewer["xp"]) >= ITEMS[key][3] else f" 🔒لول {ITEMS[key][3]}"
    return (f"{i}) {tag + ' ' if tag else ''}{ITEMS[key][0]}{req_label(key)}{lock}\n"
            f"   💰 {r['price']:,} سکه ({pct}٪ قیمت فروشگاه) • 👤 {r['sname']} • ⏳ {fmt_days(r['expires'] - time.time())}\n"
            f"   {ITEMS[key][5]}")


def market_view(u, cat="all", page=0, note="", chat_id=0):
    market_sweep()
    uid = u["id"]
    rows = [r for r in db.execute(
        "SELECT m.*, s.name AS sname FROM market m JOIN users s ON s.id=m.seller ORDER BY m.price, m.id LIMIT 500")
        if (cat == "all" or ITEMS[r["item"]][1] == cat) and (item_usable(u, r["item"]) or r["seller"] == uid)]
    pages = max(1, math.ceil(len(rows) / MARKET_PAGE))
    page = max(0, min(page, pages - 1))
    chunk = rows[page * MARKET_PAGE:(page + 1) * MARKET_PAGE]
    lines = ([note, ""] if note else []) + ["🏪 بازار بازیکن‌ها", "━━━━━━━━━━━━━━",
                                            f"💰 سکه‌ات: {u['coins']:,}   📄 صفحه‌ی {page + 1}/{pages}", ""]
    kb = []
    if not chunk:
        lines.append("😴 هنوز آگهی‌ای نیست. اولین نفر باش و وسیله‌ات رو عرضه کن!")
    for i, r in enumerate(chunk, 1):
        lines.append(_listing_line(i, r, u))
        if r["seller"] != uid:
            kb.append([Btn(f"🛒 {i}) {ITEMS[r['item']][0]} — {r['price']:,}", f"mk_buy:{uid}:{r['id']}:{cat}:{page}")])
    kb.append([Btn(("• " if c == cat else "") + label, f"mk_page:{uid}:{c}:0") for c, label in MARKET_CATS])
    nav = []
    if page > 0:
        nav.append(Btn("◀️ قبلی", f"mk_page:{uid}:{cat}:{page - 1}"))
    if page < pages - 1:
        nav.append(Btn("بعدی ▶️", f"mk_page:{uid}:{cat}:{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([Btn("🏷 عرضه‌ی وسیله", f"mk_offer:{uid}"), Btn("📋 آگهی‌های من", f"mk_mine:{uid}")])
    lines += ["", f"💡 فقط وسایل مناسب کلاس/شغل تو نشون داده می‌شه • کارمزد فروش {int(market_fee(chat_id) * 100)}٪"]
    return "\n".join(lines), Markup(kb)


def offer_view(u, note=""):
    uid = u["id"]
    have = [k for k in owned(uid) if tradeable(k) and qty(uid, k) > 0]
    have.sort(key=lambda k: (ITEMS[k][1], ITEMS[k][2]))
    lines = ([note, ""] if note else []) + ["🏷 عرضه‌ی وسیله توی بازار", "━━━━━━━━━━━━━━",
                                            f"چه وسیله‌ای رو می‌خوای بفروشی؟ (حداکثر {MARKET_MAX_LIST} آگهی، {MARKET_TTL // 3600} ساعت اعتبار)"]
    kb = [[Btn(f"{ITEMS[k][0]} • قدرت {enhanced_power(uid, k)}", f"mk_pick:{uid}:{k}")] for k in have]
    if not have:
        lines.append("\n🎒 وسیله‌ی قابل عرضه‌ای نداری (وسایل ویژه‌ی جایزه‌ها قابل فروش نیستن).")
    kb.append([Btn("⬅️ بازار", f"mk_page:{uid}:all:0")])
    return "\n".join(lines), Markup(kb)


def offer_price_view(u, key, chat_id=0):
    uid, base = u["id"], ITEMS[key][2]
    fee = int(market_fee(chat_id) * 100)
    lines = ["🏷 قیمت‌گذاری", "━━━━━━━━━━━━━━", f"{ITEMS[key][0]}{req_label(key)}", f"💰 قیمت فروشگاه: {base:,}",
             f"🧾 کارمزد بازار: {fee}٪ (از مبلغ فروش کم می‌شه)",
             "⚠️ مبلغ بالاتر از ۱۰۰٪ توی سقف انتقال روزانه‌ی خریدار حساب می‌شه.",
             "⚠️ تقویت (+) وسیله با فروش از بین می‌ره؛ خریدار نسخه‌ی معمولی می‌گیره.", "", "قیمت رو انتخاب کن:"]
    kb = [[Btn(f"{p}٪ • {max(50, base * p // 100):,} سکه (دریافتی {max(50, base * p // 100) - int(max(50, base * p // 100) * market_fee(chat_id)):,})",
               f"mk_list:{uid}:{key}:{p}")] for p in MARKET_PCTS]
    kb.append([Btn("⬅️ برگشت", f"mk_offer:{uid}")])
    return "\n".join(lines), Markup(kb)


def mine_view(u, note=""):
    uid = u["id"]
    rows = db.execute("SELECT * FROM market WHERE seller=? ORDER BY id", (uid,)).fetchall()
    lines = ([note, ""] if note else []) + ["📋 آگهی‌های من", "━━━━━━━━━━━━━━"]
    kb = []
    if not rows:
        lines.append("آگهی فعالی نداری.")
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}) {ITEMS[r['item']][0]} — {r['price']:,} سکه • ⏳ {fmt_days(r['expires'] - time.time())}")
        kb.append([Btn(f"❌ لغو {ITEMS[r['item']][0]}", f"mk_cancel:{uid}:{r['id']}")])
    kb.append([Btn("🏷 عرضه‌ی وسیله", f"mk_offer:{uid}"), Btn("⬅️ بازار", f"mk_page:{uid}:all:0")])
    return "\n".join(lines), Markup(kb)


@command("بازار", "market", level=5)
async def cmd_market(update, ctx, args):
    text, kb = market_view(get_user(update.effective_user), chat_id=update.effective_chat.id)
    await update.message.reply_text(text, reply_markup=kb)


@command("عرضه", "offer", level=5)
async def cmd_offer(update, ctx, args):
    text, kb = offer_view(get_user(update.effective_user))
    await update.message.reply_text(text, reply_markup=kb)


@command("آگهی‌های من", "آگهی ها", "آگهی", "mylistings", level=5)
async def cmd_mine(update, ctx, args):
    text, kb = mine_view(get_user(update.effective_user))
    await update.message.reply_text(text, reply_markup=kb)


async def cb_market(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) < 2 or not parts[1].isdigit():
        return await q.answer()
    uid, act = int(parts[1]), parts[0]
    if q.from_user.id != uid:
        return await q.answer("این دکمه برای تو نیست 😅", show_alert=True)
    if level_of(uxp(uid)) < 5 and not is_admin(uid):
        return await q.answer("بازار از لول ۵ باز می‌شه.", show_alert=True)
    u = user_by_id(uid)
    cats = {c for c, _ in MARKET_CATS}
    if act == "mk_page" and len(parts) == 4 and parts[2] in cats and parts[3].isdigit():
        text, kb = market_view(u, parts[2], int(parts[3]), chat_id=q.message.chat_id)
    elif act == "mk_buy" and len(parts) == 5 and parts[2].isdigit() and parts[3] in cats and parts[4].isdigit():
        ok_, msg = market_buy(uid, int(parts[2]), q.message.chat_id)
        if not ok_:
            return await q.answer(msg, show_alert=True)
        await q.answer("✅ خریدی!")
        await send_event_sticker(ctx, q.message.chat_id, "market")
        text, kb = market_view(user_by_id(uid), parts[3], int(parts[4]), "✅ " + msg, q.message.chat_id)
    elif act == "mk_offer":
        text, kb = offer_view(u)
    elif act == "mk_mine":
        text, kb = mine_view(u)
    elif act == "mk_pick" and len(parts) == 3 and tradeable(parts[2]) and qty(uid, parts[2]) > 0:
        text, kb = offer_price_view(u, parts[2], q.message.chat_id)
    elif act == "mk_list" and len(parts) == 4 and parts[3].isdigit():
        ok_, res = list_item(uid, parts[2], int(parts[3]))
        if not ok_:
            return await q.answer(res, show_alert=True)
        await q.answer("✅ آگهی ثبت شد!")
        text, kb = mine_view(user_by_id(uid), f"✅ آگهی ثبت شد! قیمت: {res:,} سکه")
    elif act == "mk_cancel" and len(parts) == 3 and parts[2].isdigit():
        ok_, msg = cancel_listing(uid, int(parts[2]))
        await q.answer(msg, show_alert=not ok_)
        text, kb = mine_view(user_by_id(uid), ("✅ " if ok_ else "") + msg)
    else:
        return await q.answer()
    await safe_edit(q, text, kb)


# ============================== همراه‌ها 🐾 ==============================
SPECIES = {  # کلید: (ایموجی، اسم، نادری ۱ تا ۴، نوع توانایی، پایه٪، شیب٪ در هر لول)
    "dog": ("🐕", "سگ وفادار", 1, "coins", 3, 0.4), "cat": ("🐈", "گربه‌ی شانس", 1, "luck", 3, 0.4),
    "rabbit": ("🐇", "خرگوش چابک", 1, "xp", 3, 0.4), "fox": ("🦊", "روباه حیله‌گر", 1, "loot", 3, 0.4),
    "wolf": ("🐺", "گرگ شکارچی", 2, "dmg", 5, 0.6), "owl": ("🦉", "جغد دانا", 2, "xp", 5, 0.6),
    "boar": ("🐗", "گراز زره‌پوش", 2, "defense", 5, 0.6), "snake": ("🐍", "مار زهری", 2, "dmg", 5, 0.6),
    "eagle": ("🦅", "عقاب تیزبین", 3, "loot", 8, 0.8), "bear": ("🐻", "خرس قدرتمند", 3, "defense", 8, 0.8),
    "lion": ("🦁", "شیر جنگل", 3, "dmg", 8, 0.8), "panther": ("🐆", "یوزپلنگ سریع", 3, "coins", 8, 0.8),
    "dragon": ("🐉", "اژدهای کوچک", 4, "dmg", 12, 1.0), "unicorn": ("🦄", "تک‌شاخ جادویی", 4, "luck", 12, 1.0),
    "phoenix": ("🔥", "ققنوس", 4, "xp", 12, 1.0), "kraken": ("🐙", "کراکن بچه", 4, "coins", 12, 1.0),
}
RARITY_TAG = {1: "⚪ معمولی", 2: "🟦 نادر", 3: "🟪 حماسی", 4: "🟧 افسانه‌ای"}
BONUS_TEXT = {"coins": "سکه‌ی کار", "xp": "XP", "dmg": "آسیب به غول‌ها", "luck": "شانس برد ماجراجویی",
              "loot": "غنیمت ماجراجویی", "defense": "کاهش خسارت ماجراجویی"}
BONUS_CAP = {"coins": 25, "xp": 25, "loot": 30, "dmg": 40, "luck": 10, "defense": 25}
STAGE_MULT = {1: 1.0, 2: 1.15, 3: 1.3}
STAGE_NAME = {1: "🍼 نوزاد", 2: "⚔️ بالغ", 3: "👑 افسانه‌ای"}
EGG_ODDS = {1: [(1, 75), (2, 20), (3, 4.5), (4, 0.5)], 2: [(2, 65), (3, 30), (4, 5)], 3: [(3, 60), (4, 40)]}
HATCH_TIME = {1: 3 * 3600, 2: 6 * 3600, 3: 12 * 3600}
TRIPS = {1: (3600, 0.03), 4: (4 * 3600, 0.12), 8: (8 * 3600, 0.30)}   # ساعت: (مدت، شانس تخم)


def pet_xp_for(level):
    return 40 * (level - 1) * level // 2


def pet_level(xp):
    lvl = 1
    while lvl < PET_MAX_LEVEL and xp >= pet_xp_for(lvl + 1):
        lvl += 1
    return lvl


def pet_stage(level):
    return 1 if level < 10 else 2 if level < 20 else 3


def satiety(p, now=None):
    now = time.time() if now is None else now
    return max(0, min(100, int(100 - (now - p["fed_at"]) / 3600 * 3)))


def mood_factor(sat):
    return 1.0 if sat >= 30 else 0.4 if sat > 0 else 0.0


def pet_away(p, now=None):
    now = time.time() if now is None else now
    return p["trip_kind"] != 0 and p["trip_end"] > now


def pet_pct(p, now=None):
    """درصدِ توانایی فعلی همراه (با لول، تکامل و سیری)."""
    sp, lvl = SPECIES[p["species"]], pet_level(p["xp"])
    raw = (sp[4] + (lvl - 1) * sp[5]) * STAGE_MULT[pet_stage(lvl)] * mood_factor(satiety(p, now))
    return min(BONUS_CAP[sp[3]], raw)


def active_pet(uid):
    return db.execute("SELECT p.* FROM pets p JOIN users u ON u.active_pet=p.id WHERE u.id=? AND p.user_id=u.id",
                      (uid,)).fetchone()


def pet_bonus(uid, kind):
    p = active_pet(uid)
    if not p or p["species"] not in SPECIES or SPECIES[p["species"]][3] != kind or pet_away(p):
        return 0.0
    return pet_pct(p)


def add_pet_xp(p, amount):
    """XP همراه رو اضافه می‌کنه؛ اگه لول‌آپ یا تکامل شد، توی صندوق پیام صاحبش خبر می‌ذاره."""
    if amount <= 0:
        return
    cur = db.execute("SELECT xp FROM pets WHERE id=?", (p["id"],)).fetchone()
    if not cur:
        return
    new = min(pet_xp_for(PET_MAX_LEVEL), cur["xp"] + amount)
    if new == cur["xp"]:
        return
    db.execute("UPDATE pets SET xp=? WHERE id=?", (new, p["id"]))
    old_l, new_l = pet_level(cur["xp"]), pet_level(new)
    if new_l > old_l:
        extra = (f"\n✨ تکامل! حالا {STAGE_NAME[pet_stage(new_l)]} شد و توانایی‌ش قوی‌تر شد!"
                 if pet_stage(new_l) > pet_stage(old_l) else "")
        notify(p["user_id"], f"🐾 {p['name']} به لول {new_l} رسید!{extra}")


def pet_gain(uid, amount):
    p = active_pet(uid)
    if p:
        add_pet_xp(p, amount)


def feed_cost(p):
    return 150 + pet_level(p["xp"]) * 40


def pet_stat(uid):
    rows = db.execute("SELECT xp, species FROM pets WHERE user_id=?", (uid,)).fetchall()
    return (pet_level(max((r["xp"] for r in rows), default=0)) if rows else 0,
            1 if any(SPECIES.get(r["species"], (0, 0, 0))[2] == 4 for r in rows) else 0)


def pet_profile_line(uid):
    p = active_pet(uid)
    if not p or p["species"] not in SPECIES:
        return "🐾 همراه: —"
    return f"🐾 همراه: {SPECIES[p['species']][0]} {html.escape(p['name'])} • لول {pet_level(p['xp'])}"


@command("برترین همراه‌ها", "برترین همراه", "toppets")
async def cmd_top_pets(update, ctx, args):
    rows = db.execute("SELECT p.*, u.name AS owner FROM pets p JOIN users u ON u.id=p.user_id "
                      "ORDER BY p.xp DESC, p.id LIMIT 10").fetchall()
    if not rows:
        return await update.message.reply_text("🐾 هنوز همراهی ثبت نشده. اولین نفر باش و «تخم» رو بزن!")
    lines = ["🏆 برترین همراه‌های سرزمین", "━━━━━━━━━━━━━━"]
    for i, r in enumerate(rows):
        sp, lvl = SPECIES[r["species"]], pet_level(r["xp"])
        lines.append(f"{'🥇🥈🥉'[i] if i < 3 else str(i + 1) + '.'} {sp[0]} {r['name']} {RARITY_TAG[sp[2]].split()[0]} "
                     f"• لول {lvl} • {STAGE_NAME[pet_stage(lvl)]}\n     👤 {r['owner']}")
    await update.message.reply_text("\n".join(lines))


def pet_view(u, note=""):
    uid, now = u["id"], time.time()
    p = active_pet(uid)
    lines = ([note, ""] if note else []) + ["🐾 همراه تو", "━━━━━━━━━━━━━━"]
    if not p:
        lines += ["هنوز همراهی نداری!", "🥚 توی «تخم» جوجه‌کشی کن یا از فروشگاه تخم بخر."]
        return "\n".join(lines), Markup([[Btn("🥚 تخم‌ها", f"pet_eggs:{uid}")]])
    sp, lvl = SPECIES[p["species"]], pet_level(p["xp"])
    sat, away = satiety(p, now), pet_away(p, now)
    lines.append(f"{sp[0]} {p['name']}   {RARITY_TAG[sp[2]]} • {STAGE_NAME[pet_stage(lvl)]}")
    if lvl >= PET_MAX_LEVEL:
        lines.append(f"⭐ لول {lvl} (حداکثر!)")
    else:
        base, nxt = pet_xp_for(lvl), pet_xp_for(lvl + 1)
        lines.append(f"⭐ لول {lvl}  [{bar(p['xp'] - base, nxt - base)}] {p['xp'] - base:,}/{nxt - base:,}")
    mood = ("😋 سیر" if sat >= 60 else "🙂 خوبه" if sat >= 30 else
            "😟 گرسنه‌ست! توانایی‌ش ضعیفه" if sat > 0 else "😵 بی‌حاله! توانایی‌ش خاموشه")
    lines.append(f"🍖 سیری: [{bar(sat, 100)}] {sat}٪ — {mood}")
    lines.append(f"✨ توانایی: +{pet_pct(p, now):.1f}٪ {BONUS_TEXT[sp[3]]}" + ("  (موقع ماموریت خاموشه)" if away else ""))
    if p["trip_kind"]:
        lines.append(f"🧭 توی ماموریته؛ برمی‌گرده: {fmt_time(p['trip_end'] - now)}" if away
                     else "🎁 از ماموریت برگشته! جایزه‌ش آماده‌ست.")
    kb = [[Btn(f"🍖 غذا ({feed_cost(p):,})", f"pet_feed:{uid}"), Btn("🎾 بازی", f"pet_play:{uid}")]]
    if p["trip_kind"] and not away:
        kb.append([Btn("🎁 دریافت جایزه‌ی ماموریت", f"pet_claim:{uid}:{p['id']}")])
    elif not p["trip_kind"]:
        kb.append([Btn(f"🧭 {h} ساعته", f"pet_go:{uid}:{h}") for h in TRIPS])
    kb.append([Btn("🐾 همراه‌ها", f"pet_list:{uid}"), Btn("🥚 تخم‌ها", f"pet_eggs:{uid}")])
    return "\n".join(lines), Markup(kb)


def pets_view(u, note=""):
    uid, now = u["id"], time.time()
    rows = db.execute("SELECT * FROM pets WHERE user_id=? ORDER BY id", (uid,)).fetchall()
    lines = ([note, ""] if note else []) + [f"🐾 همراه‌های تو ({len(rows)}/{PET_MAX})", "━━━━━━━━━━━━━━"]
    kb = []
    if not rows:
        lines.append("هنوز همراهی نداری. «تخم» رو بزن!")
    for i, p in enumerate(rows, 1):
        sp, lvl = SPECIES[p["species"]], pet_level(p["xp"])
        mark = "✅ فعال" if u["active_pet"] == p["id"] else ""
        trip = (" • 🧭 ماموریت" if pet_away(p, now) else " • 🎁 جایزه آماده" if p["trip_kind"] else "")
        lines.append(f"{i}) {sp[0]} {p['name']} {RARITY_TAG[sp[2]].split()[0]} • لول {lvl} • +{pet_pct(p, now):.0f}٪ {BONUS_TEXT[sp[3]]}"
                     f" {mark}{trip}")
        row = []
        if u["active_pet"] != p["id"]:
            row += [Btn(f"🔄 {p['name']}", f"pet_set:{uid}:{p['id']}"), Btn("🕊 رها", f"pet_rel:{uid}:{p['id']}")]
        if p["trip_kind"] and not pet_away(p, now):
            row.append(Btn(f"🎁 {p['name']}", f"pet_claim:{uid}:{p['id']}"))
        if row:
            kb.append(row)
    kb.append([Btn("🐾 همراه", f"pet_menu:{uid}"), Btn("🥚 تخم‌ها", f"pet_eggs:{uid}")])
    return "\n".join(lines), Markup(kb)


def eggs_view(u, note=""):
    uid, now = u["id"], time.time()
    inc = db.execute("SELECT * FROM incubator WHERE user_id=? ORDER BY ready", (uid,)).fetchall()
    npets = db.execute("SELECT COUNT(*) FROM pets WHERE user_id=?", (uid,)).fetchone()[0]
    lines = ([note, ""] if note else []) + ["🥚 تخم‌ها و جوجه‌کشی", "━━━━━━━━━━━━━━",
                                            f"🐾 همراه‌ها: {npets}/{PET_MAX}   🔥 دستگاه: {len(inc)}/{INCUBATOR_SLOTS}", ""]
    kb = []
    have = {t: qty(uid, f"egg{t}") for t in HATCH_TIME}
    if any(have.values()):
        lines.append("🎒 تخم‌های تو:")
    for t, n in have.items():
        if n > 0:
            lines.append(f"{ITEMS[f'egg{t}'][0]} × {n} — {fmt_time(HATCH_TIME[t])} تا شکستن\n   {ITEMS[f'egg{t}'][5]}")
            kb.append([Btn(f"🔥 جوجه‌کشی {ITEMS[f'egg{t}'][0]}", f"egg_start:{uid}:{t}")])
    if not any(have.values()):
        lines.append("🎒 تخمی نداری. از «فروشگاه» (بخش متفرقه) بخر یا از ماموریت و رویدادها بگیر.")
    if inc:
        lines += ["", "🔥 توی دستگاه:"]
    for r in inc:
        ready = r["ready"] <= now
        egg_nm = ITEMS["egg%d" % r["tier"]][0]
        lines.append(f"{egg_nm} — " + ("آماده‌ی شکستن! 🐣" if ready else f"{fmt_time(r['ready'] - now)} مونده"))
        if ready:
            kb.append([Btn("🐣 شکستن تخم", f"egg_hatch:{uid}:{r['id']}")])
    kb.append([Btn("🐾 همراه", f"pet_menu:{uid}")])
    return "\n".join(lines), Markup(kb)


def pick_species(tier):
    odds = EGG_ODDS[tier]
    rarity = random.choices([r for r, _ in odds], [w for _, w in odds])[0]
    return random.choice([k for k, v in SPECIES.items() if v[2] == rarity])


def start_incubation(uid, tier):
    with tx():
        key = f"egg{tier}"
        if tier not in HATCH_TIME or qty(uid, key) <= 0:
            return False, "این تخم رو نداری."
        slots = db.execute("SELECT COUNT(*) FROM incubator WHERE user_id=?", (uid,)).fetchone()[0]
        if slots >= INCUBATOR_SLOTS:
            return False, f"دستگاه پره! (حداکثر {INCUBATOR_SLOTS} تخم هم‌زمان)"
        npets = db.execute("SELECT COUNT(*) FROM pets WHERE user_id=?", (uid,)).fetchone()[0]
        if npets + slots >= PET_MAX:
            return False, f"جای همراه نداری (حداکثر {PET_MAX})؛ اول یکی رو رها کن."
        db.execute("UPDATE items SET qty=qty-1 WHERE user_id=? AND item=?", (uid, key))
        db.execute("INSERT INTO incubator(user_id, tier, ready) VALUES(?,?,?)", (uid, tier, time.time() + HATCH_TIME[tier]))
    return True, f"🔥 {ITEMS[key][0]} توی دستگاه گذاشته شد؛ {fmt_time(HATCH_TIME[tier])} دیگه می‌شکنه!"


def hatch_egg(uid, iid):
    with tx():
        row = db.execute("SELECT * FROM incubator WHERE id=? AND user_id=?", (iid, uid)).fetchone()
        if not row:
            return None, "این تخم دیگه نیست."
        if row["ready"] > time.time():
            return None, f"⏳ هنوز {fmt_time(row['ready'] - time.time())} مونده تا بشکنه."
        if db.execute("SELECT COUNT(*) FROM pets WHERE user_id=?", (uid,)).fetchone()[0] >= PET_MAX:
            return None, f"جای همراه نداری (حداکثر {PET_MAX})؛ اول یکی رو رها کن."
        key = pick_species(row["tier"])
        now = time.time()
        cur = db.execute("INSERT INTO pets(user_id, species, name, xp, fed_at, played_at, born) VALUES(?,?,?,?,?,?,?)",
                         (uid, key, SPECIES[key][1], 0, now - FEED_COOLDOWN, 0, now))
        db.execute("DELETE FROM incubator WHERE id=?", (iid,))
        db.execute("UPDATE users SET hatched=hatched+1 WHERE id=?", (uid,))
        if not active_pet(uid):
            db.execute("UPDATE users SET active_pet=? WHERE id=?", (cur.lastrowid, uid))
    return {"id": cur.lastrowid, "species": key}, ""


def do_feed(uid):
    with tx():
        p = active_pet(uid)
        if not p:
            return False, "همراهی نداری! اول «تخم» رو ببین 🥚"
        left = p["fed_at"] + FEED_COOLDOWN - time.time()
        if left > 0:
            return False, f"⏳ {fmt_time(left)} دیگه می‌تونی غذا بدی (الان سیره)."
        cost = feed_cost(p)
        if not spend(uid, cost):
            return False, f"سکه‌ی کافی نداری (هزینه‌ی غذا: {cost:,})"
        db.execute("UPDATE pets SET fed_at=? WHERE id=?", (time.time(), p["id"]))
        add_pet_xp(p, 50 + pet_level(p["xp"]) * 2)
    return True, f"🍖 {p['name']} غذا خورد و حسابی سیر شد! (-{cost:,} سکه)"


def do_play(uid):
    with tx():
        p = active_pet(uid)
        if not p:
            return False, "همراهی نداری! اول «تخم» رو ببین 🥚"
        left = p["played_at"] + PLAY_COOLDOWN - time.time()
        if left > 0:
            return False, f"⏳ {fmt_time(left)} دیگه می‌تونی بازی کنی (الان خسته‌ست)."
        db.execute("UPDATE pets SET played_at=? WHERE id=?", (time.time(), p["id"]))
        add_pet_xp(p, 20)
        found = ""
        if random.random() < 0.08:
            coins = random.randint(20, 100)
            add_coins(uid, coins)
            found = f"\n🎁 {p['name']} یه چیزی پیدا کرد: +{coins} سکه!"
    return True, f"🎾 با {p['name']} بازی کردی! ✨ +20 XP همراه{found}"


def do_trip(uid, hours):
    with tx():
        p = active_pet(uid)
        if not p:
            return False, "همراهی نداری!"
        if hours not in TRIPS:
            return False, "ماموریت نامعتبره."
        if p["trip_kind"]:
            return False, "همراهت الان ماموریت داره؛ اول جایزه‌ش رو بگیر."
        db.execute("UPDATE pets SET trip_kind=?, trip_end=? WHERE id=?", (hours, time.time() + TRIPS[hours][0], p["id"]))
    return True, f"🧭 {p['name']} راهی ماموریت {hours} ساعته شد! (تا برگرده توانایی‌ش خاموشه)"


def claim_trip(uid, pid):
    with tx():
        p = db.execute("SELECT * FROM pets WHERE id=? AND user_id=?", (pid, uid)).fetchone()
        if not p or not p["trip_kind"]:
            return False, "ماموریتی برای دریافت نیست."
        if p["trip_end"] > time.time():
            return False, f"⏳ هنوز {fmt_time(p['trip_end'] - time.time())} مونده."
        hours, sp, lvl = p["trip_kind"], SPECIES[p["species"]], pet_level(p["xp"])
        coins = int((50 + 10 * lvl) * hours * (1 + 0.1 * sp[2]) * random.uniform(0.8, 1.2))
        add_coins(uid, coins)
        db.execute("UPDATE pets SET trip_kind=0, trip_end=0 WHERE id=?", (pid,))
        add_pet_xp(p, 15 * hours)
        db.execute("UPDATE users SET trips=trips+1 WHERE id=?", (uid,))
        egg = ""
        if random.random() < TRIPS[hours][1]:
            egg = "\n" + give_item(uid, "egg2" if random.random() < 0.15 else "egg1")
    return True, f"🧭 {p['name']} از ماموریت {hours} ساعته برگشت!\n💰 +{coins:,} سکه  ✨ +{15 * hours} XP همراه{egg}"


def clean_pet_name(text):
    name = " ".join("".join(ch for ch in text if ch.isprintable() and ch not in "<>&").split())
    return name[:16].strip()


@command("همراه", "pet", level=3)
async def cmd_pet(update, ctx, args):
    u = get_user(update.effective_user)
    note = ""
    if not u["pet_gift"]:   # هدیه‌ی خوش‌آمد: یه تخم رایگان، فقط یک بار
        with tx():
            db.execute("UPDATE users SET pet_gift=1 WHERE id=?", (u["id"],))
            give_item(u["id"], "egg1")
        note = "🎁 هدیه‌ی خوش‌آمد: یه 🥚 تخم معمولی گرفتی! از «تخم» جوجه‌کشیش کن."
        u = user_by_id(u["id"])
    text, kb = pet_view(u, note)
    await update.message.reply_text(text, reply_markup=kb)


@command("همراه‌ها", "pets", level=3)
async def cmd_pets(update, ctx, args):
    text, kb = pets_view(get_user(update.effective_user))
    await update.message.reply_text(text, reply_markup=kb)


@command("تخم", "تخم‌ها", "eggs", level=3)
async def cmd_eggs(update, ctx, args):
    text, kb = eggs_view(get_user(update.effective_user))
    await update.message.reply_text(text, reply_markup=kb)


@command("نام همراه", "namepet", args=True, level=3)
async def cmd_name_pet(update, ctx, args):
    u = get_user(update.effective_user)
    p = active_pet(u["id"])
    if not p:
        return await update.message.reply_text("همراهی نداری! اول «تخم» رو ببین 🥚")
    name = clean_pet_name(" ".join(args))
    if not name:
        return await update.message.reply_text("اسم رو بنویس. مثال: نام همراه فندق  (حداکثر ۱۶ حرف)")
    db.execute("UPDATE pets SET name=? WHERE id=?", (name, p["id"]))
    await update.message.reply_text(f"✏️ اسم همراهت شد: {SPECIES[p['species']][0]} {name}")


async def cb_pet(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) < 2 or not parts[1].isdigit():
        return await q.answer()
    act, uid = parts[0], int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این دکمه برای تو نیست 😅", show_alert=True)
    u = user_by_id(uid)
    if level_of(u["xp"]) < 3 and not is_admin(uid):
        return await q.answer("همراه از لول ۳ باز می‌شه.", show_alert=True)
    chat_id = q.message.chat_id
    arg = parts[2] if len(parts) > 2 else ""
    note = ""
    view = "pet"
    if act == "pet_menu":
        pass
    elif act == "pet_feed":
        ok_, note = do_feed(uid)
        if not ok_:
            return await q.answer(note, show_alert=True)
        await send_event_sticker(ctx, chat_id, "pet")
    elif act == "pet_play":
        ok_, note = do_play(uid)
        if not ok_:
            return await q.answer(note, show_alert=True)
        await send_event_sticker(ctx, chat_id, "pet")
    elif act == "pet_go" and arg.isdigit():
        ok_, note = do_trip(uid, int(arg))
        if not ok_:
            return await q.answer(note, show_alert=True)
    elif act == "pet_claim" and arg.isdigit():
        ok_, note = claim_trip(uid, int(arg))
        if not ok_:
            return await q.answer(note, show_alert=True)
        await send_event_sticker(ctx, chat_id, "daily")
    elif act == "pet_list":
        view = "list"
    elif act == "pet_set" and arg.isdigit():
        p = db.execute("SELECT * FROM pets WHERE id=? AND user_id=?", (int(arg), uid)).fetchone()
        if not p:
            return await q.answer("این همراه دیگه نیست.", show_alert=True)
        db.execute("UPDATE users SET active_pet=? WHERE id=?", (p["id"], uid))
        note = f"✅ {SPECIES[p['species']][0]} {p['name']} همراه فعالت شد!"
        view = "list"
    elif act == "pet_rel" and arg.isdigit():
        p = db.execute("SELECT * FROM pets WHERE id=? AND user_id=?", (int(arg), uid)).fetchone()
        if not p or u["active_pet"] == p["id"] or p["trip_kind"]:
            return await q.answer("این همراه رو نمی‌شه رها کرد (فعاله یا ماموریته).", show_alert=True)
        sp = SPECIES[p["species"]]
        kb = Markup([[Btn("🕊 آره، رها کن", f"pet_relyes:{uid}:{p['id']}"), Btn("↩️ نه", f"pet_list:{uid}")]])
        await q.answer()
        return await safe_edit(q, f"🕊 مطمئنی می‌خوای {sp[0]} {p['name']} ({RARITY_TAG[sp[2]]}، لول {pet_level(p['xp'])}) رو رها کنی؟\n"
                                  "این کار برگشت نداره!", kb)
    elif act == "pet_relyes" and arg.isdigit():
        try:
            with tx():
                p = db.execute("SELECT * FROM pets WHERE id=? AND user_id=?", (int(arg), uid)).fetchone()
                if not p or user_by_id(uid)["active_pet"] == p["id"] or p["trip_kind"]:
                    raise _Early(q.answer("این همراه رو نمی‌شه رها کرد.", show_alert=True))
                db.execute("DELETE FROM pets WHERE id=?", (p["id"],))
        except _Early as _e:
            return await _e.coro
        note = f"🕊 {p['name']} رها شد و آزاد رفت..."
        view = "list"
    elif act == "pet_eggs":
        view = "eggs"
    elif act == "egg_start" and arg.isdigit():
        ok_, note = start_incubation(uid, int(arg))
        if not ok_:
            return await q.answer(note, show_alert=True)
        view = "eggs"
    elif act == "egg_hatch" and arg.isdigit():
        res, err = hatch_egg(uid, int(arg))
        if not res:
            return await q.answer(err, show_alert=True)
        sp = SPECIES[res["species"]]
        note = (f"🐣🎉 تخم شکست! {sp[0]} {sp[1]} به دنیا اومد!\n{RARITY_TAG[sp[2]]} • توانایی: {BONUS_TEXT[sp[3]]}")
        await send_event_sticker(ctx, chat_id, "hatch", 1.0)
        view = "eggs"
    else:
        return await q.answer()
    await q.answer()
    u = user_by_id(uid)
    fn = {"pet": pet_view, "list": pets_view, "eggs": eggs_view}[view]
    text, kb = fn(u, note)
    await safe_edit(q, text, kb)


# ============================== غول جهانی 🌍 ==============================
WORLD_BOSSES = [("تایتان آتشین", "🌋", 1.0), ("اژدهای کهکشان", "🐲", 1.2), ("دیو سیاره‌خوار", "☄️", 1.3),
                ("چشم ابدی", "🧿", 1.1), ("ملکه‌ی عنکبوت‌ها", "🕷", 0.9)]
_world_tick, _world_global = {}, [None]


def world_active():
    return db.execute("SELECT * FROM world_boss WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()


def chat_label(cid, here=None):
    c = db.execute("SELECT title, username FROM chats WHERE chat_id=?", (cid,)).fetchone()
    if c and c["username"]:
        return f"{c['title']} (@{c['username']})"
    if c and cid == here:
        return f"{c['title']} (گروه شما)"
    return "🔒 یه گروه خصوصی"


def spawn_world(force=False):
    if world_active():
        return None
    rows = db.execute("SELECT xp FROM users WHERE gender<>'' AND cls<>'' AND id IN "
                      "(SELECT DISTINCT user_id FROM chat_players WHERE ts>=?)", (time.time() - 72 * 3600,)).fetchall()
    if len(rows) < WORLD_MIN_PLAYERS and not force:
        meta_set("world_next", time.time() + 6 * 3600)
        return None
    name, emoji, mult = random.choice(WORLD_BOSSES)
    hp = int(max(1, sum(2500 + 100 * level_of(r["xp"]) for r in rows) or 3 * 3700) * mult)
    now = time.time()
    db.execute("INSERT INTO world_boss(name, emoji, max_hp, hp, t_start, t_end, status) VALUES(?,?,?,?,?,?,'active')",
               (name, emoji, hp, hp, now, now + WORLD_TTL))
    return world_active()


def world_card(b, here=None, uid=None):
    now = time.time()
    pl = db.execute("SELECT d.dmg, u.name FROM world_damage d JOIN users u ON u.id=d.user_id WHERE d.boss_id=? AND d.dmg>0 "
                    "ORDER BY d.dmg DESC LIMIT 5", (b["id"],)).fetchall()
    ch = db.execute("SELECT chat_id, dmg FROM world_chat_damage WHERE boss_id=? AND dmg>0 ORDER BY dmg DESC LIMIT 5",
                    (b["id"],)).fetchall()
    lines = [f"🌍 {b['emoji']} {b['name']} — غول جهانی!", "━━━━━━━━━━━━━━",
             f"❤️ [{bar(b['hp'], b['max_hp'], 12)}]", f"   {b['hp']:,} / {b['max_hp']:,}",
             f"⏳ مونده: {fmt_days(b['t_end'] - now)}"]
    if pl:
        lines += ["", "🏆 برترین مبارزها:"] + [f"{'🥇🥈🥉🏅🏅'[i]} {r['name']} — {r['dmg']:,}" for i, r in enumerate(pl)]
    if ch:
        lines += ["", "🏘 برترین گروه‌ها:"] + [f"{'🥇🥈🥉🏅🏅'[i]} {chat_label(r['chat_id'], here)} — {r['dmg']:,}" for i, r in enumerate(ch)]
    if uid:
        me = db.execute("SELECT dmg, hits FROM world_damage WHERE boss_id=? AND user_id=?", (b["id"], uid)).fetchone()
        if me:
            lines += ["", f"👤 سهم تو: {me['dmg']:,} آسیب ({me['hits']} ضربه)"]
    if here:
        mine = db.execute("SELECT dmg FROM world_chat_damage WHERE boss_id=? AND chat_id=?", (b["id"], here)).fetchone()
        if mine:
            rank = db.execute("SELECT COUNT(*)+1 FROM world_chat_damage WHERE boss_id=? AND dmg>?", (b["id"], mine["dmg"])).fetchone()[0]
            lines.append(f"📍 گروه شما: رتبه‌ی {rank} با {mine['dmg']:,} آسیب")
    lines += ["", f"💡 هر ضربه هر {WORLD_HIT_COOLDOWN // 60} دقیقه. جایزه‌ی پایان نبرد به سهم آسیب تو بستگی داره و "
                  "۵ نفر اول 🐲 تخم افسانه‌ای می‌گیرن!"]
    return "\n".join(lines), Markup([[Btn("⚔️ حمله جهانی!", "world_hit")]])


def world_result_text(b, here=None):
    won = b["status"] == "won"
    pl = db.execute("SELECT d.dmg, u.name FROM world_damage d JOIN users u ON u.id=d.user_id WHERE d.boss_id=? AND d.dmg>0 "
                    "ORDER BY d.dmg DESC LIMIT 5", (b["id"],)).fetchall()
    ch = db.execute("SELECT chat_id, dmg FROM world_chat_damage WHERE boss_id=? AND dmg>0 ORDER BY dmg DESC LIMIT 5",
                    (b["id"],)).fetchall()
    n = db.execute("SELECT COUNT(*) FROM world_damage WHERE boss_id=? AND dmg>0", (b["id"],)).fetchone()[0]
    head = (f"🏆🌍 {b['emoji']} {b['name']} نابود شد!\nهمه‌ی بازیکن‌ها با هم پیروز شدیم! 🎉" if won
            else f"💨🌍 {b['emoji']} {b['name']} فرار کرد!\nدفعه‌ی بعد باید محکم‌تر بزنیم!")
    lines = [head, "━━━━━━━━━━━━━━", f"👥 {n} نفر توی نبرد شرکت کردن"]
    if pl:
        lines += ["", "🏆 برترین مبارزها:"] + [f"{'🥇🥈🥉🏅🏅'[i]} {r['name']} — {r['dmg']:,}" for i, r in enumerate(pl)]
    if ch:
        lines += ["", "🏘 برترین گروه‌ها:"] + [f"{'🥇🥈🥉🏅🏅'[i]} {chat_label(r['chat_id'], here)} — {r['dmg']:,}" for i, r in enumerate(ch)]
    return "\n".join(lines) + "\n\n🎁 جایزه‌ها به صندوق پیام شرکت‌کننده‌ها رفت."


def settle_world(bid, killed):
    """نبرد رو می‌بنده و جایزه‌ها رو بر اساس سهم آسیب تقسیم می‌کنه."""
    with tx():
        b = db.execute("SELECT * FROM world_boss WHERE id=? AND status='active'", (bid,)).fetchone()
        if not b:
            return False
        rows = db.execute("SELECT d.user_id, d.dmg, d.hits, u.xp FROM world_damage d JOIN users u ON u.id=d.user_id "
                          "WHERE d.boss_id=? AND d.dmg>0 ORDER BY d.dmg DESC", (bid,)).fetchall()
        total = sum(r["dmg"] for r in rows)
        pool = int(b["max_hp"] * (0.6 if killed else 0.12))
        place_bonus = {0: 0.10, 1: 0.06, 2: 0.04}
        for i, r in enumerate(rows):
            uid = r["user_id"]
            coins = int(pool * r["dmg"] / total) + (int(pool * place_bonus[i]) if killed and i in place_bonus else 0)
            parts = [f"💰 +{coins:,} سکه"]
            if coins:
                add_coins(uid, coins)
            grant_xp(uid, 40 if killed else 8)
            fp = 3
            if killed:
                fp = 40 + {0: 30, 1: 20, 2: 10}.get(i, 0) if r["hits"] >= 3 else 8
            add_fame(uid, fp)
            if killed:
                if i < 5:
                    parts.append(give_item(uid, "egg3"))
                elif r["hits"] >= 5 and level_of(r["xp"]) >= 5:
                    parts.append(give_item(uid, "egg1"))
                if r["dmg"] >= b["max_hp"] * 0.005:
                    parts.append(give_item(uid, "world1"))
                if r["hits"] >= 3:
                    db.execute("UPDATE users SET world_wins=world_wins+1 WHERE id=?", (uid,))
            notify(uid, f"🌍 نبرد با {b['emoji']} {b['name']} تموم شد! " + ("پیروز شدیم 🏆" if killed else "غول فرار کرد 💨") +
                        f"\n🏅 رتبه‌ی تو: {i + 1} با {r['dmg']:,} آسیب\n" + "\n".join(parts))
        db.execute("UPDATE world_boss SET status=?, t_end=? WHERE id=?", ("won" if killed else "lost", time.time(), bid))
        meta_set("world_next", time.time() + random.randint(*WORLD_GAP))
    return True


def do_world_hit(u, chat_id):
    uid = u["id"]
    with tx():
        b = world_active()
        if not b or b["t_end"] <= time.time():
            return {"kind": "alert", "text": "الان غول جهانی‌ای نیست 😴"}
        u = user_by_id(uid)
        left = cd_left(u, "last_world", WORLD_HIT_COOLDOWN)
        if left > 0:
            return {"kind": "alert", "text": f"⏳ {fmt_time(left)} دیگه می‌تونی به غول جهانی حمله کنی."}
        set_time(uid, "last_world")
        dmg, note = boss_damage_roll(u)
        barracks = city_building_level(chat_id, "پادگان")
        city_profile = ensure_city_profile(chat_id) if city_level(chat_id) > 0 else None
        if dmg and city_profile and city_profile["specialty"] == "fortress":
            dmg = int(dmg * 1.03)
            note = (note + " • " if note else "") + "🏰 برتری دژ +۳٪"
        if dmg and barracks:
            dmg = int(dmg * (1 + min(0.20, barracks * 0.02)))
            note = (note + " • " if note else "") + f"🛡 پادگان شهر +{min(20, barracks * 2)}٪"
        dmg = min(dmg, b["hp"])
        if dmg > 0:
            db.execute("INSERT INTO world_damage(boss_id, user_id, dmg, hits) VALUES(?,?,?,1) "
                       "ON CONFLICT(boss_id, user_id) DO UPDATE SET dmg=world_damage.dmg+excluded.dmg, hits=world_damage.hits+1",
                       (b["id"], uid, dmg))
            db.execute("INSERT INTO world_chat_damage(boss_id, chat_id, dmg) VALUES(?,?,?) "
                       "ON CONFLICT(boss_id, chat_id) DO UPDATE SET dmg=world_chat_damage.dmg+excluded.dmg",
                       (b["id"], chat_id, dmg))
            db.execute("UPDATE world_boss SET hp=hp-? WHERE id=?", (dmg, b["id"]))
            chat_score(chat_id, 1 + dmg // 40)
        xp, lvl_note = grant_xp(uid, 3)
        hp = b["hp"] - dmg
        mine = db.execute("SELECT dmg FROM world_damage WHERE boss_id=? AND user_id=?", (b["id"], uid)).fetchone()
        res = {"kind": "hit", "dmg": dmg, "note": note, "hp": hp, "max": b["max_hp"], "name": b["name"], "emoji": b["emoji"],
               "xp": xp, "lvl": lvl_note, "mine": mine["dmg"] if mine else 0}
        if hp <= 0:
            settle_world(b["id"], True)
            res["kind"] = "kill"
        return res


def world_hit_text(u, res, here=None):
    hp = max(0, res["hp"])
    lines = [f"⚔️ {u['name']} به {res['emoji']} {res['name']} (غول جهانی) حمله کرد!",
             f"💥 {res['dmg']:,} آسیب" if res["dmg"] else "💨 ضربه‌ت خطا رفت!"]
    if res["note"] and res["dmg"]:
        lines.append(res["note"])
    lines += [f"❤️ [{bar(hp, res['max'], 12)}] {hp:,}/{res['max']:,}", f"👤 مجموع آسیب تو: {res['mine']:,}",
              f"✨ +{res['xp']} XP" + res["lvl"]]
    text = "\n".join(lines)
    if res["kind"] == "kill":
        b = db.execute("SELECT * FROM world_boss WHERE name=? AND status='won' ORDER BY id DESC LIMIT 1", (res["name"],)).fetchone()
        text += "\n\n" + (world_result_text(b, here) if b else "")
    return text


async def world_tick(ctx, chat_id):
    """ظهور و فرار غول جهانی و اعلام‌ها توی هر گروه (فقط یک بار)؛ خطاها بی‌صدا."""
    try:
        mono, now = time.monotonic(), time.time()
        if _world_global[0] is None or mono - _world_global[0] > 20:
            _world_global[0] = mono
            b = world_active()
            if b and b["t_end"] <= now:
                settle_world(b["id"], False)
            elif not b:
                nxt = float(meta_get("world_next", 0) or 0)
                if nxt == 0:
                    meta_set("world_next", now + 6 * 3600)   # اولین غول، شش ساعت بعد از شروع فعالیت
                elif now >= nxt:
                    spawn_world()
        last = _world_tick.get(chat_id)
        if last is not None and mono - last < 60:
            return
        if len(_world_tick) > 20000:
            _world_tick.clear()
        _world_tick[chat_id] = mono
        c = db.execute("SELECT world_spawn_seen, world_end_seen FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
        if not c:
            return
        b = world_active()
        if b and c["world_spawn_seen"] < b["id"]:
            text, kb = world_card(b, chat_id)
            await send_event_sticker(ctx, chat_id, "world", 1.0)
            await send_creature_photo(ctx, chat_id, b["name"], "🚨🌍 رویداد جهانی! یک غول عظیم‌الجثه به همه‌ی گروه‌ها حمله کرده!\n\n" + text,
                                      reply_markup=kb)
            db.execute("UPDATE chats SET world_spawn_seen=? WHERE chat_id=?", (b["id"], chat_id))
        done = db.execute("SELECT * FROM world_boss WHERE status!='active' ORDER BY id DESC LIMIT 1").fetchone()
        if done and c["world_end_seen"] < done["id"]:
            if now - done["t_end"] < 86400:
                await send_event_sticker(ctx, chat_id, "worldwin" if done["status"] == "won" else "lose", 1.0)
                await ctx.bot.send_message(chat_id, world_result_text(done, chat_id))
            db.execute("UPDATE chats SET world_end_seen=? WHERE chat_id=?", (done["id"], chat_id))
    except Exception as e:
        logging.warning("world_tick: %s", e)


@command("غول جهانی", "worldboss")
async def cmd_world(update, ctx, args):
    u = get_user(update.effective_user)
    here = update.effective_chat.id
    b = world_active()
    if b:
        text, kb = world_card(b, here, u["id"])
        return await update.message.reply_text(text, reply_markup=kb)
    done = db.execute("SELECT * FROM world_boss WHERE status!='active' ORDER BY id DESC LIMIT 1").fetchone()
    if done and time.time() - done["t_end"] < 3 * 86400:
        return await update.message.reply_text(world_result_text(done, here))
    nxt = float(meta_get("world_next", 0) or 0)
    wait = f"\n⏳ حداقل {fmt_days(nxt - time.time())} دیگه" if nxt > time.time() else ""
    await update.message.reply_text("😴 الان غول جهانی‌ای نیست.\n🌍 هر چند روز یه بار یه غول عظیم ظاهر می‌شه و "
                                    "همه‌ی گروه‌ها ۴۸ ساعت با هم می‌جنگن!" + wait)


@command("حمله جهانی", "worldhit", level=5)
async def cmd_world_hit(update, ctx, args):
    u = get_user(update.effective_user)
    here = update.effective_chat.id
    res = do_world_hit(u, here)
    if res["kind"] == "alert":
        return await update.message.reply_text(res["text"])
    await update.message.reply_text(world_hit_text(u, res, here))
    if res["kind"] == "kill":
        done = db.execute("SELECT id FROM world_boss WHERE status='won' ORDER BY id DESC LIMIT 1").fetchone()
        if done:
            db.execute("UPDATE chats SET world_end_seen=MAX(world_end_seen,?) WHERE chat_id=?", (done["id"], here))
        await send_event_sticker(ctx, here, "worldwin", 1.0)
    elif "🎊🎉" in res["lvl"]:
        await send_event_sticker(ctx, here, "levelup", 1.0)


async def cb_world(update, ctx):
    q = update.callback_query
    u = get_user(q.from_user)
    here = q.message.chat_id
    if level_of(u["xp"]) < 5 and not is_admin(u["id"]):
        return await q.answer("حمله‌ی جهانی از لول ۵ باز می‌شه.", show_alert=True)
    res = do_world_hit(u, here)
    if res["kind"] == "alert":
        return await q.answer(res["text"], show_alert=True)
    await q.answer(f"💥 {res['dmg']:,} آسیب زدی!" if res["dmg"] else "💨 ضربه‌ت خطا رفت!")
    if res["kind"] == "kill":
        await safe_edit(q, world_hit_text(u, res, here))
        done = db.execute("SELECT id FROM world_boss WHERE status='won' ORDER BY id DESC LIMIT 1").fetchone()
        if done:
            db.execute("UPDATE chats SET world_end_seen=MAX(world_end_seen,?) WHERE chat_id=?", (done["id"], here))
        return await send_event_sticker(ctx, here, "worldwin", 1.0)
    last = _boss_edit.get(("w", here))
    if last is None or time.monotonic() - last >= 4:
        _boss_edit[("w", here)] = time.monotonic()
        b = world_active()
        if b:
            text, kb = world_card(b, here, u["id"])
            await safe_edit(q, text, kb)


@command("احضار غول جهانی", "spawnworld", admin=True)
async def cmd_spawn_world(update, ctx, args):
    if world_active():
        return await update.message.reply_text("یه غول جهانی همین الان فعاله.")
    spawn_world(force=True)
    _world_tick.pop(update.effective_chat.id, None)
    await world_tick(ctx, update.effective_chat.id)


@command("پایان غول جهانی", "endworld", admin=True)
async def cmd_end_world(update, ctx, args):
    b = world_active()
    if not b:
        return await update.message.reply_text("غول جهانی فعالی نیست.")
    settle_world(b["id"], False)
    _world_tick.pop(update.effective_chat.id, None)
    await update.message.reply_text("🔚 غول جهانی به‌صورت دستی بسته شد.")
    await world_tick(ctx, update.effective_chat.id)


# ============================== زمان ایران و تقویم شمسی ==============================
JALALI_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
WEEKDAYS = {0: "دوشنبه", 1: "سه‌شنبه", 2: "چهارشنبه", 3: "پنجشنبه", 4: "جمعه", 5: "شنبه", 6: "یکشنبه"}
_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa(x):
    return str(x).translate(_FA)


def tehran_now(now=None):
    return (time.time() if now is None else now) + 3.5 * 3600


def tehran_day(now=None):
    return int(tehran_now(now) // 86400)


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def date_line(now=None):
    t = time.gmtime(tehran_now(now))
    y, m, d = gregorian_to_jalali(t.tm_year, t.tm_mon, t.tm_mday)
    return f"{WEEKDAYS[t.tm_wday]} {fa(d)} {JALALI_MONTHS[m - 1]} {fa(y)}"


# ============================== فال روزانه 🔮 ==============================
FALS = {  # نوع بونوس: متن‌های فال
    "coins": ["امروز سکه‌ها تو رو پیدا می‌کنن، نه تو اون‌ها رو! هر کاری سکه‌ی بیشتری داره 💰",
              "ستاره‌ی تاجرها بالای سرته؛ هر ضربه‌ی چکش طلا می‌شه ✨",
              "کیسه‌ی پولت امروز سنگین‌تر از همیشه برمی‌گرده 🤑",
              "بخت با زحمت‌کش‌هاست؛ امروز کار کن و پر برگرد 🔨"],
    "xp": ["امروز ذهنت تیزتر از شمشیره؛ هر تجربه بهتر می‌چسبه 📚",
           "راز قدیمی‌ها بهت پچ‌پچ می‌کنه و یادگیریت سریع‌تر می‌شه 🌠",
           "امروز روز رشد کردنه؛ هر قدمت یه پله بالاتره 🪜",
           "جغد دانا از دور بهت چشمک زد؛ XP امروز با توئه 🦉"],
    "luck": ["شانس امروز لبخند می‌زنه؛ بزن به دل ماجراجویی 🍀",
             "یونجه‌ی چهاربرگ زیر پاته؛ ریسک‌های امروز جواب می‌دن 🌈",
             "امروز تاس‌ها به نفع توئن 🎲",
             "ستاره‌ی بخت از شرق بالا اومده؛ پیروزی نزدیکه ⭐"],
    "loot": ["غنیمت‌ها امروز بزرگ‌ترن؛ کوله‌ات رو خالی بیار 🎒",
             "گنج‌ها از خواب بیدار شدن و دنبال تو می‌گردن 💎",
             "هر غار امروز یه صندوق اضافه‌تر داره 🗝",
             "دست‌های خالی امروز پر برمی‌گردن 🏴‍☠️"],
    "dmg": ["شمشیرت امروز تیزتره؛ غول‌ها بترسن 🗡",
            "رعد و برق توی مشته؛ ضربه‌هات سنگین‌تر می‌خورن ⚡",
            "امروز روز غول‌کشیه! آسیب‌هات بیشتره 🐉",
            "خشم قهرمان‌ها توی رگ‌هاته 🔥"],
}
FAL_PCT = {"coins": 10, "xp": 10, "loot": 10, "dmg": 10, "luck": 5}


def fal_bonus(uid, kind):
    r = db.execute("SELECT fal_day, fal_kind FROM users WHERE id=?", (uid,)).fetchone()
    if not r or r["fal_day"] != tehran_day() or not r["fal_kind"]:
        return 0.0
    return float(FAL_PCT[r["fal_kind"].split(":")[0]]) if r["fal_kind"].split(":")[0] == kind else 0.0


@command("فال", "fal")
async def cmd_fal(update, ctx, args):
    u = get_user(update.effective_user)
    today, again = tehran_day(), False
    if u["fal_day"] == today and u["fal_kind"]:
        kind, idx = u["fal_kind"].split(":")[0], int(u["fal_kind"].split(":")[1])
        again = True
    else:
        kind = random.choice(list(FALS))
        idx = random.randrange(len(FALS[kind]))
        db.execute("UPDATE users SET fal_day=?, fal_kind=?, fal_n=fal_n+1 WHERE id=?", (today, f"{kind}:{idx}", u["id"]))
    pct = FAL_PCT[kind]
    text = (f"🔮 فال امروزِ {u['name']}\n📅 {date_line()}\n━━━━━━━━━━━━━━\n{FALS[kind][idx]}\n\n"
            f"✨ طالع امروز: +{pct}{'٪' if kind != 'luck' else ' امتیاز'} {BONUS_TEXT[kind]} (تا نیمه‌شب)")
    if again:
        text += "\n\n🌙 فال امروزت رو قبلاً گرفتی؛ فردا فال تازه می‌گیری."
    await update.message.reply_text(text)
    if not again:
        await send_event_sticker(ctx, update.effective_chat.id, "fal", 1.0)


# ============================== ماموریت‌های شروع (آموزش) 🧭 ==============================
TUTORIAL = [  # (کلید، ایموجی، عنوان، راهنما، آمار، هدف، جایزه)
    ("t_work", "🔨", "اولین کار", "بنویس «کار»", "work", 1, ("coins", 300)),
    ("t_race", "🧬", "انتخاب نژاد", "بنویس «نژاد» و نژادت رو انتخاب کن", "racepicked", 1, ("coins", 500)),
    ("t_adv", "🧭", "اولین ماجراجویی", "بنویس «ماجراجویی»", "adv", 1, ("coins", 400)),
    ("t_zone", "🗺", "اولین اکتشاف کامل", "یه سفر ماجراجویی رو تا مرحله‌ی نهایی ببر", "zones", 1, ("coins", 800)),
    ("t_daily", "🎁", "جایزه‌ی روزانه", "بنویس «جایزه»", "streak", 1, ("coins", 500)),
    ("t_gear", "🛒", "اولین تجهیزات", "از «فروشگاه» یه وسیله بخر", "gear", 1, ("coins", 600)),
    ("t_guide", "📖", "سر زدن به راهنما", "«راهنمای الدوریا» رو بزن و یه موضوع رو باز کن", "guideseen", 1, ("coins", 300)),
    ("t_bag", "🎒", "کوله‌پشتی قهرمان", "«وضعیت قهرمان» رو بزن و دکمه‌ی کوله‌پشتی رو باز کن", "bagseen", 1, ("coins", 300)),
    ("t_lvl3", "⭐", "لول ۳", "XP جمع کن تا به لول ۳ برسی", "level", 3, ("item", "egg1")),
    ("t_pet", "🐣", "اولین همراه", "«همراه» رو بزن؛ تخم رو جوجه‌کشی کن و بشکن", "hatched", 1, ("coins", 800)),
    ("t_wheel", "🎰", "چرخ شانس", "بنویس «چرخ»", "spins", 1, ("coins", 600)),
    ("t_medal", "🏅", "اولین مدال", "کار کن تا مدال بگیری؛ «مدال‌ها» رو ببین", "medals", 1, ("coins", 500)),
    ("t_lvl5", "🌟", "لول ۵", "به لول ۵ برس؛ بازار و آهنگری باز می‌شن!", "level", 5, ("both", (3000, "potion2"))),
]
TUT_FINAL = (2000, "egg2")


def tut_stats(u):
    st = ach_stats(u)
    uid = u["id"]
    st["gear"] = sum(1 for k in owned(uid) if k in ITEMS and ITEMS[k][1] in SLOTS)
    st["medals"] = len(ach_done(uid))
    st["racepicked"] = 1 if u["race"] in RACES else 0
    st["guideseen"] = u["guide_seen"] & 1
    st["bagseen"] = (u["guide_seen"] >> 1) & 1
    return st


def tut_rows(uid):
    return {r["step"]: r["state"] for r in db.execute("SELECT step, state FROM tutorial WHERE user_id=?", (uid,))}


def tut_prepare(u):
    """بار اول: بازیکن‌های قدیمی (لول ≥ ۸) آموزش رو رد‌شده حساب می‌شن (بدون جایزه‌ی عقب‌افتاده)."""
    rows = tut_rows(u["id"])
    if "_init" not in rows:
        with tx():
            db.execute("INSERT OR IGNORE INTO tutorial(user_id, step, state) VALUES(?, '_init', 2)", (u["id"],))
            if level_of(u["xp"]) >= 8:
                for t in TUTORIAL:
                    db.execute("INSERT OR IGNORE INTO tutorial(user_id, step, state) VALUES(?,?,2)", (u["id"], t[0]))
        rows = tut_rows(u["id"])
    return rows


def tut_label(reward):
    kind, val = reward
    if kind == "coins":
        return f"💰 {val:,}"
    if kind == "item":
        return ITEMS[val][0]
    return f"💰 {val[0]:,} + {ITEMS[val[1]][0]}"


def tut_give(uid, reward):
    kind, val = reward
    if kind == "coins":
        add_coins(uid, val)
        return f"💰 +{val:,}"
    if kind == "item":
        return give_item(uid, val)
    add_coins(uid, val[0])
    return f"💰 +{val[0]:,} " + give_item(uid, val[1])


def tut_view(u, note=""):
    uid = u["id"]
    rows, st = tut_prepare(u), tut_stats(u)
    claimed = sum(1 for t in TUTORIAL if rows.get(t[0]) == 2)
    lines = ([note, ""] if note else []) + [f"🧭 سرآغاز — ماموریت‌های نوآموز ({fa(claimed)} از {fa(len(TUTORIAL))})",
                                           f"{bar(claimed, len(TUTORIAL), 12)}", "━━━━━━━━━━━━━━"]
    claimable = []
    for key, emoji, title, hint, stat, goal, reward in TUTORIAL:
        if rows.get(key) == 2:
            lines.append(f"✅ {emoji} {title}")
        elif st[stat] >= goal:
            lines.append(f"🎁 {emoji} {title} — آماده‌ی دریافت! ({tut_label(reward)})")
            claimable.append(key)
        else:
            lines.append(f"🔒 {emoji} {title} — {hint}\n     جایزه: {tut_label(reward)}")
    if claimed == len(TUTORIAL):
        lines += ["", "🎓 آفرین! همه‌ی ماموریت‌های شروع رو تموم کردی."]
    else:
        lines += ["", f"🏆 با تموم کردن همه: 💰 {TUT_FINAL[0]:,} + {ITEMS[TUT_FINAL[1]][0]} + مدال 🎓"]
    kb = [[Btn(f"🎁 {next(t[2] for t in TUTORIAL if t[0] == k)}", f"tut_claim:{uid}:{k}")] for k in claimable]
    if len(claimable) > 1:
        kb.append([Btn("🎁 دریافت همه", f"tut_claim:{uid}:all")])
    return "\n".join(lines), Markup(kb) if kb else None


def tut_claim(uid, only=None):
    got, bonus = [], ""
    with tx():
        u = user_by_id(uid)
        rows, st = tut_prepare(u), tut_stats(u)
        for key, emoji, title, hint, stat, goal, reward in TUTORIAL:
            if (only and key != only) or rows.get(key) == 2 or st[stat] < goal:
                continue
            db.execute("INSERT OR REPLACE INTO tutorial(user_id, step, state) VALUES(?,?,2)", (uid, key))
            got.append(f"{emoji} {title}: {tut_give(uid, reward)}")
        rows = tut_rows(uid)
        if got and all(rows.get(t[0]) == 2 for t in TUTORIAL) and "_final" not in rows:
            db.execute("INSERT INTO tutorial(user_id, step, state) VALUES(?, '_final', 2)", (uid,))
            add_coins(uid, TUT_FINAL[0])
            bonus = f"\n🎓 جایزه‌ی پایان سرآغاز: 💰 +{TUT_FINAL[0]:,} " + give_item(uid, TUT_FINAL[1])
    return got, bonus


async def tut_announce(ctx, chat_id, uid):
    """وقتی یه ماموریت آموزش تموم می‌شه، یک بار خبر می‌ده (برای بازیکن‌های قدیمی هیچ‌وقت)."""
    u = user_by_id(uid)
    if not has_char(u):
        return
    rows = tut_prepare(u)
    if all(rows.get(t[0]) == 2 for t in TUTORIAL):
        return
    st = tut_stats(u)
    fresh = [t for t in TUTORIAL if rows.get(t[0], 0) == 0 and st[t[4]] >= t[5]]
    if not fresh:
        return
    with tx():
        for t in fresh:
            db.execute("INSERT OR REPLACE INTO tutorial(user_id, step, state) VALUES(?,?,1)", (uid, t[0]))
    await ctx.bot.send_message(chat_id, "🎁 یکی از ماموریت‌های سرآغاز انجام شد!\n" + "\n".join(f"{t[1]} {t[2]}" for t in fresh) +
                               "\n👉 «سرآغاز» رو بزن و جایزه‌ت رو بگیر!")
    await send_event_sticker(ctx, chat_id, "tutorial", 1.0)


@command("سرآغاز", "tutorial", "آموزش", "شروع سریع", "quickstart")
async def cmd_tutorial(update, ctx, args):
    text, kb = tut_view(get_user(update.effective_user))
    await update.message.reply_text(text, reply_markup=kb)


async def cb_tut(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit():
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این دکمه برای تو نیست 😅", show_alert=True)
    got, bonus = tut_claim(uid, None if parts[2] == "all" else parts[2])
    if not got:
        return await q.answer("هنوز این ماموریت تموم نشده یا قبلاً گرفتیش.", show_alert=True)
    await q.answer("🎁 دریافت شد!")
    text, kb = tut_view(user_by_id(uid), "🎉 دریافت شد:\n" + "\n".join(got) + bonus)
    await safe_edit(q, text, kb)
    await send_event_sticker(ctx, q.message.chat_id, "tutorial", 1.0)


# ============================== دعوت دوست + کارت اشتراک‌گذاری 🤝 ==============================
def ref_link(username, uid):
    return f"https://t.me/{username}?start=ref_{uid}"


def share_url(link, text):
    from urllib.parse import quote
    return f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(text, safe='')}"


def register_ref(u, inviter_id):
    """لینک دعوت یه دوست رو برای بازیکنِ تازه‌وارد ثبت می‌کنه (فقط قبل از ساخت شخصیت، فقط یک بار)."""
    if has_char(u) or u["referred_by"] or inviter_id == u["id"]:
        return False
    inviter = user_by_id(inviter_id)
    if not has_char(inviter):
        return False
    return db.execute("UPDATE users SET referred_by=? WHERE id=? AND referred_by=0", (inviter_id, u["id"])).rowcount > 0


def pay_referrals(uid):
    """وقتی دعوت‌شده به لول ۵ برسه، جایزه‌ی دعوت‌کننده رو می‌ده (یک بار)."""
    u = user_by_id(uid)
    if not has_char(u) or not u["referred_by"] or u["ref_paid"] or level_of(u["xp"]) < 5:
        return
    with tx():
        if not db.execute("UPDATE users SET ref_paid=1 WHERE id=? AND ref_paid=0", (uid,)).rowcount:
            return
        inv = user_by_id(u["referred_by"])
        if not inv or inv["refs"] >= REF_MAX:
            return
        db.execute("UPDATE users SET refs=refs+1 WHERE id=?", (inv["id"],))
        add_coins(inv["id"], REF_REWARD)
        add_fame(inv["id"], 10)
        egg = give_item(inv["id"], "egg1")
        notify(inv["id"], f"🎉 دوستت {u['name']} به لول ۵ رسید!\nجایزه‌ی دعوت: 💰 +{REF_REWARD:,} و {egg}\n"
                          f"📊 دعوت‌های موفق: {inv['refs'] + 1}/{REF_MAX}")


def share_card_text(u):
    return (f"⚔️ من {u['name']} هستم؛ {CLASSES[u['cls']][0]} لول {level_of(u['xp'])} توی ربات ماجراجویی!\n"
            "غول می‌کشم، همراه می‌پرورونم و توی فصل‌ها رقابت می‌کنم. بیا با هم بازی کنیم 🔥")


@command("دعوت دوست", "referral", "refer")
async def cmd_refer(update, ctx, args):
    u = get_user(update.effective_user)
    link = ref_link(ctx.bot.username, u["id"])
    pending = db.execute("SELECT COUNT(*) FROM users WHERE referred_by=? AND ref_paid=0 AND gender<>'' AND cls<>''",
                         (u["id"],)).fetchone()[0]
    text = (f"🤝 دعوت دوست\n━━━━━━━━━━━━━━\nلینک اختصاصی تو:\n{link}\n\n"
            f"🎁 دوستت با این لینک شخصیت بسازه: 💰 +{REF_WELCOME:,} و 🥚 تخم هدیه می‌گیره\n"
            f"🏆 وقتی به لول ۵ برسه، تو هم: 💰 +{REF_REWARD:,} و 🥚 تخم می‌گیری\n\n"
            f"📊 دعوت‌های موفق: {u['refs']}/{REF_MAX}   ⏳ در انتظار لول ۵: {pending}")
    kb = Markup([[Btn("📤 فرستادن برای دوستام", url=share_url(link, share_card_text(u)))]])
    await update.message.reply_text(text, reply_markup=kb, disable_web_page_preview=True)


# ============================== صندوق گنج تصادفی 🎁 ==============================
_chest_tick = {}
CHEST_NAMES = {1: "📦 صندوق چوبی", 2: "🎁 صندوق نقره‌ای", 3: "💎 صندوق طلایی"}


def chest_reward(uid, lvl, tier):
    scale = 1 + lvl * 0.05
    if tier == 1:
        coins, extra = int(random.randint(150, 400) * scale), ""
    elif tier == 2:
        coins, extra = int(random.randint(450, 1200) * scale), give_item(uid, random.choice(["potion2", "lock2", "egg1"]))
    else:
        coins, extra = int(3000 * scale), give_item(uid, "egg2")
    add_coins(uid, coins)
    return f"💰 +{coins:,} سکه" + (f" و {extra}" if extra else "")


def claim_chest(uid, cid, chat_id):
    with tx():
        row = db.execute("SELECT * FROM chests WHERE id=? AND chat_id=?", (cid, chat_id)).fetchone()
        if not row:
            return None, "این صندوق دیگه وجود نداره."
        if row["claimed_by"]:
            return None, "یکی زودتر از تو بازش کرد! 😅"
        if time.time() - row["ts"] > CHEST_TTL:
            return None, "⌛ این صندوق قفل شد (مهلتش تموم شد)."
        u = user_by_id(uid)
        if not has_char(u):
            return None, "اول توی پیوی ربات شخصیت بساز 🎭"
        if level_of(u["xp"]) < 2 and not is_admin(uid):
            return None, "از لول ۲ می‌تونی صندوق باز کنی."
        today = tehran_day()
        n = u["chest_n"] if u["chest_day"] == today else 0
        if n >= CHEST_DAILY_MAX:
            return None, f"امروز {CHEST_DAILY_MAX} صندوق باز کردی؛ بقیه رو به دیگران بسپار 😉"
        if not db.execute("UPDATE chests SET claimed_by=?, claimed_ts=? WHERE id=? AND claimed_by=0",
                          (uid, time.time(), cid)).rowcount:
            return None, "یکی زودتر از تو بازش کرد! 😅"
        db.execute("UPDATE users SET chest_day=?, chest_n=? WHERE id=?", (today, n + 1, uid))
        text = chest_reward(uid, level_of(u["xp"]), row["tier"])
    return {"tier": row["tier"], "name": u["name"], "text": text}, ""


async def chest_tick(ctx, chat_id):
    """گاهی یه صندوق گنج وسط گروه ظاهر می‌شه؛ اولین نفری که باز کنه برنده‌ست (خطاها بی‌صدا)."""
    try:
        mono, now = time.monotonic(), time.time()
        last = _chest_tick.get(chat_id)
        if last is not None and mono - last < 30:
            return
        if len(_chest_tick) > 20000:
            _chest_tick.clear()
        _chest_tick[chat_id] = mono
        c = db.execute("SELECT chest_next FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
        if not c:
            return
        if c["chest_next"] == 0:   # اولین بار: چند دقیقه‌ی دیگه
            db.execute("UPDATE chats SET chest_next=? WHERE chat_id=?", (now + random.randint(600, 1800), chat_id))
            return
        if c["chest_next"] > now:
            return
        active = db.execute("SELECT COUNT(*) FROM chat_players WHERE chat_id=? AND ts>=?", (chat_id, now - 3 * 3600)).fetchone()[0]
        if active < CHEST_MIN_PLAYERS:
            return
        tier = random.choices([1, 2, 3], [70, 25, 5])[0]
        cid = db.execute("INSERT INTO chests(chat_id, ts, tier) VALUES(?,?,?)", (chat_id, now, tier)).lastrowid
        try:
            await send_event_sticker(ctx, chat_id, "chest", 1.0)
            await ctx.bot.send_message(
                chat_id, f"🎁✨ یه صندوق گنج پیدا شد!\n{CHEST_NAMES[tier]} — اولین نفری که بازش کنه برنده‌ست!\n"
                         f"⏳ {CHEST_TTL // 60} دقیقه مهلت داری. سریع باش! 🏃",
                reply_markup=Markup([[Btn("🗝 باز کردن صندوق", f"chest_open:{cid}")]]))
        except Exception:
            with tx():
                db.execute("DELETE FROM chests WHERE id=? AND claimed_by=0", (cid,))
                db.execute("UPDATE chats SET chest_next=? WHERE chat_id=?", (time.time() + 60, chat_id))
            raise
        db.execute("UPDATE chats SET chest_next=? WHERE chat_id=?", (now + random.randint(*CHEST_GAP), chat_id))
    except Exception as e:
        logging.warning("chest_tick: %s", e)


async def cb_chest(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 2 or not parts[1].isdigit():
        return await q.answer()
    u = get_user(q.from_user)
    res, err = claim_chest(u["id"], int(parts[1]), q.message.chat_id)
    if not res:
        await q.answer(err, show_alert=True)
        if "قفل شد" in err:
            await safe_edit(q, "🔒 این صندوق گنج بدون برنده موند... دفعه‌ی بعد سریع‌تر باشید!")
        return
    await q.answer("🎉 صندوق مال تو شد!")
    await safe_edit(q, f"🎉 {res['name']} صندوق رو باز کرد!\n{CHEST_NAMES[res['tier']]}\n🏆 برنده‌ی صندوق: {res['text']}")
    await send_event_sticker(ctx, q.message.chat_id, "chest", 1.0)


# ============================== گزارش روزانه‌ی گروه 🌅 ==============================
TIPS = [
    "با «آهنگری» تجهیزاتت رو تا +۱۰ تقویت کن؛ شکست هیچ‌وقت وسیله رو خراب نمی‌کنه ⚒",
    "همراهت رو هر روز غذا بده؛ گرسنه که بشه توانایی‌ش خاموش می‌شه 🍖",
    "ماموریت ۸ ساعته‌ی همراه رو شبانه بفرست؛ صبح با سکه و شاید تخم برمی‌گرده 🧭",
    "غول جهانی ۵ نفر اول رو با 🐲 تخم افسانه‌ای جایزه می‌ده 🌍",
    "جمعه‌ها (به وقت ایران) XP و سکه‌ی کار ۱٫۵ برابره 🌟",
    "با «جاده» پله‌پله جایزه‌ی فصل رو بگیر 🛣",
    "وسایل ویژه‌ی کلاس تو توی «فروشگاه» منتظرن؛ هر کلاس سلاح مخصوص خودش رو داره 🛒",
    "توی «بازار» وسایل اضافه‌ت رو به بازیکن‌های دیگه بفروش 🏪",
    "هر دوستی که با «دعوت دوست» بیاد، برات سکه و تخم داره 🤝",
    "«فال» روزانه یه بونوس ۲۴ ساعته بهت می‌ده 🔮",
    "گاهی صندوق گنج وسط گروه ظاهر می‌شه؛ اولین نفر باش! 🎁",
    "با «ازدواج» (از لول ۸) ۵٪ سکه‌ی کار بیشتر می‌گیری 💍",
    "«چرخ» هر ۲۰ ساعت یه بار رایگانه 🎰",
    "مدال‌ها جایزه‌ی سکه دارن؛ «مدال‌ها» رو ببین ببین به کدوم نزدیکی 🏅",
    "قبل از دوئل زره و سلاحت رو چک کن؛ قدرت رزمی توی «وضعیت قهرمان» هست ⚔️",
    "«سرداب» (از لول ۹) چالش مرحله‌ایه؛ معجون بزرگ جونت رو نجات می‌ده 🧪",
    "آیتم‌های 🟧 افسانه‌ای از رویدادها و جایزه‌های ویژه به‌دست میان",
    "توی «تالار افتخار» ببین بهترین‌های سرزمین کی‌ان 🏛",
    "هر چند روز یه غول جهانی میاد؛ گروهت رو بالا ببر! 🌍",
    "«سرآغاز» رو بزن؛ ماموریت‌های نوآموز جایزه‌ی خوبی دارن 🧭",
]


def digest_text(chat_id):
    now = time.time()
    lines = ["🌅 گزارش روزانه‌ی سرزمین ماجراجویی", f"📅 {date_line(now)}", "━━━━━━━━━━━━━━"]
    mult, label = event_mult(now)
    if mult > 1:
        lines.append(f"{label}: XP و سکه‌ی کار ×{mult:g} فعاله! 🔥")
    s = season_now()
    th = season_theme(s["no"])
    lines.append(f"🌟 فصل {fa(s['no'])} ({th[0]} {th[1]}) — {fmt_days(s['end'] - now)} مونده")
    top = db.execute("SELECT p.pts, u.name FROM season_points p JOIN users u ON u.id=p.user_id "
                     "WHERE p.season=? AND p.pts>0 ORDER BY p.pts DESC LIMIT 1", (s["no"],)).fetchone()
    if top:
        lines.append(f"   🥇 {top['name']} با {top['pts']:,} امتیاز جلوئه")
    b = db.execute("SELECT * FROM bosses WHERE chat_id=?", (chat_id,)).fetchone()
    if b and b["expires"] > now:
        lines.append(f"🐉 {b['emoji']} {b['name']} توی این گروهه! ({b['hp']:,}/{b['max_hp']:,}) — «حمله»")
    wb = world_active()
    if wb:
        lines.append(f"🌍 غول جهانی {wb['emoji']} {wb['name']}: {max(1, int(100 * wb['hp'] / wb['max_hp']))}٪ جان مونده "
                     f"({fmt_days(wb['t_end'] - now)}) — «حمله جهانی»")
    c = db.execute("SELECT score FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
    if c and c["score"] > 0:
        rank = db.execute("SELECT COUNT(*)+1 FROM chats WHERE score>?", (c["score"],)).fetchone()[0]
        total = db.execute("SELECT COUNT(*) FROM chats WHERE score>0").fetchone()[0]
        lines.append(f"🏘 رتبه‌ی گروه شما: {fa(rank)} از {fa(total)} ({c['score']:,} امتیاز)")
    lines += ["", f"💡 نکته‌ی امروز: {TIPS[tehran_day(now) % len(TIPS)]}", "",
              "🎁 «جایزه» • 🎰 «چرخ» • 🔮 «فال» رو یادت نره!"]
    return "\n".join(lines)


_digest_tick = {}


async def digest_tick(ctx, chat_id):
    """اولین پیام هر روز (به وقت ایران) توی گروه، گزارش روزانه می‌فرسته (خطاها بی‌صدا)."""
    try:
        mono, now = time.monotonic(), time.time()
        last = _digest_tick.get(chat_id)
        if last is not None and mono - last < 60:
            return
        if len(_digest_tick) > 20000:
            _digest_tick.clear()
        _digest_tick[chat_id] = mono
        c = db.execute("SELECT digest_day, digest_off, added FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
        today = tehran_day(now)
        if not c or c["digest_off"] or c["digest_day"] >= today:
            return
        if now - c["added"] < 6 * 3600:   # گروهِ تازه‌اضافه‌شده؛ اول خوش‌آمدگویی
            db.execute("UPDATE chats SET digest_day=? WHERE chat_id=?", (today, chat_id))
            return
        await ctx.bot.send_message(chat_id, digest_text(chat_id))
        db.execute("UPDATE chats SET digest_day=? WHERE chat_id=?", (today, chat_id))
    except Exception as e:
        logging.warning("digest_tick: %s", e)


async def is_chat_admin(ctx, chat_id, uid):
    if is_admin(uid):
        return True
    try:
        m = await ctx.bot.get_chat_member(chat_id, uid)
        return m.status in ("creator", "administrator")
    except Exception:
        return False


@command("گزارش روزانه", "digest", args=True)
async def cmd_digest(update, ctx, args):
    here = update.effective_chat.id
    c = db.execute("SELECT digest_off FROM chats WHERE chat_id=?", (here,)).fetchone()
    on = bool(c) and not c["digest_off"]
    if args and args[0] in ("خاموش", "روشن", "off", "on"):
        if not await is_chat_admin(ctx, here, update.effective_user.id):
            return await update.message.reply_text("فقط ادمین‌های گروه می‌تونن گزارش روزانه رو روشن یا خاموش کنن.")
        want_on = args[0] in ("روشن", "on")
        db.execute("UPDATE chats SET digest_off=? WHERE chat_id=?", (0 if want_on else 1, here))
        return await update.message.reply_text("🌅 گزارش روزانه روشن شد." if want_on else "🌙 گزارش روزانه خاموش شد.")
    await update.message.reply_text(
        f"🌅 گزارش روزانه الان {'روشنه' if on else 'خاموشه'}.\nادمین‌ها با «گزارش روزانه خاموش» یا «گزارش روزانه روشن» تغییرش می‌دن.\n\n"
        + digest_text(here))


# ============================== تالار افتخار 🏛 ==============================
@command("تالار افتخار", "halloffame", "hof")
async def cmd_hof(update, ctx, args):
    here = update.effective_chat.id
    q = lambda sql, *a: db.execute(sql, a).fetchone()
    lines = ["🏛 تالار افتخار سرزمین ماجراجویی", "━━━━━━━━━━━━━━"]
    r = q("SELECT name, xp FROM users WHERE gender<>'' AND cls<>'' ORDER BY xp DESC LIMIT 1")
    if r:
        lines.append(f"👑 بالاترین لول: {r['name']} — لول {level_of(r['xp'])}")
    r = q("SELECT u.name, u.coins + COALESCE(b.amount, 0) AS w FROM users u LEFT JOIN bank b ON b.user_id=u.id "
          "WHERE u.gender<>'' AND u.cls<>'' ORDER BY w DESC LIMIT 1")
    if r:
        lines.append(f"💰 ثروتمندترین: {r['name']} — {r['w']:,} سکه")
    r = q("SELECT name, duel_wins FROM users WHERE duel_wins>0 ORDER BY duel_wins DESC LIMIT 1")
    if r:
        lines.append(f"⚔️ شکست‌ناپذیر دوئل: {r['name']} — {r['duel_wins']} برد")
    r = q("SELECT name, boss_kills FROM users WHERE boss_kills>0 ORDER BY boss_kills DESC LIMIT 1")
    if r:
        lines.append(f"🐉 غول‌کش برتر: {r['name']} — {r['boss_kills']} غول")
    r = q("SELECT u.name, SUM(d.dmg) AS t FROM world_damage d JOIN users u ON u.id=d.user_id GROUP BY d.user_id ORDER BY t DESC LIMIT 1")
    if r:
        lines.append(f"🌍 قهرمان غول جهانی: {r['name']} — {r['t']:,} آسیب")
    r = q("SELECT p.species, p.name AS pn, p.xp, u.name FROM pets p JOIN users u ON u.id=p.user_id ORDER BY p.xp DESC LIMIT 1")
    if r:
        lines.append(f"🐾 قوی‌ترین همراه: {SPECIES[r['species']][0]} {r['pn']} (لول {pet_level(r['xp'])}) — {r['name']}")
    r = q("SELECT u.name, COUNT(*) AS n FROM achievements a JOIN users u ON u.id=a.user_id GROUP BY a.user_id ORDER BY n DESC LIMIT 1")
    if r:
        lines.append(f"🏅 مدال‌دارترین: {r['name']} — {r['n']} مدال")
    r = q("SELECT name, invites + refs AS n FROM users WHERE invites + refs>0 ORDER BY n DESC LIMIT 1")
    if r:
        lines.append(f"📣 بهترین سفیر: {r['name']} — {r['n']} دعوت")
    r = q("SELECT name, place, season FROM season_results WHERE place=1 ORDER BY season DESC LIMIT 1")
    if r:
        th = season_theme(r["season"])
        lines.append(f"🌟 قهرمان فصل {r['season']} ({th[1]}): {r['name']}")
    r = q("SELECT chat_id, score FROM chats WHERE score>0 ORDER BY score DESC LIMIT 1")
    if r:
        lines.append(f"🏘 برترین گروه: {chat_label(r['chat_id'], here)} — {r['score']:,} امتیاز")
    if len(lines) == 2:
        lines.append("هنوز رکوردی ثبت نشده؛ اولین قهرمان باش! 🏆")
    lines += ["", "📍 اسم تو هم می‌تونه این‌جا بیاد؛ «برترین» و «برترین فصل» رو ببین!"]
    await update.message.reply_text("\n".join(lines))


# ============================== تنظیم خودکار ظاهر ربات (برای جذب از دور) ==============================
PROFILE_COMMANDS = [
    ("start", "شروع و ساخت شخصیت 🎭"), ("tutorial", "ماموریت‌های شروع و جایزه‌ها 🧭"),
    ("help", "راهنمای کامل بازی 📖"), ("status", "وضعیت قهرمان (دو صفحه) 📜"), ("guide", "راهنمای الدوریا 📖"),
    ("race", "نژاد قهرمان 🧬"), ("herocode", "کد قهرمان 🆔"), ("explore", "اکتشاف و مأموریت‌ها 🧭"),
    ("fame", "برترین‌های شهرت 🌠"), ("arena", "آرنای هفتگی 🏟"), ("guildwar", "جنگ انجمن‌ها 🏰"),
    ("guild", "اطلاعات انجمن 🏰"), ("guilds", "فهرست انجمن‌ها 🏆"),
    ("guildminlevel", "تنظیم حداقل لول انجمن"), ("guildinvite", "دعوت عضو به انجمن"),
    ("guildinvites", "دعوت‌های دریافتی انجمن"), ("acceptguildinvite", "پذیرش دعوت انجمن"),
    ("rejectguildinvite", "رد دعوت انجمن"), ("guildrename", "تغییر نام انجمن"),
    ("guilddesc", "تنظیم معرفی انجمن"), ("guilddeputy", "تعیین معاون انجمن"),
    ("guildkick", "اخراج عضو انجمن"), ("guildtransfer", "انتقال رهبری انجمن"),
    ("rebirth", "تولد دوباره ✨"), ("vitrine", "ویترین 🛍"), ("skill", "مهارت کلاس ⚡"),
    ("remind", "یادآوری 🔔"), ("event", "رویدادها 🎪"),
    ("profilecard", "کارت تصویری قهرمان 🖼"), ("achievements", "تالار مدال‌ها و افتخارات 🏅"),
    ("work", "کار کن و سکه بگیر 🔨"), ("adventure", "ماجراجویی و غنیمت 🗺"),
    ("daily", "جایزه‌ی روزانه 🎁"), ("wheel", "چرخ شانس 🎰"), ("fal", "فال امروز 🔮"),
    ("pet", "همراه تو 🐾"), ("eggs", "تخم و جوجه‌کشی 🥚"),
    ("boss", "غول گروه 🐉"), ("attack", "حمله به غول ⚔️"),
    ("worldboss", "غول جهانی 🌍"), ("worldhit", "حمله به غول جهانی 💥"),
    ("shop", "فروشگاه 🛒"), ("inventory", "کوله‌پشتی 🎒"), ("market", "بازار بازیکن‌ها 🏪"), ("forge", "آهنگری ⚒"),
    ("season", "فصل و رتبه‌ی تو 🌟"), ("road", "جاده‌ی فصل 🛣"),
    ("top", "برترین‌ها 🏆"), ("topgroups", "برترین گروه‌ها 🏘"), ("hof", "تالار افتخار 🏛"),
    ("referral", "دعوت دوست و جایزه 🤝"), ("invite", "افزودن ربات به گروه ➕"),
]


def build_profile_commands():
    return [(n, d) for n, d in PROFILE_COMMANDS if REGISTRY.get(_key(n))]


def profile_description():
    text = ("⚔️ سرزمین ماجراجویی!\n"
            "شخصیتت رو بساز، کار کن، غول بکش، همراه بپرور، ازدواج کن و توی فصل‌های ماهانه قهرمان شو.\n\n"
            "🐉 غول جهانی • 🏪 بازار • ⚒ آهنگری • 🐾 همراه • 🎰 چرخ شانس • 🎁 صندوق گنج\n\n"
            "👇 START رو بزن و «سرآغاز» رو بخون تا ماموریت‌های شروع و جایزه‌هاش رو بگیری.\n"
            "ربات رو به گروهت اضافه کن تا همه با هم بازی کنید!")
    ch = os.getenv("BOT_CHANNEL", "").strip()
    return text + (f"\n📣 کانال: {ch}" if ch else "")


def profile_short_description():
    return "بازی ماجراجویی گروهی: غول جهانی، همراه، بازار، فصل‌ها و کلی هیجان 🔥"


async def setup_bot_profile(bot):
    """توضیحات، «درباره» و منوی دستورهای ربات رو (موقع روشن شدن) تنظیم می‌کنه. هر خطایی بی‌صدا رد می‌شه."""
    if os.getenv("AUTO_PROFILE", "1") == "0":
        return
    from telegram import BotCommand
    for name, call in (
        ("commands", lambda: bot.set_my_commands([BotCommand(n, d) for n, d in build_profile_commands()])),
        ("description", lambda: bot.set_my_description(profile_description())),
        ("short_description", lambda: bot.set_my_short_description(profile_short_description())),
    ):
        try:
            await call()
        except Exception as e:
            logging.info("تنظیم %s ربات ناموفق بود: %s", name, e)


async def _backup_job(context):
    await asyncio.to_thread(backup_db)
    await send_backup(context.bot)


async def _weekly_job(context):
    weekly_tick()


async def _post_stop(app):
    """موقع خاموش‌شدن مرتب (مثلاً ری‌استارت هاست) آخرین وضعیت بازی رو هم می‌فرسته."""
    await asyncio.to_thread(backup_db)
    await send_backup(app.bot, reason="قبل از خاموشی")


async def _post_init(app):
    await setup_bot_profile(app.bot)
    if _RESTORED_AT_BOOT and backup_chat_id():
        try:
            await app.bot.send_message(backup_chat_id(), f"♻️ ربات ری‌استارت شد و دیتابیس از بکاپ «{_RESTORED_AT_BOOT[0]}» "
                                                         f"بازیابی شد ({_RESTORED_AT_BOOT[1]} قهرمان).")
        except Exception:
            logging.debug("restore notice failed", exc_info=True)
    if app.job_queue is not None:
        app.job_queue.run_repeating(_backup_job, interval=BACKUP_INTERVAL_MIN * 60, first=90,
                                   name="database_backup")
        app.job_queue.run_repeating(remind_job, interval=120, first=150, name="reminders")
        app.job_queue.run_repeating(event_announce_job, interval=600, first=60, name="event_announce")
        app.job_queue.run_repeating(_weekly_job, interval=300, first=30, name="weekly_tick")
    else:
        logging.warning("JobQueue unavailable; only startup database backup is enabled. "
                        "Install python-telegram-bot[job-queue] for periodic backups.")


# ============================== بکاپ تلگرامی (ارسال، دستور، بازیابی دستی) ==============================
try:
    BACKUP_INTERVAL_MIN = max(10, int(os.getenv("BACKUP_INTERVAL_MIN", "60") or 60))
except (TypeError, ValueError):
    BACKUP_INTERVAL_MIN = 60
    logging.warning("BACKUP_INTERVAL_MIN نامعتبر است؛ مقدار پیش‌فرض ۶۰ دقیقه استفاده شد.")
_last_backup_hash = None


def make_backup_blob():
    """بکاپ سازگار با WAL، فشرده‌شده. خروجی: (bytes فشرده، sha1 فایل خام، تعداد قهرمان)."""
    import gzip
    import hashlib
    tmp = f"{DB_PATH}.send.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp"
    _snapshot(tmp)
    try:
        ok, n = validate_db_file(tmp)
        if not ok:
            raise RuntimeError("backup integrity check failed")
        with open(tmp, "rb") as fh:
            raw = fh.read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return gzip.compress(raw, mtime=0), hashlib.sha1(raw).hexdigest(), n


async def send_backup(bot, force=False, reason="خودکار"):
    """بکاپ فشرده رو برای ادمین می‌فرسته و پین می‌کنه. دیتابیس خالی هیچ‌وقت بکاپ پین‌شده رو خراب نمی‌کنه."""
    global _last_backup_hash
    chat = backup_chat_id()
    if not chat:
        logging.warning("بکاپ تلگرامی: ADMIN_IDS یا BACKUP_CHAT_ID تنظیم نشده.")
        return False
    try:
        blob, digest, n = await asyncio.to_thread(make_backup_blob)
        if n < 1:
            return False
        if digest == _last_backup_hash and not force:
            return True
        name = f"{BACKUP_PREFIX}{time.strftime('%Y%m%d_%H%M', time.gmtime())}.db.gz"
        msg = await bot.send_document(chat, document=blob, filename=name,
                                      caption=f"💾 بکاپ دیتابیس ({reason})\n👥 {n} قهرمان • {len(blob) // 1024} KB\n"
                                              "این پیام پین می‌شه؛ ربات بعد از ری‌استارت ازش خودکار بازیابی می‌کنه.")
        # فقط بکاپ جدید را پین کن؛ unpin_all_chat_messages پیام‌های مهم دیگر
        # چت پشتیبان را هم از حالت پین خارج می‌کند.
        try:
            await bot.pin_chat_message(chat, msg.message_id, disable_notification=True)
        except Exception as e:
            logging.warning("پین‌کردن بکاپ ناموفق بود (بازیابی خودکار کار نمی‌کنه): %s", e)
            return False
        _last_backup_hash = digest
        return True
    except Exception:
        logging.exception("ارسال بکاپ تلگرامی ناموفق بود")
        return False


@command("بکاپ", "backup", admin=True)
async def cmd_backup(update, ctx, args):
    await asyncio.to_thread(backup_db)
    ok = await send_backup(ctx.bot, force=True, reason="دستی")
    if not ok:
        return await update.message.reply_text("⚠️ ارسال بکاپ ناموفق بود. توی PV ربات یه‌بار /start بزن و لاگ رو چک کن.")
    if update.effective_chat.id != backup_chat_id():
        await update.message.reply_text("✅ بکاپ به چت ادمین فرستاده و پین شد.")


async def restore_handler(update, ctx):
    """ادمین فایل بکاپ (.db یا .db.gz) رو با کپشن «بازیابی» می‌فرسته؛ دیتابیس جایگزین و ربات ری‌استارت می‌شه."""
    global db
    msg, user = update.message, update.effective_user
    if not msg or not msg.document or not user or not is_admin(user.id):
        return
    if not any(w in (msg.caption or "") for w in ("بازیابی", "restore", "Restore")):
        return
    tmp = DB_PATH + ".upload.tmp"
    previous = DB_PATH + ".before_restore.bak"
    closed = False
    try:
        f = await ctx.bot.get_file(msg.document.file_id)
        await f.download_to_drive(tmp)
        with open(tmp, "rb") as fh:
            raw = unpack_backup(fh.read())
        with open(tmp, "wb") as fh:
            fh.write(raw)
        ok, n = validate_db_file(tmp)
        if not ok or n < 1:
            return await msg.reply_text("❌ فایل معتبر نیست (سالم نبود یا قهرمانی توش نیست). هیچ تغییری اعمال نشد.")
        if not await asyncio.to_thread(backup_db):
            raise RuntimeError("ساخت بکاپ قبل از بازیابی ناموفق بود؛ دیتابیس فعلی دست‌نخورده ماند.")
        backup_ok, _backup_players = validate_db_file(DB_PATH + ".bak")
        if not backup_ok:
            raise RuntimeError("بکاپ دیتابیس فعلی معتبر نیست؛ بازیابی متوقف شد.")
        db.close()
        closed = True
        for suffix in ("-wal", "-shm"):
            try:
                os.remove(DB_PATH + suffix)
            except FileNotFoundError:
                pass
        if os.path.exists(DB_PATH):
            os.replace(DB_PATH, previous)
        os.replace(tmp, DB_PATH)
        try:
            await msg.reply_text(f"✅ دیتابیس بازیابی شد ({n} قهرمان). ربات در حال راه‌اندازی مجدد است...")
        except Exception:
            logging.exception("restore success message could not be sent")
        import sys
        os.execv(sys.executable, [sys.executable] + sys.argv)
    except Exception:
        logging.exception("restore failed")
        if closed:
            try:
                if not os.path.exists(DB_PATH) and os.path.exists(previous):
                    os.replace(previous, DB_PATH)
                db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA busy_timeout=5000")
            except Exception:
                logging.exception("could not reopen database after restore failure")
        try:
            await msg.reply_text("❌ بازیابی یا راه‌اندازی مجدد ناموفق بود؛ دیتابیس فعال دوباره باز شد و لاگ را بررسی کن.")
        except Exception:
            logging.exception("restore failure message could not be sent")
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


# ============================== مدال‌ها 🏅 ==============================
ACHS = [  # (کلید، ایموجی، اسم، توضیح، آمار، هدف، جایزه‌ی سکه)
    ("work1", "🔨", "تازه‌کار", "۱۰ بار کار کن", "work", 10, 300),
    ("work2", "⚒", "کارگر زحمتکش", "۱۰۰ بار کار کن", "work", 100, 1500),
    ("work3", "🏭", "ارباب کار", "۵۰۰ بار کار کن", "work", 500, 6000),
    ("adv1", "🧭", "مسافر", "۱۰ ماجراجویی انجام بده", "adv", 10, 400),
    ("adv2", "🗺", "ماجراجوی واقعی", "۵۰ ماجراجویی انجام بده", "adv", 50, 2000),
    ("adv3", "🏴‍☠️", "افسانه‌ی ماجراجویی", "۲۰۰ ماجراجویی انجام بده", "adv", 200, 8000),
    ("duel1", "⚔️", "اولین پیروزی", "یه دوئل ببر", "duel", 1, 200),
    ("duel2", "🥊", "جنگجوی میدان", "۱۰ دوئل ببر", "duel", 10, 1500),
    ("duel3", "🏆", "قهرمان دوئل", "۵۰ دوئل ببر", "duel", 50, 8000),
    ("boss1", "🐉", "غول‌کش", "توی کشتن یه غول شرکت کن", "boss", 1, 500),
    ("boss2", "🐲", "شکارچی غول", "توی کشتن ۵ غول شرکت کن", "boss", 5, 3000),
    ("boss3", "👑", "پادشاه غول‌ها", "توی کشتن ۲۰ غول شرکت کن", "boss", 20, 12000),
    ("inv1", "📣", "سفیر", "یه گروه جدید دعوت کن", "invites", 1, 500),
    ("inv2", "🌍", "سفیر بزرگ", "۵ گروه جدید دعوت کن", "invites", 5, 3000),
    ("lvl1", "⭐", "ستاره‌ی نوظهور", "به لول ۵ برس", "level", 5, 500),
    ("lvl2", "🌟", "قهرمان", "به لول ۱۰ برس", "level", 10, 2000),
    ("lvl3", "💫", "اسطوره", "به لول ۲۰ برس", "level", 20, 8000),
    ("lvl4", "🌌", "جاودانه", f"به لول {LEVEL_CAP} برس", "level", LEVEL_CAP, 25000),
    ("rich1", "💰", "ثروتمند", "۱۰ هزار سکه جمع کن (کیف + بانک)", "wealth", 10000, 500),
    ("rich2", "🤑", "میلیونر محلی", "۱۰۰ هزار سکه جمع کن", "wealth", 100000, 3000),
    ("rich3", "💎", "قارون", "۱ میلیون سکه جمع کن", "wealth", 1000000, 20000),
    ("streak1", "🔥", "وفادار", "۷ روز پشت‌سرهم جایزه‌ی روزانه بگیر", "streak", 7, 700),
    ("streak2", "🌋", "فداکار", "۳۰ روز پشت‌سرهم جایزه‌ی روزانه بگیر", "streak", 30, 5000),
    ("love", "💍", "دل‌داده", "ازدواج کن", "married", 1, 1000),
    ("guild", "🏰", "هم‌پیمان", "عضو یه انجمن بشو", "guild", 1, 500),
    ("coll1", "🎒", "جمع‌کننده", "۵ وسیله‌ی مختلف داشته باش", "items", 5, 800),
    ("coll2", "🧰", "گنج‌دار", "۱۵ وسیله‌ی مختلف داشته باش", "items", 15, 4000),
    ("legend", "🟧", "صاحب افسانه", "یه وسیله‌ی افسانه‌ای 🟧 داشته باش", "legend", 1, 3000),
    ("spin1", "🎡", "بخت‌آزما", "۱۰ بار چرخ شانس بچرخون", "spins", 10, 800),
    ("spin2", "🎰", "قمارباز", "۵۰ بار چرخ شانس بچرخون", "spins", 50, 4000),
    ("forge1", "⚒", "آهنگر ماهر", "یه وسیله رو به +۵ برسون", "maxplus", 5, 2000),
    ("forge2", "🔥", "استاد آهنگر", "یه وسیله رو به +۱۰ برسون", "maxplus", 10, 10000),
    ("trade1", "🏷", "فروشنده", "یه وسیله توی بازار بفروش", "sales", 1, 500),
    ("trade2", "🏪", "بازرگان", "۲۰ وسیله توی بازار بفروش", "sales", 20, 5000),
    ("champ", "🏆", "قهرمان فصل", "توی سه نفر برتر یه فصل بشو", "champ", 1, 10000),
    ("road", "🛣", "مسافر جاده", "همه‌ی ۱۰ پله‌ی جاده‌ی یه فصل رو بگیر", "roadfull", 1, 3000),
    ("pet1", "🥚", "جوجه‌کش", "اولین تخمت رو بشکن", "hatched", 1, 500),
    ("pet2", "🐾", "مربی", "۵ تخم بشکن", "hatched", 5, 3000),
    ("pet3", "⭐", "دوست حیوانات", "یه همراه رو به لول ۱۰ برسون", "petlvl", 10, 2000),
    ("pet4", "👑", "اسطوره‌ی همراه", "یه همراه رو به لول ۳۰ برسون", "petlvl", 30, 15000),
    ("pet5", "🟧", "افسانه‌ی زنده", "یه همراه افسانه‌ای 🟧 داشته باش", "legendpet", 1, 5000),
    ("trip1", "🧭", "کاشف", "۱۰ ماموریت همراه رو کامل کن", "trips", 10, 1500),
    ("trip2", "🗺", "کاشف بزرگ", "۵۰ ماموریت همراه رو کامل کن", "trips", 50, 6000),
    ("wb1", "🌍", "سرباز جهان", "۵ ضربه به غول جهانی بزن", "worldhits", 5, 1000),
    ("wb2", "🌠", "فاتح جهان", "توی شکست یه غول جهانی شرکت کن", "world_wins", 1, 8000),
    ("wb3", "🏆", "قهرمان جهان", "توی شکست ۳ غول جهانی شرکت کن", "world_wins", 3, 20000),
    ("chest1", "🎁", "گنج‌یاب", "یه صندوق گنج باز کن", "chests", 1, 500),
    ("chest2", "💎", "شکارچی گنج", "۲۰ صندوق گنج باز کن", "chests", 20, 4000),
    ("friend1", "🤝", "دوست‌ساز", "یه دوست با لینک تو بیاد و به لول ۵ برسه", "refs", 1, 1000),
    ("friend2", "🫂", "رهبر جمع", "۵ دوست جذب کن", "refs", 5, 5000),
    ("friend3", "🌐", "اسطوره‌ی جذب", "۱۵ دوست جذب کن", "refs", 15, 15000),
    ("tut", "🎓", "فارغ‌التحصیل", "همه‌ی ماموریت‌های شروع رو بگیر", "tutdone", 1, 2000),
    ("fal1", "🔮", "فال‌بین", "۷ بار فال بگیر", "fals", 7, 800),
    ("fal2", "🧿", "طالع‌بین", "۳۰ بار فال بگیر", "fals", 30, 4000),
]


ACHS += [
    ("rb1", "✨", "متولد دوباره", "اولین تولد دوباره رو تجربه کن", "prestige", 1, 5000),
    ("rb3", "🌠", "سه‌ستاره", "به ۳ ستاره‌ی تولد دوباره برس", "prestige", 3, 15000),
    ("rb10", "🌌", "جاودانه‌ی الدوریا", "به ۱۰ ستاره‌ی تولد دوباره برس", "prestige", 10, 60000),
    ("adv_z3", "🌲", "کاشف مناطق", "سه منطقه‌ی ماجراجویی رو کامل کن", "zones", 3, 1500),
    ("adv_z6", "🗺", "فاتح نقشه", "هر ۶ منطقه‌ی ماجراجویی رو کامل کن", "zones", 6, 10000),
    ("advb1", "🐉", "شکارچی باس منطقه", "باس یه منطقه رو شکست بده", "advboss", 1, 1500),
    ("advb2", "👑", "سلطان باس‌ها", "۱۰ باس منطقه‌ای رو شکست بده", "advboss", 10, 8000),
    ("advr1", "🟦", "یابنده‌ی کمیاب", "یه آیتم Rare پیدا کن", "lootbest", 3, 1000),
    ("advr2", "🟪", "شکارچی حماسی", "یه آیتم Epic پیدا کن", "lootbest", 4, 4000),
    ("advr3", "🟧", "چشم‌روشن افسانه‌ای", "یه آیتم Legendary پیدا کن", "lootbest", 5, 15000),
    ("advc1", "🎁", "گنج‌گیر ماجراجو", "۲۵ صندوق توی ماجراجویی باز کن", "advchests", 25, 2500),
    ("fame1", "🌠", "نام‌آور", "به ۴۰۰ شهرت دائمی برس", "fame", 400, 2000),
    ("fame2", "⭐", "اسطوره‌ی شهرت", "به ۳۵۰۰ شهرت دائمی برس", "fame", 3500, 10000),
]
for _rk, _rv in RACES.items():
    ACHS.append((f"race_{_rk}_a", _rv[0], f"فرزند {_rv[1]}", f"به‌عنوان {_rv[1]} ({_rv[2]}) به لول ۱۰ برس",
                 f"racelvl_{_rk}", 10, 1500))
    ACHS.append((f"race_{_rk}_b", _rv[0], f"سرور {_rv[1]}", f"به‌عنوان {_rv[1]} ({_rv[2]}) به لول ۲۰ برس",
                 f"racelvl_{_rk}", 20, 6000))


def ach_stats(u):
    st = _ach_stats_base(u)
    st.update({
        "zones": db.execute("SELECT COUNT(*) FROM zone_progress WHERE user_id=? AND clears>0", (u["id"],)).fetchone()[0],
        "advboss": u["adv_boss_kills"], "lootbest": u["loot_best"], "advchests": u["adv_chests"], "fame": u["fame"],
        "prestige": u["prestige"],
    })
    lvl = level_of(u["xp"])
    for k in RACES:
        st[f"racelvl_{k}"] = lvl if u["race"] == k else 0
    return st


def _ach_stats_base(u):
    uid = u["id"]
    bal = db.execute("SELECT amount FROM bank WHERE user_id=?", (uid,)).fetchone()
    have = owned(uid)
    return {"work": u["work_count"], "adv": u["adv_count"], "duel": u["duel_wins"], "boss": u["boss_kills"],
            "invites": u["invites"], "level": level_of(u["xp"]),
            "wealth": u["coins"] + (bal["amount"] if bal else 0), "streak": u["streak"],
            "married": 1 if spouse_of(uid) else 0, "guild": 1 if guild_of(uid) else 0,
            "items": len(have), "legend": 1 if any(ITEM_RARITY.get(k) == "🟧" for k in have) else 0,
            "spins": u["wheel_spins"],
            "maxplus": db.execute("SELECT COALESCE(MAX(plus), 0) FROM item_plus WHERE user_id=?", (uid,)).fetchone()[0],
            "sales": u["market_sales"],
            "champ": 1 if db.execute("SELECT 1 FROM season_titles WHERE user_id=?", (uid,)).fetchone() else 0,
            "roadfull": len(db.execute("SELECT season FROM road_claims WHERE user_id=? GROUP BY season "
                                       "HAVING COUNT(*)=?", (uid, len(ROAD))).fetchall()),
            "hatched": u["hatched"], "trips": u["trips"], "world_wins": u["world_wins"],
            "petlvl": pet_stat(uid)[0], "legendpet": pet_stat(uid)[1],
            "worldhits": db.execute("SELECT COALESCE(SUM(hits), 0) FROM world_damage WHERE user_id=?", (uid,)).fetchone()[0],
            "chests": db.execute("SELECT COUNT(*) FROM chests WHERE claimed_by=?", (uid,)).fetchone()[0],
            "refs": u["refs"], "fals": u["fal_n"],
            "tutdone": 1 if db.execute("SELECT 1 FROM tutorial WHERE user_id=? AND step='_final'", (uid,)).fetchone() else 0}


def ach_done(uid):
    return {r["key"] for r in db.execute("SELECT key FROM achievements WHERE user_id=?", (uid,))}


def check_achievements(uid):
    """مدال‌های تازه‌ی باز شده رو ثبت می‌کنه، جایزه می‌ده و لیستشون رو برمی‌گردونه."""
    u = user_by_id(uid)
    if not has_char(u):
        return []
    done, stats, got = ach_done(uid), None, []
    stats = ach_stats(u)
    new = [a for a in ACHS if a[0] not in done and stats[a[4]] >= a[5]]
    if new:
        with tx():
            for a in new:
                if db.execute("INSERT OR IGNORE INTO achievements(user_id, key, ts) VALUES(?,?,?)",
                              (uid, a[0], time.time())).rowcount:
                    add_coins(uid, a[6])
                    add_fame(uid, max(3, a[6] // 200))
                    got.append(a)
    return got


def ach_lines(new):
    return [f"{a[1]} {a[2]}\n   {a[3]}\n   💰 +{a[6]:,} سکه" for a in new]


async def send_ach(ctx, chat_id, new):
    """اعلام مدال‌ها؛ تکه‌تکه تا از سقف طول پیام تلگرام بیشتر نشه (مثلاً وقتی آپدیت میاد و ده‌ها مدال یک‌جا باز می‌شه)."""
    lines = ach_lines(new)
    for i in range(0, len(lines), 8):
        head = "🏅 مدال جدید باز شد!" if i == 0 else "🏅 ادامه‌ی مدال‌های جدید"
        await ctx.bot.send_message(chat_id, head + "\n━━━━━━━━━━━━━━\n" + "\n".join(lines[i:i + 8]))
    await send_event_sticker(ctx, chat_id, "achievement", 1.0)


async def ach_announce(ctx, chat_id, uid):
    """بعد از هر دستور: پیام‌های صندوق + مدال‌های تازه رو اعلام می‌کنه (هیچ‌وقت خطا نمی‌ده)."""
    try:
        await deliver_notices(ctx, chat_id, uid)
    except Exception as e:
        logging.info("deliver_notices: %s", e)
    try:
        pay_referrals(uid)
    except Exception as e:
        logging.info("pay_referrals: %s", e)
    try:
        new = check_achievements(uid)
        if new:
            await send_ach(ctx, chat_id, new)
    except Exception as e:
        logging.info("ach_announce: %s", e)
    try:
        await tut_announce(ctx, chat_id, uid)
    except Exception as e:
        logging.info("tut_announce: %s", e)


def ach_badges(uid):
    done = ach_done(uid)
    row = "".join([a[1] for a in ACHS if a[0] in done][:12])
    return f"{len(done)}/{len(ACHS)}  {row}".rstrip()


def ach_tier(a):
    """رده‌ی نمایشی مدال از روی مرحله‌ی خود دستاورد؛ فقط ظاهر است و روی جایزه اثر ندارد."""
    m = re.search(r"(\d+)$", a[0])
    n = int(m.group(1)) if m else 1
    return ("🥉 برنزی" if n == 1 else "🥈 نقره‌ای" if n == 2 else "🥇 طلایی" if n == 3 else "💎 افسانه‌ای")


@command("مدال‌ها", "مدال", "دستاوردها", "دستاورد", "achievements")
async def cmd_achievements(update, ctx, args):
    u = get_user(update.effective_user)
    new = check_achievements(u["id"])
    done, stats = ach_done(u["id"]), ach_stats(u)
    lines = [f"🏛 <b>تالار افتخارات {html.escape(u['name'])}</b>",
             f"🏅 مدال‌های بازشده: <b>{len(done)} از {len(ACHS)}</b>",
             bar(len(done), len(ACHS)), "━━━━━━━━━━━━━━━━━━"]
    if done:
        lines.append("<b>✨ مدال‌های کسب‌شده</b>")
        unlocked = [a for a in ACHS if a[0] in done]
        for a in unlocked:
            lines.append(f"{a[1]} <b>{html.escape(a[2])}</b>  <i>({ach_tier(a)})</i>")
    locked = [a for a in ACHS if a[0] not in done]
    near = sorted(locked, key=lambda a: min(1.0, stats.get(a[4], 0) / max(1, a[5])), reverse=True)[:8]
    if near:
        lines += ["", "<b>🎯 مدال‌های در دسترس</b>"]
        for a in near:
            current = max(0, stats.get(a[4], 0))
            progress = min(current, a[5])
            pct = int(100 * progress / max(1, a[5]))
            lines.append(f"🔒 {a[1]} <b>{html.escape(a[2])}</b> — {ach_tier(a)}\n   {bar(progress, a[5])} {progress:,}/{a[5]:,}  ({pct}٪)")
    remaining = len(locked) - len(near)
    if remaining > 0:
        lines += ["", f"🌟 {remaining} مدال دیگر هم در تالار پنهان مانده است."]
    lines += ["", "<i>هر مدال، نشانی از یک ماجراجویی واقعی است.</i>"]
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    if new:
        await send_ach(ctx, update.effective_chat.id, new)


# ============================== چرخ شانس 🎰 ==============================
WHEEL_PRIZES = [  # (وزن، نوع، مقدار)
    (28, "coins", (150, 300)), (16, "coins", (400, 800)), (6, "coins", (1500, 2500)),
    (14, "xp", (60, 140)),
    (8, "item", "potion"), (4, "item", "potion2"), (6, "item", "lock"), (3, "item", "lock2"),
    (8, "nothing", None),
]
_bg_tasks = set()


def wheel_cost(u):
    return WHEEL_PAID_BASE + level_of(u["xp"]) * 100


def wheel_roll(u, dice):
    """نتیجه‌ی چرخش. عدد تاس ماشین شانس تلگرام (۱ تا ۶۴) جکپات و سه‌تایی‌ها رو مشخص می‌کنه."""
    scale = (1 + level_of(u["xp"]) * 0.05) * season_perk("wheel")
    if dice == 64:
        return {"kind": "coins", "amount": int(10000 * scale), "label": "🎰 جکپات ۷۷۷!! 🤯\n", "big": True}
    if dice in (1, 22, 43):
        return {"kind": "coins", "amount": int(3000 * scale), "label": "🎰 سه‌تایی شد! 🤩\n", "big": True}
    pick = random.uniform(0, sum(p[0] for p in WHEEL_PRIZES))
    for weight, kind, val in WHEEL_PRIZES:
        pick -= weight
        if pick <= 0:
            break
    if kind == "coins":
        return {"kind": "coins", "amount": int(random.randint(*val) * scale), "label": "", "big": val[0] >= 1500}
    if kind == "xp":
        return {"kind": "xp", "amount": random.randint(*val), "label": "", "big": False}
    if kind == "item":
        return {"kind": "item", "item": val, "label": "", "big": val == "potion2"}
    return {"kind": "nothing", "label": "", "big": False}


def do_wheel(uid, dice, paid=False):
    """چرخش رو اعمال می‌کنه. برمی‌گردونه dict با text/note/big یا {'error': ...}."""
    with tx():
        u = user_by_id(uid)
        if paid:
            if not spend(uid, wheel_cost(u)):
                return {"error": f"💸 برای چرخوندن اضافه {wheel_cost(u):,} سکه لازمه."}
        else:
            left = cd_left(u, "last_wheel", WHEEL_COOLDOWN)
            if left > 0:
                return {"error": f"⏳ چرخ رایگانت {fmt_time(left)} دیگه آماده می‌شه."}
            set_time(uid, "last_wheel")
        r = wheel_roll(u, dice)
        note = ""
        if r["kind"] == "coins":
            add_coins(uid, r["amount"])
            text = f"💰 +{r['amount']:,} سکه"
        elif r["kind"] == "xp":
            xp, note = grant_xp(uid, r["amount"])
            text = f"✨ +{xp} XP"
        elif r["kind"] == "item":
            name = ITEMS[r["item"]][0]
            if qty(uid, r["item"]) < CONSUMABLE_MAX:
                db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                           "ON CONFLICT(user_id, item) DO UPDATE SET qty=qty+1", (uid, r["item"]))
                text = f"🎁 {name} گرفتی!"
            else:
                cash = ITEMS[r["item"]][2] // 2
                add_coins(uid, cash)
                text = f"🎁 {name} (کوله‌ات پر بود؛ به جاش {cash:,} سکه گرفتی)"
        else:
            add_coins(uid, 20)
            text = "😅 این بار پوچ بود! ۲۰ سکه‌ی دلداری"
        db.execute("UPDATE users SET wheel_spins=wheel_spins+1 WHERE id=?", (uid,))
    return {"text": r["label"] + text, "note": note, "big": r["big"]}


async def _reveal_wheel(ctx, chat_id, uid, res):
    try:
        await asyncio.sleep(WHEEL_REVEAL_DELAY)
        name = uname(uid)
        await ctx.bot.send_message(chat_id, f"🎡 نتیجه‌ی چرخ شانس {name}!\n━━━━━━━━━━━━━━\n{res['text']}" + res["note"])
        if "🎊🎉" in res["note"]:
            await send_event_sticker(ctx, chat_id, "levelup", 1.0)
        elif res["big"]:
            await send_event_sticker(ctx, chat_id, "bosswin", 1.0)
        else:
            await send_event_sticker(ctx, chat_id, "wheel")
    except Exception as e:
        logging.info("_reveal_wheel: %s", e)


async def run_wheel(ctx, chat_id, uid, paid):
    dice = random.randint(1, 64)
    try:  # ماشین شانس متحرک تلگرام؛ اگه نشد با عدد تصادفی ادامه می‌دیم
        m = await ctx.bot.send_dice(chat_id, emoji="🎰")
        if m is not None and getattr(m, "dice", None):
            dice = int(m.dice.value)
    except Exception as e:
        logging.info("send_dice ناموفق: %s", e)
    res = do_wheel(uid, dice, paid)
    if "error" in res:
        return await ctx.bot.send_message(chat_id, res["error"])
    task = asyncio.create_task(_reveal_wheel(ctx, chat_id, uid, res))  # بقیه‌ی بازیکن‌ها منتظر انیمیشن نمی‌مونن
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


@command("چرخ", "چرخ شانس", "wheel")
async def cmd_wheel(update, ctx, args):
    u = get_user(update.effective_user)
    left = cd_left(u, "last_wheel", WHEEL_COOLDOWN)
    if left > 0:
        cost = wheel_cost(u)
        return await update.message.reply_text(
            f"🎡 چرخ شانس رایگانت {fmt_time(left)} دیگه آماده می‌شه.\n💸 یا همین الان با {cost:,} سکه بچرخون:",
            reply_markup=Markup([[Btn(f"🎰 چرخوندن با {cost:,} سکه", f"wheel_pay:{u['id']}")]]))
    await run_wheel(ctx, update.effective_chat.id, u["id"], paid=False)


async def cb_wheel(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 2 or not parts[1].isdigit():
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این دکمه برای تو نیست 😅", show_alert=True)
    u = user_by_id(uid)
    if u["coins"] < wheel_cost(u):
        return await q.answer(f"سکه‌ی کافی نداری ({wheel_cost(u):,}).", show_alert=True)
    await q.answer("🎰 چرخید!")
    await run_wheel(ctx, q.message.chat_id, uid, paid=True)


# ============================== گروه‌ها: غول، دعوت، جدول ==============================
BOSSES = [  # (اسم، ایموجی، ضریب جان)
    ("اژدهای آتشین", "🐉", 1.2), ("پادشاه مردگان", "🧟", 1.0), ("دیو سیاه", "👹", 1.1),
    ("کراکن غول‌پیکر", "🦑", 1.3), ("غول کوهستان", "🧌", 0.9), ("مار هزارسر", "🐍", 1.0),
    ("جادوگر تاریکی", "🧙‍♂️", 0.8),
]
_chat_touch, _boss_tick, _boss_edit = {}, {}, {}


def register_chat(chat, inviter_id=0):
    """وقتی ربات به گروه اضافه می‌شه ثبتش می‌کنه و دعوت‌کننده رو (فقط بار اول) می‌شناسه."""
    now = time.time()
    db.execute(
        "INSERT INTO chats(chat_id, title, username, added, last_active, boss_next, invited_by) "
        "VALUES(?,?,?,?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, "
        "username=excluded.username, invited_by=CASE WHEN chats.invited_by=0 AND chats.invite_paid=0 "
        "THEN excluded.invited_by ELSE chats.invited_by END",
        (chat.id, (getattr(chat, "title", None) or "")[:64], getattr(chat, "username", None) or "", now, now,
         now + random.randint(1200, 2400), inviter_id))


def touch_chat(chat, uid):
    """فعالیت گروه و بازیکن‌های فعالش رو ثبت می‌کنه (با محدودیت تا دیتابیس فشار نخوره)."""
    now = time.time()
    if len(_chat_touch) > 20000:
        _chat_touch.clear()
    if now - _chat_touch.get(chat.id, 0) > 60:
        _chat_touch[chat.id] = now
        db.execute(
            "INSERT INTO chats(chat_id, title, username, added, last_active, boss_next) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, username=excluded.username, "
            "last_active=excluded.last_active",
            (chat.id, (getattr(chat, "title", None) or "")[:64], getattr(chat, "username", None) or "", now, now,
             now + random.randint(1200, 3600)))
    key = (chat.id, uid)
    if now - _chat_touch.get(key, 0) > 300:
        _chat_touch[key] = now
        if has_char(user_by_id(uid)):
            db.execute("INSERT OR REPLACE INTO chat_players(chat_id, user_id, ts) VALUES(?,?,?)",
                       (chat.id, uid, now))


def chat_score(chat_id, pts):
    db.execute("UPDATE chats SET score=score+? WHERE chat_id=?", (pts, chat_id))


# تصاویر اختصاصی غول‌ها؛ پوشه‌ی eldoria_assets باید کنار فایل اصلی ربات قرار بگیرد.
ELDORIA_ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eldoria_assets")
CREATURE_IMAGES = {
    "سنگ‌خوار باستانی": "abyss_stone_eater.jpg", "پادشاه آهنین": "abyss_iron_king.jpg",
    "سایه‌بلع": "abyss_shadow_devourer.jpg", "اژدهای تباهی": "abyss_ruin_dragon.jpg",
    "امپراتور پرتگاه": "abyss_abyss_emperor.jpg", "اژدهای آتشین": "abyss_ruin_dragon.jpg",
    "پادشاه مردگان": "giant_undead_knight.jpg", "دیو سیاه": "abyss_shadow_devourer.jpg",
    "کراکن غول‌پیکر": "giant_ancient_spider.jpg", "غول کوهستان": "giant_magma_colossus.jpg",
    "مار هزارسر": "giant_crystal_titan.jpg", "جادوگر تاریکی": "abyss_abyss_emperor.jpg",
    "تایتان آتشین": "giant_magma_colossus.jpg", "اژدهای کهکشان": "abyss_ruin_dragon.jpg",
    "دیو سیاره‌خوار": "giant_cavern_troll.jpg", "چشم ابدی": "abyss_stone_eater.jpg",
    "ملکه‌ی عنکبوت‌ها": "giant_ancient_spider.jpg",
    "اسکلت نگهبان": "giant_undead_knight.jpg", "عنکبوت غول‌پیکر": "giant_ancient_spider.jpg",
    "گابلین قاتل": "giant_cavern_troll.jpg", "خفاش‌های وحشی": "abyss_shadow_devourer.jpg",
    "غول مرده‌ی متحرک": "giant_magma_colossus.jpg", "روح سرگردان": "abyss_shadow_devourer.jpg",
    "نگهبان سنگی": "abyss_stone_eater.jpg", "مار سیاه": "abyss_ruin_dragon.jpg",
    "ارباب تاریکی": "abyss_abyss_emperor.jpg", "اژدهای زنجیری": "abyss_ruin_dragon.jpg",
    "دیو سرداب": "abyss_iron_king.jpg",
}


async def send_creature_photo(ctx, chat_id, creature_name, caption, reply_markup=None, parse_mode=None):
    filename = CREATURE_IMAGES.get(creature_name)
    path = os.path.join(ELDORIA_ASSET_DIR, filename) if filename else ""
    if path and os.path.isfile(path):
        try:
            with open(path, "rb") as photo:
                return await ctx.bot.send_photo(chat_id=chat_id, photo=photo, caption=caption,
                                                reply_markup=reply_markup, parse_mode=parse_mode)
        except Exception as exc:
            logging.warning("Creature photo send failed (%s): %s", creature_name, exc)
    return await ctx.bot.send_message(chat_id, caption, reply_markup=reply_markup, parse_mode=parse_mode)


def boss_card(chat_id):
    b = db.execute("SELECT * FROM bosses WHERE chat_id=?", (chat_id,)).fetchone()
    if not b:
        return None, None
    top = db.execute("SELECT u.name, d.dmg FROM boss_damage d JOIN users u ON u.id=d.user_id "
                     "WHERE d.chat_id=? ORDER BY d.dmg DESC LIMIT 3", (chat_id,)).fetchall()
    lines = [f"{b['emoji']} {b['name']} ظاهر شد!", "━━━━━━━━━━━━━━",
             f"❤️ [{bar(b['hp'], b['max_hp'], 12)}]", f"   {b['hp']:,} / {b['max_hp']:,}",
             f"⏳ تا فرارش: {fmt_time(max(0, b['expires'] - time.time()))}"]
    if top:
        lines += ["", "🏆 بیشترین آسیب:"] + [f"{m} {r['name']} — {r['dmg']:,}" for m, r in zip("🥇🥈🥉", top)]
    lines += ["", "⚔️ با دکمه‌ی زیر یا نوشتن «حمله» بزن!"]
    return "\n".join(lines), Markup([[Btn("⚔️ حمله!", "boss_hit")]])


async def spawn_boss(ctx, chat_id, force=False):
    cutoff = time.time() - 48 * 3600
    rows = db.execute("SELECT u.xp FROM chat_players p JOIN users u ON u.id=p.user_id "
                      "WHERE p.chat_id=? AND p.ts>=?", (chat_id, cutoff)).fetchall()
    if len(rows) < BOSS_MIN_PLAYERS and not force:
        db.execute("UPDATE chats SET boss_next=? WHERE chat_id=?", (time.time() + 3600, chat_id))
        return False
    n = max(2, min(len(rows), 25))
    avg = sum(level_of(r["xp"]) for r in rows) / len(rows) if rows else 5
    name, emoji, mult = random.choice(BOSSES)
    hp = int(n * (300 + 70 * avg) * mult)
    now = time.time()
    db.execute("INSERT OR REPLACE INTO bosses(chat_id, name, emoji, max_hp, hp, spawned, expires) "
               "VALUES(?,?,?,?,?,?,?)", (chat_id, name, emoji, hp, hp, now, now + BOSS_TTL))
    db.execute("DELETE FROM boss_damage WHERE chat_id=?", (chat_id,))
    text, kb = boss_card(chat_id)
    try:
        await send_event_sticker(ctx, chat_id, "boss", 1.0)
        await send_creature_photo(ctx, chat_id, name, "🚨 خطر! یک غول به گروه حمله کرده است!\n\n" + text, reply_markup=kb)
    except Exception:
        with tx():
            db.execute("DELETE FROM bosses WHERE chat_id=?", (chat_id,))
            db.execute("UPDATE chats SET boss_next=? WHERE chat_id=?", (time.time() + 60, chat_id))
        raise
    return True


def settle_boss(chat_id, killed, killer_id=None):
    """جایزه‌ها رو تقسیم می‌کنه، غول رو پاک می‌کنه و متن نتیجه رو برمی‌گردونه."""
    with tx():
        b = db.execute("SELECT * FROM bosses WHERE chat_id=?", (chat_id,)).fetchone()
        if not b:
            return ""
        rows = db.execute("SELECT d.user_id, d.dmg, u.name FROM boss_damage d JOIN users u ON u.id=d.user_id "
                          "WHERE d.chat_id=? AND d.dmg>0 ORDER BY d.dmg DESC", (chat_id,)).fetchall()
        total = sum(r["dmg"] for r in rows)
        pool = int(b["max_hp"] * BOSS_POOL_RATIO * (1 if killed else 0.2))
        lines, ups = [], []
        for i, r in enumerate(rows):
            coins, extra = int(pool * r["dmg"] / total), []
            if killed and i == 0:
                coins += int(pool * 0.2)
                extra.append("MVP")
            if killed and r["user_id"] == killer_id:
                coins += int(pool * 0.15)
                extra.append("ضربه‌ی آخر")
            add_coins(r["user_id"], coins)
            _, note = grant_xp(r["user_id"], 30 if killed else 6)
            if note:
                ups.append(r["name"])
            if killed:
                db.execute("UPDATE users SET boss_kills=boss_kills+1 WHERE id=?", (r["user_id"],))
                add_fame(r["user_id"], 12 + (8 if i == 0 else 0))
                war_add(r["user_id"], 10)
            if i < 5:
                medal = "🥇🥈🥉🏅🏅"[i]
                lines.append(f"{medal} {r['name']} — {r['dmg']:,} آسیب ← 💰 {coins:,}" +
                             (f" ({'، '.join(extra)})" if extra else ""))
        mvp_line = ""
        if killed and rows and qty(rows[0]["user_id"], "potion2") < CONSUMABLE_MAX:
            db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                       "ON CONFLICT(user_id, item) DO UPDATE SET qty=qty+1", (rows[0]["user_id"], "potion2"))
            mvp_line = f"\n🎁 هدیه‌ی MVP: 🧪 معجون بزرگ برای {rows[0]['name']}"
        nxt = time.time() + random.randint(*BOSS_GAP)
        if killed:
            db.execute("UPDATE chats SET boss_kills=boss_kills+1, score=score+200, boss_next=? WHERE chat_id=?",
                       (nxt, chat_id))
        else:
            db.execute("UPDATE chats SET boss_next=? WHERE chat_id=?", (nxt, chat_id))
        db.execute("DELETE FROM bosses WHERE chat_id=?", (chat_id,))
        db.execute("DELETE FROM boss_damage WHERE chat_id=?", (chat_id,))
    if killed:
        head = f"🏆🎉 {b['emoji']} {b['name']} نابود شد!\n━━━━━━━━━━━━━━\n"
    elif rows:
        head = f"💨 {b['emoji']} {b['name']} فرار کرد!\n━━━━━━━━━━━━━━\nجایزه‌ی دلداری برای شجاع‌ها:\n"
    else:
        return f"💨 {b['emoji']} {b['name']} بدون اینکه کسی بهش حمله کنه رفت... 😴"
    text = head + "\n".join(lines) + mvp_line
    if ups:
        text += "\n⬆️ لول‌آپ: " + "، ".join(ups)
    return text + (f"\n\n🏰 امتیاز گروه: +200" if killed else "")


async def boss_tick(ctx, chat_id):
    """ظهور غول، فرار غول منقضی و پرداخت جایزه‌ی دعوت (با محدودیت زمانی؛ خطاها بی‌صدا)."""
    now = time.monotonic()
    if len(_boss_tick) > 20000:
        _boss_tick.clear()
    last = _boss_tick.get(chat_id)
    if last is not None and now - last < 45:
        return
    _boss_tick[chat_id] = now
    try:
        await pay_invite(ctx, chat_id)
        b = db.execute("SELECT expires FROM bosses WHERE chat_id=?", (chat_id,)).fetchone()
        if b:
            if b["expires"] <= time.time():
                text = settle_boss(chat_id, False)
                if text:
                    await send_event_sticker(ctx, chat_id, "bossfail", 1.0)
                    await ctx.bot.send_message(chat_id, text)
            return
        c = db.execute("SELECT boss_next FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
        if c and c["boss_next"] <= time.time() and random.random() < 0.5:
            await spawn_boss(ctx, chat_id)
    except Exception as e:
        logging.warning("boss_tick: %s", e)


def boss_damage_roll(u):
    lvl, weapon, cls = level_of(u["xp"]), best_power(u["id"], "weapon"), u["cls"]
    if cls != "hunter" and random.random() < 0.08:
        return 0, "💨 ضربه‌ت خطا رفت!"
    base = random.randint(20, 40) + lvl * 3 + weapon * 2
    mult = 1 + {"warrior": 0.15, "mage": 0.20, "hunter": 0.22}.get(cls, 0)
    if cls == "alchemist":
        base += 15
    dmg, note = int(base * mult * season_perk("boss_dmg") * race_mod(u["id"], "dmg") * (1 + (pet_bonus(u["id"], "dmg") + fal_bonus(u["id"], "dmg")) / 100)), ""
    if random.random() < 0.10 + (0.15 if cls == "ninja" else 0) + season_perk("crit"):
        dmg, note = dmg * 2, "💥 ضربه‌ی بحرانی!"
    return dmg, note


def do_boss_hit(u, chat_id):
    uid = u["id"]
    with tx():
        b = db.execute("SELECT * FROM bosses WHERE chat_id=?", (chat_id,)).fetchone()
        if not b or b["expires"] <= time.time():
            return {"kind": "alert", "text": "الان غولی توی این گروه نیست 😴"}
        u = user_by_id(uid)
        left = cd_left(u, "last_hit", BOSS_HIT_COOLDOWN)
        if left > 0:
            return {"kind": "alert", "text": f"⏳ {fmt_time(left)} دیگه می‌تونی حمله کنی."}
        set_time(uid, "last_hit")
        dmg, note = boss_damage_roll(u)
        city_profile = ensure_city_profile(chat_id) if city_level(chat_id) > 0 else None
        if dmg and city_profile and city_profile["specialty"] == "fortress":
            dmg = int(dmg * 1.03)
            note = (note + " • " if note else "") + "🏰 برتری دژ +۳٪"
        dmg = min(dmg, b["hp"])
        if dmg > 0:
            db.execute("INSERT INTO boss_damage(chat_id, user_id, dmg, hits) VALUES(?,?,?,1) "
                       "ON CONFLICT(chat_id, user_id) DO UPDATE SET dmg=boss_damage.dmg+excluded.dmg, "
                       "hits=boss_damage.hits+1", (chat_id, uid, dmg))
            db.execute("UPDATE bosses SET hp=hp-? WHERE chat_id=?", (dmg, chat_id))
            chat_score(chat_id, 1 + dmg // 40)
        xp, lvl_note = grant_xp(uid, 3)
        hp = b["hp"] - dmg
        res = {"kind": "hit", "dmg": dmg, "note": note, "hp": hp, "max": b["max_hp"], "name": b["name"],
               "emoji": b["emoji"], "xp": xp, "lvl": lvl_note}
        if hp <= 0:
            res["kind"] = "kill"
            res["summary"] = settle_boss(chat_id, True, uid)
        return res


def boss_hit_text(u, res):
    lines = [f"⚔️ {u['name']} به {res['emoji']} {res['name']} حمله کرد!",
             f"💥 {res['dmg']:,} آسیب" if res["dmg"] else "💨 ضربه‌ت خطا رفت!"]
    if res["note"] and res["dmg"]:
        lines.append(res["note"])
    hp = max(0, res["hp"])
    lines.append(f"❤️ [{bar(hp, res['max'], 12)}] {hp:,}/{res['max']:,}")
    lines.append(f"✨ +{res['xp']} XP" + res["lvl"])
    text = "\n".join(lines)
    return text + "\n\n" + res["summary"] if res["kind"] == "kill" else text


@command("حمله", "attack", level=2)
async def cmd_boss_attack(update, ctx, args):
    u = get_user(update.effective_user)
    chat_id = update.effective_chat.id
    res = do_boss_hit(u, chat_id)
    if res["kind"] == "alert":
        return await update.message.reply_text(res["text"])
    await update.message.reply_text(boss_hit_text(u, res))
    if res["kind"] == "kill":
        await send_event_sticker(ctx, chat_id, "bosswin", 1.0)
    elif "🎊🎉" in res["lvl"]:
        await send_event_sticker(ctx, chat_id, "levelup", 1.0)


async def cb_boss(update, ctx):
    q = update.callback_query
    u = get_user(q.from_user)
    chat_id = q.message.chat_id
    if level_of(u["xp"]) < 2 and not is_admin(u["id"]):
        return await q.answer("از لول ۲ می‌تونی به غول حمله کنی.", show_alert=True)
    res = do_boss_hit(u, chat_id)
    if res["kind"] == "alert":
        return await q.answer(res["text"], show_alert=True)
    await q.answer(f"💥 {res['dmg']:,} آسیب زدی!" if res["dmg"] else "💨 ضربه‌ت خطا رفت!")
    if res["kind"] == "kill":
        await safe_edit(q, boss_hit_text(u, res))
        return await send_event_sticker(ctx, chat_id, "bosswin", 1.0)
    now = time.monotonic()
    last = _boss_edit.get(chat_id)
    if last is None or now - last >= 4:  # ویرایش پیام غول رو محدود می‌کنیم تا فلود نشه
        _boss_edit[chat_id] = now
        text, kb = boss_card(chat_id)
        if text:
            await safe_edit(q, text, kb)


@command("غول", "boss")
async def cmd_boss(update, ctx, args):
    text, kb = boss_card(update.effective_chat.id)
    if text:
        return await update.message.reply_text(text, reply_markup=kb)
    await update.message.reply_text(
        "😴 الان غولی توی گروه نیست.\n🐉 هر چند ساعت یه غول ظاهر می‌شه؛ فعال بمونید تا زودتر بیاد!\n"
        "💡 هرچی بازیکن فعال‌تر باشه، غول قوی‌تر و جایزه بیشتره.")


@command("احضار غول", "spawnboss", admin=True)
async def cmd_spawn_boss(update, ctx, args):
    if db.execute("SELECT 1 FROM bosses WHERE chat_id=?", (update.effective_chat.id,)).fetchone():
        return await update.message.reply_text("یه غول همین الان توی گروه هست.")
    await spawn_boss(ctx, update.effective_chat.id, force=True)


# ---------- دعوت با جایزه ----------
async def pay_invite(ctx, chat_id):
    c = db.execute("SELECT * FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
    if not c or c["invite_paid"] or not c["invited_by"]:
        return
    n = db.execute("SELECT COUNT(*) FROM chat_players p JOIN users u ON u.id=p.user_id "
                   "WHERE p.chat_id=? AND u.gender<>'' AND u.cls<>''", (chat_id,)).fetchone()[0]
    inviter = user_by_id(c["invited_by"])
    if n < INVITE_MIN_PLAYERS or not has_char(inviter):
        return
    gift = None
    with tx():
        if not db.execute("UPDATE chats SET invite_paid=1 WHERE chat_id=? AND invite_paid=0", (chat_id,)).rowcount:
            return
        inviter = user_by_id(inviter["id"])
        if inviter["invites"] >= INVITE_MAX:
            return
        total = inviter["invites"] + 1
        db.execute("UPDATE users SET invites=? WHERE id=?", (total, inviter["id"]))
        add_coins(inviter["id"], INVITE_REWARD)
        add_fame(inviter["id"], 15)
        _, note = grant_xp(inviter["id"], 100)
        key = INVITE_MILESTONES.get(total)
        if key:
            db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                       "ON CONFLICT(user_id, item) DO UPDATE SET qty=1", (inviter["id"], key))
            gift = ITEMS[key][0]
    text = (f"📣🎁 {inviter['name']} ربات رو به این گروه آورد و {INVITE_REWARD:,} سکه + ۱۰۰ XP جایزه گرفت!\n"
            f"📊 دعوت‌های موفق: {total}/{INVITE_MAX}")
    if gift:
        text += f"\n🎖 جایزه‌ی ویژه: {gift}"
    await send_event_sticker(ctx, chat_id, "daily", 1.0)
    await ctx.bot.send_message(chat_id, text + note)


@command("دعوت", "invite")
async def cmd_invite(update, ctx, args):
    u = get_user(update.effective_user)
    url = f"https://t.me/{ctx.bot.username}?startgroup=true"
    lines = ["📣 دعوت با جایزه", "━━━━━━━━━━━━━━",
             f"ربات رو به یه گروه جدید اضافه کن؛ وقتی {INVITE_MIN_PLAYERS} نفر توش شخصیت بسازن و بازی کنن:",
             f"💰 {INVITE_REWARD:,} سکه + ✨ ۱۰۰ XP", "",
             f"📊 دعوت‌های موفق تو: {u['invites']}/{INVITE_MAX}", "",
             "🎖 جایزه‌های ویژه:"]
    for k, key in sorted(INVITE_MILESTONES.items()):
        lines.append(f"{'✅' if u['invites'] >= k else '▫️'} با {k} دعوت: {ITEMS[key][0]} ({ITEMS[key][5].split(' — ')[0]})")
    await update.message.reply_text("\n".join(lines),
                                    reply_markup=Markup([[Btn("➕ افزودن ربات به گروه", url=url)]]))


# ---------- جدول برترین گروه‌ها ----------
@command("برترین گروه‌ها", "برترین گروه", "topgroups")
async def cmd_top_groups(update, ctx, args):
    here = update.effective_chat.id
    rows = db.execute("SELECT * FROM chats WHERE score>0 ORDER BY score DESC LIMIT 10").fetchall()
    if not rows:
        return await update.message.reply_text("🏆 هنوز امتیازی ثبت نشده. بازی کنید تا گروهتون بالا بره!")
    lines = ["🌍 <b>نبرد نام‌آوران سرزمین‌ها</b>", "━━━━━━━━━━━━━━━━━━", "هر امتیاز، ردپایی از تلاش قهرمانان این گروه است."]
    for i, r in enumerate(rows):
        medal = "🥇🥈🥉"[i] if i < 3 else f"{i + 1}."
        # نام تمام گروه‌های ثبت‌شده نمایش داده می‌شود؛ خصوصی‌بودن یا نداشتن لینک اثری ندارد.
        name = html.escape(r["title"] or f"گروه {r['chat_id']}")
        lines.append(f"{medal} <b>{name}</b>\n     ⭐ {r['score']:,} امتیاز • 🐉 {r['boss_kills']} غول")
    mine = db.execute("SELECT * FROM chats WHERE chat_id=?", (here,)).fetchone()
    if mine:
        rank = db.execute("SELECT COUNT(*)+1 FROM chats WHERE score>?", (mine["score"],)).fetchone()[0]
        lines += ["", f"📍 گروه شما: رتبه‌ی {rank} با {mine['score']:,} امتیاز",
                  "💡 امتیاز از کار، ماجراجویی، جایزه و کشتن غول‌ها جمع می‌شه."]
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


@command("گروه‌ها", "گروه ها", "فهرست گروه‌ها", "همه گروه‌ها", "allgroups", args=True)
async def cmd_all_groups(update, ctx, args):
    rows = db.execute("SELECT title, chat_id, score, last_active FROM chats ORDER BY title COLLATE NOCASE, chat_id").fetchall()
    if not rows:
        return await update.message.reply_text("🌍 هنوز نام گروهی در دفتر سرزمین‌ها ثبت نشده است.")
    per_page = 25
    page = max(1, parse_int(args[0]) or 1) if args else 1
    pages = max(1, (len(rows) + per_page - 1) // per_page)
    page = min(page, pages)
    lines = ["🌍 <b>دفتر نام سرزمین‌ها</b>", "━━━━━━━━━━━━━━━━━━",
             "تمام گروه‌هایی که ربات در آن‌ها حضور داشته و ثبت کرده؛ عمومی و خصوصی، بدون نیاز به لینک.",
             f"📚 تعداد گروه‌های ثبت‌شده: <b>{len(rows):,}</b>", f"📄 صفحه {page}/{pages}", ""]
    for i, r in enumerate(rows[(page-1)*per_page:page*per_page], (page-1)*per_page+1):
        title = html.escape(r["title"] or f"گروه {r['chat_id']}")
        lines.append(f"{i:02d}. 🏰 <b>{title}</b>")
    if page > 1 or page < pages:
        lines.append("\nبرای صفحه بعد/قبل: گروه‌ها " + str(min(pages, page+1)) + " یا گروه‌ها " + str(max(1, page-1)))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


# ============================== ازدواج 💍 ==============================
def spouse_of(uid):
    """(ردیف همسر، زمان ازدواج) یا None."""
    r = db.execute("SELECT * FROM marriages WHERE a=? OR b=?", (uid, uid)).fetchone()
    if not r:
        return None
    u = user_by_id(r["b"] if r["a"] == uid else r["a"])
    return (u, r["since"]) if u else None


def marry_problem(me, other):
    """None یعنی مشکلی نیست؛ وگرنه متن دلیل."""
    if not has_char(other):
        return "این بازیکن هنوز شخصیت نساخته."
    if {me["gender"], other["gender"]} != {"m", "f"}:
        return "💍 ازدواج فقط بین یک مرد و یک زن ممکنه."
    for p in (me, other):
        if level_of(p["xp"]) < MARRY_LEVEL:
            return f"💍 برای ازدواج هر دو نفر باید حداقل لول {MARRY_LEVEL} باشن ({p['name']} هنوز نرسیده)."
        if spouse_of(p["id"]):
            return f"💔 {p['name']} قبلاً ازدواج کرده."
    return None


@command("ازدواج", "marry", level=MARRY_LEVEL)
async def cmd_marry(update, ctx, args):
    msg = update.message
    target = msg.reply_to_message.from_user if msg.reply_to_message else None
    if not target or target.is_bot or target.id == update.effective_user.id:
        return await msg.reply_text("💍 برای خواستگاری، روی پیام طرف ریپلای کن و بنویس: ازدواج")
    me, other = get_user(update.effective_user), user_by_id(target.id)
    problem = marry_problem(me, other)
    if problem:
        return await msg.reply_text(problem)
    if me["coins"] < MARRY_COST:
        return await msg.reply_text(f"💸 هزینه‌ی حلقه و مراسم {MARRY_COST:,} سکه‌ست و تو به اندازه‌ی کافی نداری.")
    db.execute("INSERT OR REPLACE INTO marriage_requests(from_id, to_id, chat_id, ts) VALUES(?,?,?,?)",
               (me["id"], other["id"], msg.chat_id, time.time()))
    kb = Markup([[Btn("💍 بله، قبول می‌کنم", f"marry_yes:{me['id']}:{other['id']}"),
                  Btn("💔 نه", f"marry_no:{me['id']}:{other['id']}")]])
    await msg.reply_text(
        f"💍✨ خواستگاری!\n━━━━━━━━━━━━━━\n"
        f"{me['name']} با یه حلقه‌ی درخشان جلوی {other['name']} زانو زد 🥺🌹\n\n"
        f"💎 هزینه‌ی حلقه و مراسم: {MARRY_COST:,} سکه (از خواستگار)\n\n"
        f"{other['name']}، جوابت چیه؟", reply_markup=kb)


def do_marry(from_id, to_id):
    with tx():
        req = db.execute("SELECT ts FROM marriage_requests WHERE from_id=? AND to_id=?",
                         (from_id, to_id)).fetchone()
        if not req:
            return False, "این خواستگاری قبلاً تعیین تکلیف شده."
        db.execute("DELETE FROM marriage_requests WHERE from_id=? AND to_id=?", (from_id, to_id))
        if time.time() - req["ts"] > MARRY_TTL:
            return False, "⌛ خواستگاری منقضی شد."
        me, other = user_by_id(from_id), user_by_id(to_id)
        problem = marry_problem(me, other)
        if problem:
            return False, problem
        if not spend(from_id, MARRY_COST):
            return False, f"💸 {me['name']} سکه‌ی کافی برای حلقه نداره ({MARRY_COST:,})."
        a, b = sorted((from_id, to_id))
        db.execute("INSERT INTO marriages(a, b, since) VALUES(?,?,?)", (a, b, time.time()))
        grant_xp(from_id, 50)
        grant_xp(to_id, 50)
    return True, ""


async def cb_marry(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return await q.answer()
    action, from_id, to_id = parts[0], int(parts[1]), int(parts[2])
    clicker = q.from_user.id
    if action == "marry_yes" and clicker != to_id:
        return await q.answer("این خواستگاری برای تو نیست 😅", show_alert=True)
    if action == "marry_no":
        if clicker not in (from_id, to_id):
            return await q.answer("این خواستگاری برای تو نیست.", show_alert=True)
        cur = db.execute("DELETE FROM marriage_requests WHERE from_id=? AND to_id=?", (from_id, to_id))
        if not cur.rowcount:
            return await q.answer("این خواستگاری قبلاً تعیین تکلیف شده.", show_alert=True)
        await q.answer()
        who = "خواستگار پشیمون شد" if clicker == from_id else "جواب رد داد"
        return await safe_edit(q, f"💔 {uname(clicker)} {who}... خواستگاری تموم شد 🥀")
    ok, text = do_marry(from_id, to_id)
    if not ok:
        await q.answer(text, show_alert=True)
        return await safe_edit(q, f"❌ {text}")
    a, b = user_by_id(from_id), user_by_id(to_id)
    await q.answer("مبارک باشه! 💍")
    await safe_edit(
        q, f"💒🎊 جشن عروسی!\n━━━━━━━━━━━━━━\n{a['name']}  💞  {b['name']}\n"
           "رسماً زن و شوهر شدید! 🥂✨\n\n🎁 هدیه‌ی عروسی: ۵۰ XP برای هر کدوم\n"
           f"💫 مزایا: +{MARRY_BONUS}٪ سکه‌ی کار و دستور «عشق»")
    await send_event_sticker(ctx, q.message.chat_id, "marry", 1.0)
    await ach_announce(ctx, q.message.chat_id, from_id)  # خواستگار هم همون لحظه مدالش رو می‌بینه


@command("همسر", "spouse")
async def cmd_spouse(update, ctx, args):
    me = get_user(update.effective_user)
    sp = spouse_of(me["id"])
    if not sp:
        return await update.message.reply_text(
            f"💔 هنوز همسر نداری.\nاز لول {MARRY_LEVEL} می‌تونی روی پیام طرف مقابل (جنس مخالف) ریپلای کنی و بنویسی: ازدواج")
    mate, since = sp
    days = int((time.time() - since) / 86400)
    await update.message.reply_text(
        f"💍 زندگی مشترک\n━━━━━━━━━━━━━━\n{me['name']}  💞  {mate['name']}\n"
        f"📅 {days} روزه که با هم هستید\n⭐ لول همسرت: {level_of(mate['xp'])} | {CLASSES.get(mate['cls'], ('—',))[0]}\n"
        f"💫 مزیت: +{MARRY_BONUS}٪ سکه‌ی کار")


@command("عشق", "love")
async def cmd_love(update, ctx, args):
    u = get_user(update.effective_user)
    sp = spouse_of(u["id"])
    if not sp:
        return await update.message.reply_text("💔 فقط زن و شوهرها می‌تونن به هم عشق بفرستن. اول «ازدواج» (با ریپلای)!")
    left = cd_left(u, "last_love", LOVE_COOLDOWN)
    if left > 0:
        return await update.message.reply_text(f"⏳ {fmt_time(left)} دیگه می‌تونی عشق بفرستی 💞")
    mate = sp[0]
    gift = random.randint(40, 80) + level_of(u["xp"]) * 2
    with tx():
        set_time(u["id"], "last_love")
        add_coins(u["id"], gift)
        add_coins(mate["id"], gift)
        grant_xp(u["id"], 10)
        grant_xp(mate["id"], 10)
    await reply_game(update, ctx,
                     random.choice(LOVE_LINES).format(a=u["name"], b=mate["name"]) +
                     f"\n━━━━━━━━━━━━━━\n💰 هر کدوم +{gift:,} سکه\n✨ +10 XP برای هر دو", "love", 1.0)


@command("طلاق", "divorce")
async def cmd_divorce(update, ctx, args):
    me = get_user(update.effective_user)
    sp = spouse_of(me["id"])
    if not sp:
        return await update.message.reply_text("💔 تو همسری نداری.")
    kb = Markup([[Btn("💔 بله، طلاق", f"divorce_yes:{me['id']}"), Btn("↩️ پشیمون شدم", f"divorce_no:{me['id']}")]])
    await update.message.reply_text(
        f"💔 مطمئنی می‌خوای از {sp[0]['name']} جدا بشی؟\nهزینه‌ی طلاق: {DIVORCE_COST:,} سکه (از تو)", reply_markup=kb)


async def cb_divorce(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 2 or not parts[1].isdigit():
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این پیام برای تو نیست.", show_alert=True)
    if parts[0] == "divorce_no":
        await q.answer()
        return await safe_edit(q, "💞 خوشحالیم که موندید!")
    with tx():
        sp = spouse_of(uid)
        if not sp:
            res = (False, "تو همسری نداری.")
        elif not spend(uid, DIVORCE_COST):
            res = (False, f"برای طلاق {DIVORCE_COST:,} سکه لازمه.")
        else:
            a, b = sorted((uid, sp[0]["id"]))
            db.execute("DELETE FROM marriages WHERE a=? AND b=?", (a, b))
            res = (True, sp[0]["name"])
    if not res[0]:
        return await q.answer(res[1], show_alert=True)
    await q.answer()
    await safe_edit(q, f"💔 {uname(uid)} و {res[1]} از هم جدا شدند...\nهر کس راه خودش رو رفت 🥀")
    await send_event_sticker(ctx, q.message.chat_id, "divorce", 1.0)


# ======================= استیکر رویدادها (فقط ادمین) =======================
@command("ثبت استیکر", "addsticker", args=True, admin=True)
async def cmd_add_sticker(update, ctx, args):
    msg = update.message
    rt = msg.reply_to_message
    if not args or args[0] not in EVENT_EMOJI or not rt or not rt.sticker:
        return await msg.reply_text("روی یه استیکر ریپلای کن و بنویس: ثبت استیکر نام‌رویداد\nرویدادها: " +
                                    " ، ".join(EVENT_EMOJI))
    db.execute("INSERT OR IGNORE INTO event_stickers(event, file_id) VALUES(?,?)", (args[0], rt.sticker.file_id))
    await msg.reply_text(f"✅ این استیکر برای رویداد «{args[0]}» ثبت شد.")


@command("حذف استیکر", "delsticker", args=True, admin=True)
async def cmd_del_sticker(update, ctx, args):
    if not args or args[0] not in EVENT_EMOJI:
        return await update.message.reply_text("مثال: حذف استیکر welcome  (همه‌ی استیکرهای ثبت‌شده‌ی اون رویداد پاک می‌شه)")
    cur = db.execute("DELETE FROM event_stickers WHERE event=?", (args[0],))
    await update.message.reply_text(f"🗑 {cur.rowcount} استیکر حذف شد.")


# ============================== انجمن ==============================
def guild_count(gid):
    return db.execute("SELECT COUNT(*) FROM guild_members WHERE guild_id=?", (gid,)).fetchone()[0]


def guild_is_active_war_member(uid):
    row = db.execute("SELECT pts FROM guild_war_member WHERE week=? AND user_id=?",
                     (week_id(), uid)).fetchone()
    return bool(row and row["pts"] > 0)


def guild_owner_row(gid):
    return db.execute("SELECT * FROM guilds WHERE id=?", (gid,)).fetchone()


@command("ساخت انجمن", "newguild", args=True)
async def cmd_guild_create(update, ctx, args):
    name = re.sub(r"\s+", " ", " ".join(args)).strip()
    if not GUILD_NAME_RE.fullmatch(name):
        return await update.message.reply_text(
            "نام انجمن باید ۳ تا ۲۴ حرف (فارسی/انگلیسی/عدد) باشه.\nمثال: ساخت انجمن نگهبانان شب")
    uid = update.effective_user.id
    try:
        with tx():
            if guild_of(uid):
                raise _Early(update.message.reply_text("قبل از ساخت انجمن باید از انجمن فعلی خارج بشی."))
            if db.execute("SELECT 1 FROM guilds WHERE name=? COLLATE NOCASE", (name,)).fetchone():
                raise _Early(update.message.reply_text("این نام انجمن قبلاً انتخاب شده."))
            if GUILD_CREATE_COST and not spend(uid, GUILD_CREATE_COST):
                raise _Early(update.message.reply_text(f"ساخت انجمن {GUILD_CREATE_COST:,} سکه هزینه داره."))
            gid = db.execute("INSERT INTO guilds(name, owner_id, created, min_level, join_mode) VALUES(?,?,?,1,'request')",
                             (name, uid, time.time())).lastrowid
            db.execute("INSERT INTO guild_members(user_id, guild_id, role, joined) VALUES(?,?,?,?)",
                       (uid, gid, "owner", time.time()))
    except _Early as _e:
        return await _e.coro
    await update.message.reply_text(
        f"🏰 انجمن «{name}» ساخته شد!\nشناسه: {gid}\n\n"
        "👑 تو رهبر انجمنی. برای مدیریت از این دستورها استفاده کن:\n"
        "• حداقل لول 10\n• معرفی انجمن متن\n• نام انجمن نام‌جدید\n"
        "• روی پیام بازیکن ریپلای کن و «دعوت انجمن» بزن.")


@command("عضویت", "joinguild", args=True)
async def cmd_guild_join(update, ctx, args):
    gid = parse_int(args[0]) if args else None
    if gid is None:
        return await update.message.reply_text("مثال: عضویت 12\nشناسه‌ی انجمن را از فهرست انجمن‌ها انتخاب کن.")
    uid = update.effective_user.id
    try:
        with tx():
            if guild_of(uid):
                raise _Early(update.message.reply_text("🛡️ تو عضو یک انجمن هستی؛ ابتدا «ترک انجمن» رو بزن."))
            g = db.execute("SELECT * FROM guilds WHERE id=?", (gid,)).fetchone()
            if not g:
                raise _Early(update.message.reply_text("این انجمن در نقشه‌ی الدوریا پیدا نشد."))
            u = user_by_id(uid)
            if not has_char(u) or is_banned(uid):
                raise _Early(update.message.reply_text("برای عضویت در انجمن باید شخصیت فعال داشته باشی."))
            lvl = level_of(u["xp"])
            if lvl < int(g["min_level"] or 1):
                raise _Early(update.message.reply_text(f"🔒 دروازه‌ی این انجمن از لول {g['min_level']} باز می‌شه؛ لول تو {lvl} است."))
            if guild_count(gid) >= GUILD_MAX_MEMBERS:
                raise _Early(update.message.reply_text("🚪 ظرفیت انجمن تکمیل شده؛ شاید در فصل بعد جایی باز شود."))
            mode = g["join_mode"] if "join_mode" in g.keys() else "open"
            if mode == "closed":
                raise _Early(update.message.reply_text("🔒 دروازه‌های این انجمن فعلاً بسته است."))
            if mode == "open":
                db.execute("INSERT INTO guild_members(user_id,guild_id,role,joined) VALUES(?,?,?,?)", (uid,gid,"member",time.time()))
                db.execute("DELETE FROM guild_requests WHERE guild_id=? AND user_id=?", (gid,uid))
                direct = True
            else:
                db.execute("INSERT INTO guild_requests(guild_id,user_id,status,created,decided) VALUES(?,?,'pending',?,0) "
                           "ON CONFLICT(guild_id,user_id) DO UPDATE SET status='pending',created=excluded.created,decided=0",
                           (gid,uid,time.time()))
                direct = False
    except _Early as e:
        return await e.coro
    if direct:
        notify(g["owner_id"], f"🎉 {u['name']} به انجمن «{g['name']}» پیوست.")
        return await update.message.reply_text(f"🎉 به انجمن «{g['name']}» خوش آمدی!\nاز امروز، پرچم این انجمن بخشی از افتخار توست.")
    managers = db.execute("SELECT user_id FROM guild_members WHERE guild_id=? AND role IN ('owner','deputy')", (gid,)).fetchall()
    for manager in managers:
        notify(manager["user_id"], f"📨 {u['name']} برای ورود به انجمن «{g['name']}» درخواست فرستاد. برای بررسی بنویس: درخواست‌های انجمن")
    await update.message.reply_text(f"📨 <b>درخواستت به تالار فرماندهی رسید!</b>\n\nرهبر یا معاون انجمن «{html.escape(g['name'])}» درخواستت رو بررسی می‌کنه.\nتا اعلام نتیجه، درخواستت در وضعیت انتظار می‌مونه.", parse_mode="HTML")


@command("لغو درخواست انجمن", "لغو درخواست عضویت", "cancelguildrequest")
async def cmd_guild_request_cancel(update, ctx, args):
    uid = update.effective_user.id
    cur = db.execute("UPDATE guild_requests SET status='cancelled',decided=? WHERE user_id=? AND status='pending'", (time.time(),uid))
    if cur.rowcount:
        await update.message.reply_text("↩️ درخواست عضویتت پس گرفته شد. هر زمان خواستی می‌تونی دوباره درخواست بدی.")
    else:
        await update.message.reply_text("📭 درخواست در انتظاری برای لغوکردن نداری.")


@command("حالت عضویت", "حالت انجمن", "guildmode", args=True)
async def cmd_guild_mode(update, ctx, args):
    m = guild_of(update.effective_user.id)
    if not m or m["role"] != "owner":
        return await update.message.reply_text("🔒 فقط رهبر انجمن می‌تونه دروازه‌های عضویت رو تنظیم کنه.")
    if not args:
        return await update.message.reply_text("حالت‌ها: آزاد | درخواستی | بسته\nنمونه: حالت عضویت درخواستی")
    raw = args[0].strip()
    modes = {"آزاد":"open", "درخواستی":"request", "تأییدی":"request", "تاییدی":"request", "بسته":"closed"}
    if raw not in modes:
        return await update.message.reply_text("حالت نامعتبره. یکی از این‌ها رو انتخاب کن: آزاد، درخواستی، بسته.")
    db.execute("UPDATE guilds SET join_mode=? WHERE id=?", (modes[raw],m["id"]))
    label = {"open":"آزاد", "request":"با تأیید رهبر/معاون", "closed":"بسته"}[modes[raw]]
    await update.message.reply_text(f"🚪 دروازه‌های انجمن روی حالت «{label}» تنظیم شد.")


@command("درخواست‌های انجمن", "درخواست‌های عضویت", "guildrequests")
async def cmd_guild_requests(update, ctx, args):
    m = guild_of(update.effective_user.id)
    if not m or m["role"] not in ("owner", "deputy"):
        return await update.message.reply_text("🔒 فقط رهبر و معاون می‌تونن درخواست‌های عضویت رو ببینن.")
    rows = db.execute("SELECT r.id,r.user_id,r.created,u.name,u.xp FROM guild_requests r JOIN users u ON u.id=r.user_id WHERE r.guild_id=? AND r.status='pending' ORDER BY r.created LIMIT 15", (m["id"],)).fetchall()
    if not rows:
        return await update.message.reply_text("📭 فعلاً هیچ درخواست در انتظاری وجود نداره.")
    lines = [f"📨 <b>درخواست‌های انجمن {html.escape(m['name'])}</b>", "━━━━━━━━━━━━━━━━━━"]
    buttons=[]
    for r in rows:
        lines.append(f"👤 <b>{html.escape(r['name'])}</b> — لول {level_of(r['xp'])}\nشناسه: <code>{r['user_id']}</code>")
        buttons.append([Btn(f"✅ پذیرش {r['name'][:18]}",f"gr:yes:{r['id']}"),Btn("❌ رد",f"gr:no:{r['id']}")])
    await update.message.reply_text("\n".join(lines), parse_mode="HTML", reply_markup=Markup(buttons))


async def cb_guild_request(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or parts[1] not in ("yes", "no") or not parts[2].isdigit():
        return await q.answer()
    m = guild_of(q.from_user.id)
    if not m or m["role"] not in ("owner", "deputy"):
        return await q.answer("فقط رهبر و معاون اجازه‌ی بررسی دارند.", show_alert=True)
    rid = int(parts[2])
    result, detail, u, g = "missing", "", None, None
    with tx():
        r = db.execute("SELECT * FROM guild_requests WHERE id=? AND guild_id=? AND status='pending'", (rid, m["id"])).fetchone()
        if r:
            u = user_by_id(r["user_id"])
            g = guild_owner_row(m["id"])
            if parts[1] == "yes":
                if not has_char(u) or is_banned(r["user_id"]):
                    db.execute("UPDATE guild_requests SET status='cancelled',decided=? WHERE id=?", (time.time(), rid))
                    result, detail = "invalid", "این بازیکن دیگه واجد شرایط عضویت نیست."
                elif guild_of(r["user_id"]):
                    db.execute("UPDATE guild_requests SET status='cancelled',decided=? WHERE id=?", (time.time(), rid))
                    result, detail = "invalid", "بازیکن اکنون عضو انجمن دیگری است."
                elif level_of(u["xp"]) < int(g["min_level"] or 1) or guild_count(m["id"]) >= GUILD_MAX_MEMBERS:
                    result, detail = "invalid", "شرایط ورود تغییر کرده؛ سطح یا ظرفیت انجمن کافی نیست."
                else:
                    db.execute("INSERT INTO guild_members(user_id,guild_id,role,joined) VALUES(?,?,?,?)", (r["user_id"], m["id"], "member", time.time()))
                    db.execute("UPDATE guild_requests SET status='accepted',decided=? WHERE id=?", (time.time(), rid))
                    result = "accepted"
            else:
                db.execute("UPDATE guild_requests SET status='rejected',decided=? WHERE id=?", (time.time(), rid))
                result = "rejected"
    if result == "missing":
        return await q.answer("این درخواست قبلاً بررسی شده یا وجود ندارد.", show_alert=True)
    if result == "invalid":
        return await q.answer(detail, show_alert=True)
    if result == "accepted":
        notify(r["user_id"], f"🎉 درخواستت برای عضویت در انجمن «{g['name']}» پذیرفته شد!")
        await q.answer("درخواست پذیرفته شد.")
        await safe_edit(q, f"✅ {html.escape(u['name'])} به انجمن «{html.escape(g['name'])}» پیوست.")
    else:
        notify(r["user_id"], f"📜 درخواست عضویتت در انجمن «{g['name']}» رد شد. می‌تونی انجمن دیگری رو انتخاب کنی.")
        await q.answer("درخواست رد شد.")
        await safe_edit(q, f"❌ درخواست {html.escape(u['name'])} رد شد.")


@command("حداقل لول", "guildminlevel", args=True)
async def cmd_guild_min_level(update, ctx, args):
    uid = update.effective_user.id
    member = guild_of(uid)
    if not member:
        return await update.message.reply_text("برای تنظیم حداقل لول باید عضو انجمن باشی.")
    if member["role"] != "owner":
        return await update.message.reply_text("🔒 فقط رهبر انجمن می‌تونه حداقل لول ورود رو تغییر بده.")
    value = parse_int(args[0]) if args else None
    if value is None or not 1 <= value <= LEVEL_CAP:
        return await update.message.reply_text(f"مثال: حداقل لول 10\nعدد باید بین ۱ تا {LEVEL_CAP} باشه.")
    db.execute("UPDATE guilds SET min_level=? WHERE id=?", (value, member["id"]))
    await update.message.reply_text(
        f"🔐 حداقل لول ورود انجمن روی {value} تنظیم شد.\n"
        "از این به بعد عضویت مستقیم و پذیرش دعوت فقط برای بازیکنان واجد شرایط ممکنه.\n"
        "اعضای فعلی با تغییر این تنظیم اخراج نمی‌شن.")


@command("دعوت انجمن", "guildinvite")
async def cmd_guild_invite(update, ctx, args):
    msg = update.message
    uid = update.effective_user.id
    member = guild_of(uid)
    if not member:
        return await msg.reply_text("برای دعوت بازیکن باید عضو انجمن باشی.")
    if member["role"] not in ("owner", "deputy"):
        return await msg.reply_text("🔒 فقط رهبر یا معاون انجمن می‌تونه عضو جدید دعوت کنه.")
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        return await msg.reply_text("برای دعوت، روی پیام بازیکن موردنظر ریپلای کن و بنویس: دعوت انجمن")
    target = msg.reply_to_message.from_user
    if target.is_bot or target.id == uid:
        return await msg.reply_text("این بازیکن رو نمی‌تونی دعوت کنی.")
    tu = user_by_id(target.id)
    if not has_char(tu) or is_banned(target.id):
        return await msg.reply_text("این بازیکن هنوز شخصیت فعال نداره یا امکان بازی براش بسته شده.")
    g = guild_owner_row(member["id"])
    if g["join_mode"] == "closed":
        return await msg.reply_text("🔒 دروازه‌های انجمن بسته است؛ ابتدا حالت عضویت را تغییر بده.")
    if guild_of(target.id):
        return await msg.reply_text("این بازیکن در حال حاضر عضو یک انجمن دیگه‌ست.")
    target_level = level_of(tu["xp"])
    if target_level < int(g["min_level"] or 1):
        return await msg.reply_text(
            f"این بازیکن لول {target_level} داره، اما حداقل لول انجمن {g['min_level']} است.")
    if guild_count(g["id"]) >= GUILD_MAX_MEMBERS:
        return await msg.reply_text("ظرفیت انجمن تکمیله؛ اول باید جا باز بشه.")
    now = time.time()
    db.execute("UPDATE guild_invites SET status='expired' WHERE status='pending' AND expires<=?", (now,))
    existing = db.execute(
        "SELECT id FROM guild_invites WHERE guild_id=? AND invitee_id=? AND status='pending' AND expires>? "
        "ORDER BY id DESC LIMIT 1", (g["id"], target.id, now)).fetchone()
    if existing:
        return await msg.reply_text(f"برای این بازیکن قبلاً دعوت فعال فرستاده شده. شناسه دعوت: {existing['id']}")
    rid = db.execute(
        "INSERT INTO guild_invites(guild_id, inviter_id, invitee_id, status, created, expires) "
        "VALUES(?,?,?,'pending',?,?)", (g["id"], uid, target.id, now, now + 48 * 3600)).lastrowid
    invite_text = (f"🏰 دعوت‌نامه انجمن\nانجمن: «{g['name']}» (شناسه {g['id']})\n"
                   f"دعوت‌کننده: {uname(uid)}\nحداقل لول: {g['min_level']}\n"
                   f"شناسه دعوت: {rid}\n\nبرای بررسی: دعوت‌های انجمن\n"
                   f"برای قبول: قبول دعوت {rid}\nبرای رد: رد دعوت {rid}\n⏳ اعتبار دعوت: ۴۸ ساعت")
    try:
        await ctx.bot.send_message(target.id, invite_text)
    except Exception:
        # اگر بازیکن هنوز گفت‌وگوی خصوصی را باز نکرده یا پیام خصوصی بسته باشد، دعوت در صندوقش می‌ماند.
        notify(target.id, invite_text)
    await msg.reply_text(
        f"📨 دعوت‌نامه برای {tu['name']} فرستاده شد.\nشناسه دعوت: {rid}\n"
        "بازیکن می‌تونه قبول یا ردش کنه؛ دعوت تا ۴۸ ساعت اعتبار داره.")


@command("دعوت‌های انجمن", "دعوت های انجمن", "guildinvites")
async def cmd_guild_invites(update, ctx, args):
    uid = update.effective_user.id
    now = time.time()
    db.execute("UPDATE guild_invites SET status='expired' WHERE status='pending' AND expires<=?", (now,))
    rows = db.execute(
        "SELECT i.id, i.expires, g.name, u.name AS inviter FROM guild_invites i "
        "JOIN guilds g ON g.id=i.guild_id JOIN users u ON u.id=i.inviter_id "
        "WHERE i.invitee_id=? AND i.status='pending' AND i.expires>? ORDER BY i.created DESC LIMIT 10",
        (uid, now)).fetchall()
    if not rows:
        return await update.message.reply_text("📭 دعوت‌نامه‌ی فعالی نداری.")
    lines = ["📨 دعوت‌نامه‌های انجمن", "━━━━━━━━━━━━━━"]
    for r in rows:
        lines.append(f"🏰 {r['name']}\nاز طرف: {r['inviter']}\nشناسه: {r['id']} | مهلت: {fmt_time(r['expires']-now)}")
        lines.append(f"قبول: قبول دعوت {r['id']} | رد: رد دعوت {r['id']}")
    await update.message.reply_text("\n\n".join(lines))


@command("قبول دعوت", "acceptguildinvite", args=True)
async def cmd_guild_invite_accept(update, ctx, args):
    uid = update.effective_user.id
    rid = parse_int(args[0]) if args else None
    if rid is None:
        return await update.message.reply_text("مثال: قبول دعوت 25")
    early_message = None
    inv = g = None
    with tx():
        inv = db.execute("SELECT * FROM guild_invites WHERE id=? AND invitee_id=?", (rid, uid)).fetchone()
        if not inv or inv["status"] != "pending":
            early_message = "این دعوت وجود نداره یا قبلاً بررسی شده."
        elif inv["expires"] <= time.time():
            db.execute("UPDATE guild_invites SET status='expired' WHERE id=?", (rid,))
            early_message = "⏳ مهلت این دعوت تموم شده."
        elif guild_of(uid):
            early_message = "برای قبول دعوت باید اول از انجمن فعلی خارج بشی."
        else:
            g = db.execute("SELECT * FROM guilds WHERE id=?", (inv["guild_id"],)).fetchone()
            if not g:
                db.execute("UPDATE guild_invites SET status='expired' WHERE id=?", (rid,))
                early_message = "این انجمن دیگه وجود نداره."
            elif g["join_mode"] == "closed":
                early_message = "🔒 دروازه‌های این انجمن بسته شده و فعلاً عضو جدید نمی‌پذیره."
            else:
                u = user_by_id(uid)
                if not has_char(u) or is_banned(uid):
                    early_message = "برای پیوستن باید شخصیت فعال داشته باشی."
                elif level_of(u["xp"]) < int(g["min_level"] or 1):
                    early_message = f"🔒 حداقل لول این انجمن {g['min_level']} است؛ لول فعلی تو {level_of(u['xp'])} است."
                elif guild_count(g["id"]) >= GUILD_MAX_MEMBERS:
                    early_message = "ظرفیت این انجمن تکمیل شده."
                else:
                    db.execute("INSERT INTO guild_members(user_id, guild_id, role, joined) VALUES(?,?, 'member', ?)",
                               (uid, g["id"], time.time()))
                    db.execute("UPDATE guild_invites SET status='accepted' WHERE id=?", (rid,))
                    db.execute("UPDATE guild_invites SET status='cancelled' WHERE invitee_id=? AND status='pending' AND id<>?",
                               (uid, rid))
    if early_message:
        return await update.message.reply_text(early_message)
    notify(inv["inviter_id"], f"✅ {uname(uid)} دعوت انجمن «{g['name']}» رو قبول کرد و عضو شد.")
    await update.message.reply_text(f"🎉 به انجمن «{g['name']}» پیوستی!")


@command("رد دعوت", "rejectguildinvite", args=True)
async def cmd_guild_invite_reject(update, ctx, args):
    uid = update.effective_user.id
    rid = parse_int(args[0]) if args else None
    if rid is None:
        return await update.message.reply_text("مثال: رد دعوت 25")
    cur = db.execute(
        "UPDATE guild_invites SET status='rejected' WHERE id=? AND invitee_id=? AND status='pending' AND expires>?",
        (rid, uid, time.time()))
    if not cur.rowcount:
        return await update.message.reply_text("این دعوت فعال نیست یا متعلق به تو نیست.")
    inv = db.execute("SELECT inviter_id, guild_id FROM guild_invites WHERE id=?", (rid,)).fetchone()
    g = guild_owner_row(inv["guild_id"]) if inv else None
    if inv:
        notify(inv["inviter_id"], f"📭 دعوت انجمن{(' «'+g['name']+'»') if g else ''} توسط بازیکن رد شد.")
    await update.message.reply_text("دعوت‌نامه رد شد.")


@command("معرفی انجمن", "guilddesc", args=True)
async def cmd_guild_description(update, ctx, args):
    uid = update.effective_user.id
    member = guild_of(uid)
    if not member:
        return await update.message.reply_text("عضو هیچ انجمنی نیستی.")
    if member["role"] != "owner":
        return await update.message.reply_text("فقط رهبر انجمن می‌تونه معرفی رو تغییر بده.")
    desc = " ".join(args).strip()
    if not desc or len(desc) > 180:
        return await update.message.reply_text("معرفی باید بین ۱ تا ۱۸۰ نویسه باشه.\nمثال: معرفی انجمن گروهی برای قهرمانان شجاع")
    db.execute("UPDATE guilds SET description=? WHERE id=?", (desc, member["id"]))
    await update.message.reply_text("📜 معرفی انجمن با موفقیت به‌روزرسانی شد.")


@command("نام انجمن", "guildrename", args=True)
async def cmd_guild_rename(update, ctx, args):
    uid = update.effective_user.id
    member = guild_of(uid)
    if not member:
        return await update.message.reply_text("عضو هیچ انجمنی نیستی.")
    if member["role"] != "owner":
        return await update.message.reply_text("فقط رهبر انجمن می‌تونه نامش رو تغییر بده.")
    name = re.sub(r"\s+", " ", " ".join(args)).strip()
    if not GUILD_NAME_RE.fullmatch(name):
        return await update.message.reply_text("نام انجمن باید ۳ تا ۲۴ حرف باشه.")
    exists = db.execute("SELECT 1 FROM guilds WHERE name=? COLLATE NOCASE AND id<>?", (name, member["id"])).fetchone()
    if exists:
        return await update.message.reply_text("این نام قبلاً انتخاب شده.")
    db.execute("UPDATE guilds SET name=? WHERE id=?", (name, member["id"]))
    await update.message.reply_text(f"✏️ نام انجمن به «{name}» تغییر کرد.")


@command("معاون انجمن", "guilddeputy")
async def cmd_guild_deputy(update, ctx, args):
    msg = update.message
    uid = update.effective_user.id
    member = guild_of(uid)
    if not member or member["role"] != "owner":
        return await msg.reply_text("فقط رهبر انجمن می‌تونه معاون تعیین کنه.")
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        return await msg.reply_text("روی پیام یکی از اعضای انجمن ریپلای کن و بنویس: معاون انجمن")
    target_id = msg.reply_to_message.from_user.id
    if target_id == uid:
        return await msg.reply_text("خودت رهبر انجمنی و نیازی به تعیین خودت به‌عنوان معاون نیست.")
    target_member = db.execute("SELECT role FROM guild_members WHERE user_id=? AND guild_id=?",
                               (target_id, member["id"])).fetchone()
    if not target_member:
        return await msg.reply_text("این بازیکن عضو انجمن تو نیست.")
    with tx():
        db.execute("UPDATE guild_members SET role='member' WHERE guild_id=? AND role='deputy'", (member["id"],))
        db.execute("UPDATE guild_members SET role='deputy' WHERE user_id=? AND guild_id=?",
                   (target_id, member["id"]))
    notify(target_id, "🛡 رهبر انجمن تو رو به‌عنوان معاون انتخاب کرد.")
    await msg.reply_text(f"🛡 {uname(target_id)} معاون انجمن شد.")


@command("اخراج انجمن", "guildkick")
async def cmd_guild_kick(update, ctx, args):
    msg = update.message
    uid = update.effective_user.id
    member = guild_of(uid)
    if not member or member["role"] not in ("owner", "deputy"):
        return await msg.reply_text("فقط رهبر یا معاون می‌تونه عضو اخراج کنه.")
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        return await msg.reply_text("روی پیام عضو موردنظر ریپلای کن و بنویس: اخراج انجمن")
    target_id = msg.reply_to_message.from_user.id
    target_member = db.execute("SELECT role FROM guild_members WHERE user_id=? AND guild_id=?",
                               (target_id, member["id"])).fetchone()
    if not target_member:
        return await msg.reply_text("این بازیکن عضو انجمن تو نیست.")
    if target_id == uid or target_member["role"] == "owner":
        return await msg.reply_text("رهبر نمی‌تونه خودش یا رهبر انجمن رو اخراج کنه.")
    if member["role"] == "deputy" and target_member["role"] == "deputy":
        return await msg.reply_text("معاون نمی‌تونه معاون دیگه رو اخراج کنه.")
    if guild_is_active_war_member(target_id):
        return await msg.reply_text("این عضو در جنگ هفتگی امتیاز آورده؛ تا پایان جنگ نمی‌شه اخراجش کرد.")
    db.execute("DELETE FROM guild_members WHERE user_id=? AND guild_id=?", (target_id, member["id"]))
    db.execute("UPDATE guild_invites SET status='cancelled' WHERE invitee_id=? AND guild_id=? AND status='pending'",
               (target_id, member["id"]))
    notify(target_id, f"🚪 از انجمن «{member['name']}» اخراج شدی.")
    await msg.reply_text(f"🚪 {uname(target_id)} از انجمن اخراج شد.")


@command("انتقال رهبری", "guildtransfer")
async def cmd_guild_transfer(update, ctx, args):
    msg = update.message
    uid = update.effective_user.id
    member = guild_of(uid)
    if not member or member["role"] != "owner":
        return await msg.reply_text("فقط رهبر فعلی می‌تونه رهبری رو منتقل کنه.")
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        return await msg.reply_text("روی پیام عضو موردنظر ریپلای کن و بنویس: انتقال رهبری")
    target_id = msg.reply_to_message.from_user.id
    target = db.execute("SELECT role FROM guild_members WHERE user_id=? AND guild_id=?",
                        (target_id, member["id"])).fetchone()
    if not target or target_id == uid:
        return await msg.reply_text("باید روی پیام یکی از اعضای دیگه انجمن ریپلای کنی.")
    with tx():
        db.execute("UPDATE guild_members SET role='member' WHERE guild_id=? AND role='deputy' AND user_id<>?",
                   (member["id"], uid))
        db.execute("UPDATE guild_members SET role='deputy' WHERE user_id=?", (uid,))
        db.execute("UPDATE guild_members SET role='owner' WHERE user_id=?", (target_id,))
        db.execute("UPDATE guilds SET owner_id=? WHERE id=?", (target_id, member["id"]))
    notify(target_id, f"👑 تو رهبر جدید انجمن «{member['name']}» شدی.")
    await msg.reply_text(f"👑 رهبری انجمن به {uname(target_id)} منتقل شد. تو معاون شدی.")


@command("ترک انجمن", "leaveguild")
async def cmd_guild_leave(update, ctx, args):
    uid = update.effective_user.id
    try:
        with tx():
            row = db.execute("SELECT * FROM guild_members WHERE user_id=?", (uid,)).fetchone()
            if not row:
                raise _Early(update.message.reply_text("عضو هیچ انجمنی نیستی."))
            if guild_is_active_war_member(uid):
                raise _Early(update.message.reply_text("⚔️ چون این هفته برای انجمنت امتیاز جنگ ثبت کردی، تا پایان جنگ نمی‌تونی انجمن رو ترک کنی."))
            if row["role"] == "owner":
                nxt = db.execute("SELECT user_id FROM guild_members WHERE guild_id=? AND user_id<>? "
                                 "ORDER BY CASE role WHEN 'deputy' THEN 0 ELSE 1 END, joined LIMIT 1",
                                 (row["guild_id"], uid)).fetchone()
                if nxt:
                    db.execute("UPDATE guild_members SET role='owner' WHERE user_id=?", (nxt["user_id"],))
                    db.execute("UPDATE guilds SET owner_id=? WHERE id=?", (nxt["user_id"], row["guild_id"]))
                else:
                    db.execute("DELETE FROM guild_invites WHERE guild_id=?", (row["guild_id"],))
                    db.execute("DELETE FROM guild_war WHERE guild_id=?", (row["guild_id"],))
                    db.execute("DELETE FROM guild_war_member WHERE guild_id=?", (row["guild_id"],))
                    db.execute("DELETE FROM guilds WHERE id=?", (row["guild_id"],))
            db.execute("DELETE FROM guild_members WHERE user_id=?", (uid,))
    except _Early as _e:
        return await _e.coro
    await update.message.reply_text("از انجمن خارج شدی.")


@command("انجمن", "guild", args=True)
async def cmd_guild_info(update, ctx, args):
    uid = update.effective_user.id
    gid = parse_int(args[0]) if args else None
    g = (db.execute("SELECT * FROM guilds WHERE id=?", (gid,)).fetchone() if gid is not None
         else (guild_owner_row(guild_of(uid)["id"]) if guild_of(uid) else None))
    if not g:
        return await update.message.reply_text("انجمن فعالی نداری. برای دیدن انجمن‌ها: انجمن‌ها")
    rows = db.execute("SELECT u.name, u.xp, u.cls, m.role FROM guild_members m JOIN users u ON u.id=m.user_id "
                      "WHERE m.guild_id=? ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'deputy' THEN 1 ELSE 2 END, u.xp DESC",
                      (g["id"],)).fetchall()
    bonus = min(10, len(rows) // 3)
    war = db.execute("SELECT pts FROM guild_war WHERE week=? AND guild_id=?",
                     (week_id(), g["id"])).fetchone()
    war_pts = war["pts"] if war else 0
    lines = [f"🏰 <b>{html.escape(g['name'])}</b>", "━━━━━━━━━━━━━━━━", 
             f"🆔 شناسه: {g['id']}  |  👥 اعضا: {len(rows)}/{GUILD_MAX_MEMBERS}",
             f"🔐 حداقل لول ورود: {g['min_level']}",
             f"🚪 شیوه عضویت: {'آزاد' if g['join_mode']=='open' else 'با تأیید' if g['join_mode']=='request' else 'بسته'}",
             f"⚔️ امتیاز جنگ این هفته: {war_pts:,}",
             f"🏆 قهرمانی جنگ‌ها: {g['wars_won']}",
             f"🎁 بونوس کار اعضا: +{bonus}٪"]
    if g["description"]:
        lines += ["", f"📜 {html.escape(g['description'])}"]
    lines += ["", "👥 <b>اعضای انجمن</b>"]
    role_labels = {"owner": "👑 رهبر", "deputy": "🛡 معاون", "member": "• عضو"}
    lines += [f"{role_labels.get(r['role'], '• عضو')} | {html.escape(r['name'])} — لول {level_of(r['xp'])} | "
              f"{CLASSES.get(r['cls'], ('—',))[0]}" for r in rows]
    if uid == g["owner_id"]:
        lines += ["", "⚙️ <b>فرمان‌های رهبر</b>",
                  "• حداقل لول 10", "• حالت عضویت آزاد / درخواستی / بسته",
                  "• درخواست‌های انجمن", "• معرفی انجمن متن", "• نام انجمن نام‌جدید",
                  "• روی پیام عضو: معاون انجمن / اخراج انجمن / انتقال رهبری",
                  "• روی پیام بازیکن: دعوت انجمن"]
    return await update.message.reply_text("\n".join(lines), parse_mode="HTML")


@command("انجمن‌ها", "انجمن ها", "guilds", args=True)
async def cmd_guild_list(update, ctx, args):
    per_page = 8
    total = db.execute("SELECT COUNT(*) FROM guilds").fetchone()[0]
    if not total:
        return await update.message.reply_text("هنوز انجمنی ساخته نشده.")
    pages = max(1, (total + per_page - 1) // per_page)
    page = parse_int(args[0]) if args else 1
    page = max(1, min(pages, page or 1))
    rows = db.execute(
        "SELECT g.id, g.name, g.min_level, g.join_mode, g.wars_won, COUNT(m.user_id) AS members, COALESCE(SUM(u.xp),0) AS total "
        "FROM guilds g LEFT JOIN guild_members m ON m.guild_id=g.id LEFT JOIN users u ON u.id=m.user_id "
        "GROUP BY g.id ORDER BY total DESC, g.wars_won DESC, g.id LIMIT ? OFFSET ?",
        (per_page, (page - 1) * per_page)).fetchall()
    lines = [f"🏰 <b>انجمن‌های الدوریا</b>  |  صفحه {page}/{pages}", "━━━━━━━━━━━━━━━━"]
    medals = ["🥇", "🥈", "🥉"]
    for i, r in enumerate(rows, start=(page - 1) * per_page):
        medal = medals[i] if i < 3 else "🔹"
        lines.append(f"{medal} <b>{html.escape(r['name'])}</b> (#{r['id']})\n"
                     f"👥 {r['members']}/{GUILD_MAX_MEMBERS} | ⭐ {r['total']:,} XP | "
                     f"🏆 {r['wars_won']} قهرمانی | 🔐 لول {r['min_level']}+ | "
                     f"🚪 {'آزاد' if r['join_mode']=='open' else 'درخواستی' if r['join_mode']=='request' else 'بسته'}")
    nav = []
    if page > 1:
        nav.append(f"قبلی: انجمن‌ها {page - 1}")
    if page < pages:
        nav.append(f"بعدی: انجمن‌ها {page + 1}")
    lines += ["", "برای عضویت: عضویت شناسه", "برای دیدن جزئیات: انجمن شناسه"]
    if nav:
        lines.append("📄 " + " | ".join(nav))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


# ============================== ادمین ==============================
def get_target(update, args):
    msg = update.message
    if msg.reply_to_message:
        return msg.reply_to_message.from_user.id
    return parse_int(args[0]) if args else None


@command("بده", "give", args=True, admin=True)
async def cmd_give(update, ctx, args):
    """بده 1000 (به خودت) | با ریپلای: بده 500 | بده 500 آیدی"""
    msg = update.message
    raw = (args[0] if args else "").lstrip("-")
    amount = parse_int(raw)
    if amount is None:
        return await msg.reply_text("مثال: بده 1000000")
    if args[0].startswith("-"):
        amount = -amount
    if msg.reply_to_message:
        target = msg.reply_to_message.from_user
        get_user(target)
        tid, name = target.id, target.first_name
    elif len(args) > 1 and parse_int(args[1]) is not None:
        tid, name = parse_int(args[1]), args[1]
        db.execute("INSERT OR IGNORE INTO users(id, name) VALUES(?, ?)", (tid, name))
    else:
        get_user(update.effective_user)
        tid, name = update.effective_user.id, "خودت"
    add_coins(tid, amount)
    await msg.reply_text(f"✅ {amount} سکه به {name} اضافه شد.")


@command("صعود", "لول", "setlevel", args=True, admin=True)
async def cmd_setlevel(update, ctx, args):
    msg = update.message
    n = parse_int(args[0]) if args else None
    if n is None:
        return await msg.reply_text("مثال: صعود 20 (با ریپلای روی بازیکن)")
    n = max(1, min(LEVEL_CAP, n))
    if not msg.reply_to_message:
        return await msg.reply_text("🎯 برای تغییر سطح، روی پیام همان بازیکن ریپلای کن و بنویس: صعود 4")
    target = msg.reply_to_message.from_user
    get_user(target)
    db.execute("UPDATE users SET xp=? WHERE id=?", (xp_for_level(n), target.id))
    await msg.reply_text(f"✅ لول {target.first_name} شد {n}.")


@command("سیک", "بن", "ban", args=True, admin=True)
async def cmd_ban(update, ctx, args):
    msg = update.message
    tid = get_target(update, args)
    if tid is None:
        return await msg.reply_text("روی پیام بازیکن ریپلای کن و بنویس: سیک")
    if is_admin(tid):
        return await msg.reply_text("نمی‌تونی ادمین رو بن کنی 😅")
    db.execute("INSERT OR IGNORE INTO banned(user_id) VALUES(?)", (tid,))
    note = ""
    try:
        await ctx.bot.ban_chat_member(update.effective_chat.id, tid)
    except Exception:
        note = "\n(از گروه تلگرام بن نشد؛ ربات باید ادمین گروه با دسترسی بن باشه.)"
    await msg.reply_text(f"🚫 کاربر از بازی بن شد.{note}")


@command("آزادی", "آزاد", "unban", args=True, admin=True)
async def cmd_unban(update, ctx, args):
    msg = update.message
    tid = get_target(update, args)
    if tid is None:
        return await msg.reply_text("روی پیام بازیکن ریپلای کن و بنویس: آزادی")
    db.execute("DELETE FROM banned WHERE user_id=?", (tid,))
    try:
        await ctx.bot.unban_chat_member(update.effective_chat.id, tid, only_if_banned=True)
    except Exception:
        logging.debug("unban_chat_member failed", exc_info=True)
    await msg.reply_text("✅ محدودیت بازی و گروه برداشته شد.")


@command("اخراج", "kick", args=True, admin=True)
async def cmd_kick(update, ctx, args):
    """بازیکن را فقط از گروه جاری بیرون می‌کند؛ در فهرست محرومان بازی ثبت نمی‌شود."""
    msg = update.message
    tid = get_target(update, args)
    if tid is None:
        return await msg.reply_text("روی پیام بازیکن ریپلای کن و بنویس: اخراج")
    if is_admin(tid):
        return await msg.reply_text("نمی‌تونی ادمین رو اخراج کنی 😅")
    try:
        # Ban سپس unban در تلگرام، کاربر را از گروه بیرون می‌کند بدون محرومیت دائمی.
        await ctx.bot.ban_chat_member(update.effective_chat.id, tid)
        await ctx.bot.unban_chat_member(update.effective_chat.id, tid, only_if_banned=True)
        await msg.reply_text("🚪 بازیکن از این گروه اخراج شد؛ محرومیت دائمی بازی دریافت نکرد.")
    except Exception:
        await msg.reply_text("⚠️ اخراج انجام نشد. دسترسی حذف اعضا را به ربات بده و دوباره تلاش کن.")


# ============================== پاداش چت ==============================
def chat_reward(user_id, text):
    if len((text or "").strip()) < 5:
        return
    now, day = time.time(), today()
    with tx():
        u = user_by_id(user_id)
        if not has_char(u):
            return
        total = u["chat_reward_total"] if u["chat_reward_day"] == day else 0
        if now - u["chat_reward_ts"] < CHAT_COOLDOWN or total >= CHAT_DAILY_CAP:
            return
        db.execute("UPDATE users SET coins=coins+?, chat_reward_day=?, chat_reward_total=?, "
                   "chat_reward_ts=? WHERE id=?", (CHAT_REWARD, day, total + CHAT_REWARD, now, user_id))


# ============================== v11: نژاد، شهرت، غنیمت ==============================
def race_key(uid):
    u = user_by_id(uid)
    return u["race"] if u and u["race"] in RACES else ""


def race_mod(uid, key):
    r = race_key(uid)
    default = 1.0 if key in _RACE_MULT_KEYS else 0
    return RACES[r][5].get(key, default) if r else default


def fame_title(fame):
    title, nxt = FAME_TITLES[0][1], None
    for i, (th, name) in enumerate(FAME_TITLES):
        if fame >= th:
            title = name
            nxt = FAME_TITLES[i + 1][0] if i + 1 < len(FAME_TITLES) else None
    return title, nxt


def add_fame(uid, pts):
    """شهرت دائمی؛ مستقل از امتیاز فصل و بعد از پایان فصل پاک نمی‌شه."""
    if pts <= 0:
        return
    r = db.execute("SELECT fame FROM users WHERE id=?", (uid,)).fetchone()
    if not r:
        return
    old = r["fame"]
    new = old + int(pts)
    db.execute("UPDATE users SET fame=? WHERE id=?", (new, uid))
    if fame_title(new)[0] != fame_title(old)[0]:
        notify(uid, f"🌠 شهرتت رشد کرد! عنوان تازه: «{fame_title(new)[0]}» ({new:,} شهرت)")


def item_tier(key):
    return TIER_OF.get(ITEM_RARITY.get(key, "⚪"), 1)


def rarity_label(key):
    e, en, _fa = RARITY[item_tier(key)]
    return f"{e} {en}"


def sell_price(uid, key):
    found = db.execute("SELECT 1 FROM found_items WHERE user_id=? AND item=?", (uid, key)).fetchone()
    return int(ITEMS[key][2] * (FOUND_SELL_RATIO if found else SELL_RATIO))


def note_found(uid, key):
    t = item_tier(key)
    db.execute("UPDATE users SET loot_best=MAX(loot_best, ?), rare_found=rare_found+? WHERE id=?",
               (t, 1 if t >= 3 else 0, uid))


def grant_loot_item(uid, key):
    """غنیمت رو به کوله‌پشتی اضافه می‌کنه. خروجی: (متن، درجه). تکراری‌ها به سکه‌ی کم تبدیل می‌شن."""
    cap = CONSUMABLE_MAX if ITEMS[key][1] == "misc" else 1
    tag = rarity_label(key)
    if qty(uid, key) < cap:
        db.execute("INSERT INTO items(user_id, item, qty) VALUES(?,?,1) "
                   "ON CONFLICT(user_id, item) DO UPDATE SET qty=qty+1", (uid, key))
        if ITEMS[key][1] in SLOTS:
            db.execute("INSERT OR IGNORE INTO found_items(user_id, item) VALUES(?,?)", (uid, key))
            auto_equip(uid, key)
        note_found(uid, key)
        return f"{tag} {ITEMS[key][0]}", item_tier(key)
    cash = max(10, min(500, int(ITEMS[key][2] * FOUND_SELL_RATIO)))
    add_coins(uid, cash)
    note_found(uid, key)
    return f"{tag} {ITEMS[key][0]} (تکراری؛ {cash:,} سکه)", item_tier(key)


LOOT_W = {1: [72, 24, 4, 0, 0], 2: [58, 32, 9.5, 0.5, 0], 3: [48, 38, 13, 1, 0],
          4: [36, 40, 20, 3.5, 0.5], 5: [26, 40, 27, 6, 1], 6: [18, 38, 32, 10.5, 1.5]}


def pick_tier(weights, luck):
    w = list(weights)
    for i in (2, 3, 4):
        w[i] *= 1 + max(0.0, luck)
    if sum(w) <= 0:
        return 1
    return random.choices(range(1, 6), w)[0]


def loot_pool(u, tier):
    lvl, have = level_of(u["xp"]), owned(u["id"])
    pool = [k for k, v in ITEMS.items()
            if k not in HIDDEN_ITEMS and item_tier(k) == tier and v[3] <= lvl and item_usable(u, k)]
    fresh = [k for k in pool if ITEMS[k][1] == "misc" or k not in have]
    return fresh or pool


def roll_item(u, weights, luck):
    """یه آیتم متناسب با لول و کلاس برمی‌گردونه (اگه درجه‌ی انتخابی خالی بود، یه درجه پایین‌تر)."""
    t = pick_tier(weights, luck)
    while t >= 1:
        pool = loot_pool(u, t)
        if pool:
            return random.choice(pool)
        t -= 1
    return None


# ============================== v14: Ultra Loot — قرعه‌ی فوق‌کمیاب + Pity ==============================
ULTRA_SOFT = 30       # بعد از این‌همه قرعه‌ی ناموفق، شانس هر قرعه ۱٪ بیشتر می‌شود
ULTRA_HARD = 90       # قرعه‌ی شماره‌ی ۹۰ بدون‌شک Ultra می‌دهد (Pity سخت)
LEGEND_HARD = 14      # صندوق افسانه‌ای: حداقل هر ۱۴ صندوق یک غنیمت Legendary
ULTRA_BASE = {        # شانس پایه‌ی هر قرعه (درصد کوچک؛ قرعه‌ها فقط از منابع باارزش می‌آیند)
    "chest5": 0.040, "adv_boss": 0.020, "adv_apex": 0.060, "adv_secret": 0.120, "vault": 0.012,
    "abyss_rematch": 0.045, "abyss_boss": 0.020, "abyss_elite": 0.004, "quest": 0.0,
}


def pity_get(uid, kind):
    r = db.execute("SELECT n FROM v14_pity WHERE user_id=? AND kind=?", (uid, kind)).fetchone()
    return r["n"] if r else 0


def pity_set(uid, kind, n):
    db.execute("INSERT INTO v14_pity(user_id,kind,n) VALUES(?,?,?) ON CONFLICT(user_id,kind) DO UPDATE SET n=excluded.n",
               (uid, kind, max(0, int(n))))


def reward_once(uid, token):
    """جلوگیری از پاداش تکراری: فقط بار اول True برمی‌گرداند (کلید یکتا در دیتابیس، نه حافظه)."""
    return db.execute("INSERT OR IGNORE INTO v14_reward_log(user_id,token,ts) VALUES(?,?,?)",
                      (uid, token, time.time())).rowcount == 1


def ultra_pool(u, zone=None, floor=None):
    """[(کلید, وزن)] از آیتم‌های Ultra که این بازیکن می‌تواند بگیرد و هنوز ندارد."""
    lvl, have = level_of(u["xp"]), owned(u["id"])
    cand = []
    if floor in ABYSS_MYTHIC:
        cand.append((ABYSS_MYTHIC[floor], 6))
    if zone in ZONE_ULTRA:
        cand.append((ZONE_ULTRA[zone], 6))
    if u["cls"] in CLASS_ULTRA:
        cand.append((CLASS_ULTRA[u["cls"]], 3))
    cand += [(k, 2) for k in GENERIC_ULTRA]
    return [(k, w) for k, w in cand if k in ITEMS and k not in have and ITEMS[k][3] <= lvl and item_usable(u, k)]


def ultra_roll(uid, u, source, luck=0.0, zone=None, floor=None):
    """یک قرعه‌ی Ultra با سیستم Pity. باید داخل tx() صدا زده شود. خروجی: (کلید, اجباری_بود) یا None.
    اگه بازیکن همه‌ی موارد مجاز را دارد، قرعه انجام نمی‌شود و شمارنده‌ی Pity هم نمی‌سوزد."""
    base = ULTRA_BASE.get(source, 0.0)
    if base <= 0:
        return None
    pool = ultra_pool(u, zone, floor)
    if not pool:
        return None
    n = pity_get(uid, "ultra")
    chance = base * (1 + max(0.0, min(1.0, luck)) * 0.5) + max(0, n - ULTRA_SOFT) * 0.01
    forced = n + 1 >= ULTRA_HARD
    if forced or random.random() < chance:
        key = random.choices([k for k, _ in pool], [w for _, w in pool])[0]
        pity_set(uid, "ultra", 0)
        db.execute("INSERT INTO v14_ultra_log(user_id,item,source,forced,ts) VALUES(?,?,?,?,?)",
                   (uid, key, source, 1 if forced else 0, time.time()))
        return key, forced
    pity_set(uid, "ultra", n + 1)
    return None


def chest_legend_roll(uid, u, luck=0.0):
    """صندوق افسانه‌ای: یک آیتم معمولی‌تر با Pity برای Legendary. باید داخل tx() صدا زده شود."""
    n = pity_get(uid, "legend")
    forced = n + 1 >= LEGEND_HARD
    key = roll_item(u, [0, 0, 0, 0, 1] if forced else [18, 30, 28, 18, 6], luck)
    pity_set(uid, "legend", 0 if key and item_tier(key) >= 5 else n + 1)
    return key


def ultra_banner(key, forced=False):
    """پیام اختصاصی دریافت آیتم فوق‌کمیاب (متن ساده؛ در HTML هم امن است چون فقط نام‌های ثابت دارد)."""
    t = item_tier(key)
    e, en, fa = RARITY[t]
    lines = [f"{e}━━━━━━ غنیمت {fa} ━━━━━━{e}", random.choice(ULTRA_LORE_LINES), "",
             f"{e} {en} — {ITEMS[key][0]}", f"📜 {ITEMS[key][5]}"]
    if forced:
        lines.append("🍀 سرنوشت بالاخره به تو لبخند زد (Pity).")
    lines.append("🔒 غیرقابل‌معامله و فقط مال توست.")
    return "\n".join(lines)


def grant_ultra(uid, key, source, forced=False):
    """آیتم Ultra را به بازیکن می‌دهد (نسخه‌ی تکراری ممکن نیست؛ اگر بود به سکه‌ی کم تبدیل می‌شود). متن اعلان را برمی‌گرداند."""
    text, _t = grant_loot_item(uid, key)
    return ultra_banner(key, forced) + ("" if "تکراری" not in text else f"\n({text})")


# ============================== v11: ماجراجویی (اکتشاف مرحله‌ای) ==============================
ADV_TTL = 1800
ZONES = [
    {"id": 1, "emoji": "🌲", "name": "جنگل زمزمه", "lvl": 2, "power": 4, "base": 12, "relic": "rel1",
     "enemies": [("🐺", "گرگ جنگلی", 1.0), ("🕷", "عنکبوت سمی", 1.1), ("🧌", "گابلین راهزن", 0.9), ("🐗", "گراز وحشی", 1.0)],
     "boss": ("🌳", "نگهبان درخت کهن", 1.5), "story": "درخت‌های کهن پچ‌پچ می‌کنن و سایه‌ها تکون می‌خورن..."},
    {"id": 2, "emoji": "💎", "name": "غارهای کریستال", "lvl": 5, "power": 8, "base": 18, "relic": "rel2",
     "enemies": [("🦇", "خفاش بلورین", 0.9), ("🪨", "غول سنگی", 1.2), ("🐍", "مار غار", 1.0), ("💀", "اسکلت معدنچی", 1.1)],
     "boss": ("💠", "اژدهای بلور", 1.5), "story": "نور کریستال‌ها روی دیواره‌ها می‌رقصه..."},
    {"id": 3, "emoji": "☣️", "name": "مرداب سمی", "lvl": 9, "power": 14, "base": 26, "relic": "rel3",
     "enemies": [("🐸", "قورباغه‌ی غول‌آسا", 0.9), ("🧟", "مرده‌ی مردابی", 1.1), ("🪱", "کرم سمی", 1.0), ("🧙", "جادوگر مرداب", 1.3)],
     "boss": ("🐊", "تمساح پوسیده‌ی شاه", 1.5), "story": "مه سبز روی آب‌های بدبو نشسته..."},
    {"id": 4, "emoji": "🏔", "name": "کوهستان اژدها", "lvl": 13, "power": 21, "base": 36, "relic": "rel4",
     "enemies": [("🦅", "عقاب تندری", 1.0), ("🧊", "غول یخی", 1.3), ("🐺", "گرگ کوهستان", 1.0), ("🔥", "سمندر آتشین", 1.2)],
     "boss": ("🐉", "اژدهای کوهستان", 1.5), "story": "غرش اژدهایی از قله‌ها می‌پیچه..."},
    {"id": 5, "emoji": "🏜", "name": "بیابان آتشین", "lvl": 18, "power": 29, "base": 46, "relic": "rel5",
     "enemies": [("🦂", "عقرب غول‌پیکر", 1.0), ("🌪", "روح توفان", 1.3), ("🏺", "مومیایی پادشاه", 1.2), ("🐍", "کبرای شنی", 1.1)],
     "boss": ("🔥", "سلطان شن و آتش", 1.5), "story": "سراب‌ها پشت ماسه‌های داغ می‌لرزن..."},
    {"id": 6, "emoji": "🌌", "name": "ویرانه‌های شب‌ابدی", "lvl": 24, "power": 38, "base": 55, "relic": "rel6",
     "enemies": [("👻", "شبح پادشاه", 1.1), ("🧛", "خون‌آشام باستانی", 1.3), ("🗿", "گولم تاریکی", 1.4), ("😈", "دیو سایه", 1.2)],
     "boss": ("👁", "چشم تاریکی", 1.5), "story": "ستاره‌ای تو آسمون این ویرانه‌ها نمی‌درخشه..."},
]
ROUTES = {
    "safe": {"emoji": "🌲", "name": "مسیر امن", "desc": "دشمن ضعیف‌تر • غنیمت کمتر",
             "pw": 0.85, "rw": 0.8, "luck": 0.0, "dmg": 0.8, "w": (30, 45, 25)},
    "risky": {"emoji": "⛰", "name": "مسیر پرخطر", "desc": "دشمن قوی‌تر • غنیمت و شانس کمیاب بیشتر",
              "pw": 1.25, "rw": 1.5, "luck": 0.45, "dmg": 1.3, "w": (55, 20, 25)},
    "unknown": {"emoji": "🌫", "name": "مسیر ناشناخته", "desc": "هر اتفاقی ممکنه!",
                "pw": 1.0, "rw": 1.15, "luck": 0.2, "dmg": 1.0, "w": (35, 40, 25)},
}
ADV_CHEST_NAMES = {1: "📦 صندوق چوبی", 2: "🎁 صندوق نقره‌ای", 3: "💎 صندوق طلایی", 4: "👑 گنجینه‌ی کمیاب"}

# رویدادها: (عنوان، توضیح، [(برچسب دکمه، [(وزن، متن، اثر)])]) — اثر: coins(ضریب)، hp(منفی=آسیب)، xp، loot(تعداد قرعه)
ADV_EVENTS = [
    ("🧙 پیرمرد مرموز", "پیرمردی کنار آتش نشسته و ازت می‌خواد غذات رو باهاش قسمت کنی.", [
        ("🍞 قسمت کن", [(55, "🙏 دعات کرد و یه کیسه سکه بهت داد!", {"coins": 1.0}),
                        (25, "✨ یه یادگاری قدیمی بهت بخشید!", {"loot": 1}),
                        (20, "😈 پیرمرد یه جادوگر بود و نفرینت کرد!", {"hp": -14})]),
        ("🚶 بی‌اعتنا رد شو", [(100, "از کنارش گذشتی و راهت رو ادامه دادی.", {})])]),
    ("🌉 پل شکسته", "پل باریکی که نصفش فرو ریخته جلوته؛ اون طرفش برق چیزی دیده می‌شه.", [
        ("🏃 بپر!", [(55, "🎯 پریدی و اون طرف یه کیسه‌ی پر از سکه پیدا کردی!", {"coins": 1.1}),
                     (45, "💥 پات سر خورد و سقوط کردی!", {"hp": -22})]),
        ("🔨 تعمیرش کن", [(75, "🛠 پل رو تعمیر کردی و زیرش یه گنج کوچیک بود!", {"coins": 0.4, "loot": 1, "xp": 4}),
                          (25, "🪵 تخته‌ها روی سرت ریخت!", {"hp": -10})])]),
    ("⛲ چشمه‌ی درخشان", "چشمه‌ای با آب نورانی وسط راهه.", [
        ("🥤 بنوش", [(55, "💚 جونت تازه شد!", {"hp": 30}),
                     (20, "📚 یه دانش باستانی توی ذهنت جا گرفت!", {"xp": 8}),
                     (25, "🤢 آبش مسموم بود!", {"hp": -16})]),
        ("🪙 سکه بنداز و آرزو کن", [(45, "🌟 آرزوت برآورده شد!", {"loot": 1}),
                                   (55, "🫧 چیزی نشد... ولی حس خوبیه.", {})])]),
    ("🧳 کاروان تاجر", "کاروانی پر از بار کنار جاده توقف کرده.", [
        ("💰 معامله کن", [(65, "🤝 معامله‌ی خوبی بستی!", {"coins": 1.2}),
                          (35, "😬 سرت کلاه رفت!", {"coins": -0.6})]),
        ("🗡 غارتش کن", [(45, "😈 کاروان رو غارت کردی!", {"coins": 2.0, "loot": 1}),
                         (55, "🛡 محافظ‌ها گرفتنت و حسابی زدنت!", {"hp": -28})])]),
    ("🗿 مجسمه‌ی باستانی", "مجسمه‌ای با حکاکی‌های عجیب وسط راه ایستاده.", [
        ("🔍 بررسی کن", [(35, "🗝 حکاکی‌ها محل یه گنج پنهان رو نشونت داد!", {"loot": 1, "xp": 5}),
                         (35, "📜 یه رمز قدیمی رو یاد گرفتی.", {"xp": 10}),
                         (30, "⚡ تله‌ی جادویی فعال شد!", {"hp": -20})]),
        ("🙏 احترام بذار", [(70, "🕊 آرامش گرفتی و زخمات بهتر شد.", {"hp": 15, "xp": 4}),
                            (30, "🌫 چیزی نشد.", {})])]),
    ("🐾 حیوان زخمی", "حیوون زخمی‌ای کنار راه ناله می‌کنه.", [
        ("🩹 درمانش کن", [(65, "🥹 ازت تشکر کرد و تا یه گنج راهنماییت کرد!", {"loot": 1}),
                          (35, "🐾 دردش زیاد بود و گازت گرفت!", {"hp": -10})]),
        ("🍖 شکارش کن", [(100, "🥩 گوشتش رو توی بازار نزدیک فروختی.", {"coins": 0.6})])]),
    ("🌫 مه مرموز", "مه غلیظی جلوی راهه و صداهایی ازش می‌آد.", [
        ("🧭 وارد مه شو", [(40, "✨ وسط مه یه صندوق کهن پیدا کردی!", {"loot": 2}),
                           (30, "👻 ارواح سرگردان ازت باج گرفتن!", {"coins": -0.8}),
                           (30, "🌀 گم شدی و خسته برگشتی.", {"hp": -12})]),
        ("↩️ دور بزن", [(100, "با احتیاط دور زدی و سالم موندی.", {"xp": 2})])]),
    ("🏚 کلبه‌ی متروکه", "کلبه‌ی نیمه‌ویرونی با در نیمه‌باز.", [
        ("🚪 بگرد", [(50, "🧰 توی انبار یه چیز به‌دردبخور پیدا کردی!", {"loot": 1, "coins": 0.3}),
                     (25, "🕷 لونه‌ی عنکبوت‌ها بود!", {"hp": -15}),
                     (25, "🪙 چند سکه‌ی کهنه پیدا کردی.", {"coins": 0.7})]),
        ("🔥 شب رو همین‌جا بمون", [(80, "😴 استراحت کردی و جونت برگشت.", {"hp": 25}),
                                   (20, "🌙 نصفه‌شب غافلگیر شدی!", {"hp": -14})])]),
]


# ============================== v14: ماجراجویی — داستان، NPC، تله، صندوق افسانه‌ای، مأموریت مخفی ==============================
# 1) دشمنان اختصاصی تازه‌ی هر منطقه (به لیست قبلی اضافه می‌شود؛ هیچ دشمن قبلی حذف نمی‌شود) + ویژگی‌شان
ADV_EXTRA_ENEMIES = {
    1: [("🦌", "گوزن روحی", 1.0, "treasure"), ("🍄", "قارچ‌غول زهرآگین", 1.0, "venom"), ("🦊", "روباه دزد", 0.9, "thief")],
    2: [("🦎", "مارمولک بلورین", 1.0, "venom"), ("🪞", "آینه‌ی نفرین‌شده", 1.1, "treasure"), ("🧞", "جن کریستالی", 1.0, "thief")],
    3: [("🕸", "عنکبوت مرداب", 1.0, "venom"), ("🐍", "مار آبی", 1.0, "thief"), ("🧪", "شبح جادوگر سمی", 1.2, "treasure")],
    4: [("🐲", "بچه‌اژدهای کوهستان", 1.1, "treasure"), ("🦅", "هارپی تندر", 1.0, "thief"), ("🪨", "غول سنگی کوهستان", 1.2, "venom")],
    5: [("🏹", "راهزن بیابان", 1.0, "thief"), ("🐫", "کارگزار سراب", 1.1, "treasure"), ("🦂", "عقرب آتشین", 1.1, "venom")],
    6: [("🕷", "ملکه‌ی تار شب", 1.2, "venom"), ("🧙", "جادوگر سایه", 1.2, "treasure"), ("💀", "شوالیه‌ی ابدی", 1.3, "thief")],
}
ADV_TRAIT = {}
for _z in ZONES:
    for _em, _nm, _mu, _tr in ADV_EXTRA_ENEMIES[_z["id"]]:
        if not any(e[1] == _nm for e in _z["enemies"]):
            _z["enemies"].append((_em, _nm, _mu))
        ADV_TRAIT[_nm] = _tr
ADV_TRAIT_TEXT = {"venom": "☠️ زهرآگین", "thief": "🦝 دزد", "treasure": "💎 نگهبان گنج"}
ADV_CHEST_NAMES[5] = "🏺 صندوق افسانه‌ای"
ADV_VARIANT_LABEL = {"apex": "🔥 باس قله‌ی خشم", "secret": "🌌 باس مخفی منطقه"}
ZONE_APEX = {1: ("🌲", "شاهِ درخت‌های خشمگین"), 2: ("💎", "ملکه‌ی بلورهای خونین"), 3: ("🐊", "تمساحِ هزارساله"),
             4: ("🐉", "اژدهای کهنِ قله"), 5: ("🔥", "فرعونِ آتش‌ها"), 6: ("👁", "چشمِ بی‌پلکِ ابدی")}
ZONE_SECRET = {1: ("🦌", "روحِ پادشاهِ جنگل"), 2: ("🪞", "نگهبانِ آینه‌ی هزارتو"), 3: ("🧙", "ساحره‌ی مه‌آلود"),
               4: ("🦅", "فرمانروای توفان‌ها"), 5: ("🏺", "مومیایی بی‌نام"), 6: ("🌑", "پادشاهِ بی‌ستاره")}
ZONE_ATMOS = {
    1: ["🌲 باد لابه‌لای شاخه‌ها زمزمه می‌کند و کسی نام تو را صدا می‌زند.", "🍃 برگ‌ها بی‌صدا می‌افتند؛ جنگل نگاهت می‌کند.",
        "🦉 جغدی بالای سرت چرخ می‌زند و ناگهان ساکت می‌شود.", "🌫 مه میان تنه‌ها می‌خزد و ردپاها را می‌بلعد."],
    2: ["💎 بلورها نورِ مشعل تو را هزار بار تکرار می‌کنند.", "🪨 قطره‌ای از سقف می‌چکد؛ صدایش در غار می‌پیچد.",
        "✨ دیوارها می‌درخشند، اما سایه‌ات تکان‌هایی دارد که از تو نیست.", "❄️ هوای غار ناگهان سرد شد."],
    3: ["☣️ حباب‌های سبز از آب بالا می‌آیند و می‌ترکند.", "🐸 قورباغه‌ای می‌خندد... یا شاید چیز دیگری.",
        "🕯 نورِ سوسوزنی در دوردست، راه را نشان می‌دهد یا تو را فریب می‌دهد.", "🌿 زیر پایت زمین قل‌قل می‌کند."],
    4: ["🏔 غرشی از قله‌ها می‌آید و سنگریزه‌ها می‌لرزند.", "🦅 سایه‌ی بالی عظیم از روی تو گذشت.",
        "🔥 بوی گوگرد از شکاف‌ها بالا می‌آید.", "❄️ باد کوهستان استخوان‌هایت را می‌گزد."],
    5: ["🏜 سراب، شهری طلایی را در افق می‌کشد.", "🌪 ماسه‌ها دور تو می‌چرخند و زمزمه‌ای از گذشته می‌آورند.",
        "☀️ آفتاب بی‌رحم است؛ سایه‌ات هم می‌سوزد.", "🏺 استخوان‌های کاروانی از ماسه بیرون زده‌اند."],
    6: ["🌌 آسمان بی‌ستاره است؛ حتی صدای قدم‌هایت را می‌بلعد.", "👻 سرمایی از کنار گوشت گذشت و نامی را زمزمه کرد.",
        "🗿 مجسمه‌ها در تاریکی انگار جابه‌جا شده‌اند.", "🕯 شمع‌های مرده‌ی ویرانه یکی‌یکی از خودشان روشن می‌شوند."],
}
ADV_TRAPS = [
    ("🗡", "تیرکمان پنهان", "سیم نازکی میان درختان کشیده شده و سوسوی فلزی پشتش پیداست."),
    ("🕳", "چاله‌ی میخ‌دار", "زمین جلوی پایت زیادی صاف و تازه‌خاک‌ریزی شده است."),
    ("☁️", "گاز بی‌هوشی", "شکافی در دیوار هست و بوی شیرین و مشکوکی از آن می‌آید."),
    ("🔥", "مُهر آتشین", "روی سنگ‌فرش نشانی سرخ می‌درخشد؛ هوای اطرافش می‌لرزد."),
    ("🧊", "سقف یخ‌زده", "قندیل‌های عظیم بالای سرت با کوچک‌ترین لرزش ترک برمی‌دارند."),
    ("🌀", "دروازه‌ی گیج‌کننده", "طاقی از نور چرخان راه را بسته؛ هرکس واردش شود خودش را گم می‌کند."),
]
ADV_TRAP_P = {"safe": 0.05, "risky": 0.20, "unknown": 0.15}
# 2) رویدادهای تازه: NPC، انتخاب‌های داستانی با زنجیره‌ی پیامد (flag)، مأموریت مخفی (quest)، محراب ناشناخته (ultra)
_n0 = len(ADV_EVENTS)
ADV_EVENTS += [
    # --- عمومی ---
    ("🎭 بانوی نقاب‌دار", "زنی با نقابی نقره‌ای کنار آتشی بی‌دود نشسته؛ می‌گوید رازی از پادشاهِ گمشده می‌داند.", [
        ("🎭 نقابش را کنار بزن", [(35, "🗺 زیر نقاب، نقشه‌ای کهنه به تو سپرد: ردِ تاجِ پادشاهِ گمشده!", {"quest": "q_crown", "xp": 6}),
                                (35, "😶 چهره‌اش آینه‌ای بود و نفرین خودت را دید!", {"hp": -18}),
                                (30, "💨 در دودی سیاه محو شد و کیسه‌ای جا گذاشت.", {"coins": 0.6})]),
        ("🤝 به حرفش گوش بده", [(60, "🌙 قولی از تو گرفت و ناپدید شد؛ حس می‌کنی دوباره او را خواهی دید...", {"flag": "lady", "xp": 3}),
                               (40, "😈 فریبت داد و کیسه‌ات را برد!", {"coins": -0.5})]),
        ("🚶 دور شو", [(100, "از کنارش گذشتی؛ حس کردی نگاهش تا مدتی پشتت ماند.", {})])]),
    ("🔮 پیشگوی کولی", "پیرزنی با ورقه‌های رنگی ازت می‌خواهد فال بگیری؛ می‌گوید سرنوشت تو «نیمه‌روشن» است.", [
        ("🃏 فالت را بگیر", [(40, "🌅 ورقِ خورشید آمد! نیرویی تازه در رگ‌هایت دوید.", {"hp": 20, "xp": 8}),
                            (30, "🌑 ورقِ مرگ آمد... ولی پیرزن خندید: «این‌بار نه».", {"hp": -8, "xp": 6}),
                            (30, "🗝 ورقِ کلید آمد و راه گنجی را نشانت داد.", {"loot": 1})]),
        ("🪙 سکه بده و دعا بخواه", [(70, "🙏 دعایش گرم بود؛ حس خوشبختی می‌کنی.", {"coins": -0.3, "xp": 10}),
                                  (30, "✨ دعایش جواب داد و بختت باز شد!", {"loot": 1, "coins": -0.3})])]),
    ("🐺 گرگ سپید", "گرگی سپید و زخمی با چشمانی انسانی از میان بوته‌ها نگاهت می‌کند.", [
        ("🍖 غذایت را بده", [(65, "🐾 گرگ سرش را خم کرد و در تاریکی رفت. شاید دوباره ببینیش...", {"flag": "wolf", "xp": 4}),
                            (35, "🐺 غذا را گرفت و گریخت. حداقل سیر شد.", {"coins": -0.2})]),
        ("⚔️ حمله کن", [(45, "🩸 پوستش را کندی؛ افسانه‌ها می‌گویند چنین کاری شوم است.", {"coins": 1.2, "hp": -10}),
                       (55, "💥 تو را به زمین زد و با خنده‌ای انسانی رفت!", {"hp": -22})])]),
    ("📜 نقشه‌ی نیم‌سوخته", "لای شاخه‌ها نقشه‌ای نیم‌سوخته گیر کرده؛ علامت‌هایش به هیچ سرزمین شناخته‌شده‌ای نمی‌خورد.", [
        ("🔍 رمزش را بخوان", [(40, "🗝 رمز را فهمیدی: نشانه‌ی عهد زمزمه‌گر! مأموریتی مخفی آغاز شد.", {"quest": "q_whisper", "xp": 5}),
                             (35, "📚 چیز زیادی نفهمیدی اما دانشی تازه به دست آوردی.", {"xp": 12}),
                             (25, "🔥 نقشه در دستت آتش گرفت!", {"hp": -9})]),
        ("🧭 دنبال علامت‌ها برو", [(55, "💰 علامت‌ها به یک مخفیگاه رسید.", {"coins": 1.1, "loot": 1}),
                                  (45, "🌀 علامت‌ها تو را دور خودت چرخاند.", {"hp": -11})])]),
    ("⚖️ داور بی‌چهره", "شخصی بی‌چهره با ترازویی طلایی ایستاده: «قماری می‌کنی؟ هرچه بیشتر ببازی، بیشتر می‌بری... شاید.»", [
        ("🎲 همه‌چیز را بگذار", [(40, "🏆 ترازو به نفع تو سنگین شد!", {"coins": 2.4, "loot": 1}),
                                (60, "💸 ترازو دیگر سمتش رفت و غنیمت‌هایت را برد!", {"coins": -1.0, "hp": -8})]),
        ("🪙 کمی ریسک کن", [(55, "🙂 سود کوچکی بردی.", {"coins": 0.9}),
                           (45, "😅 ترازو بی‌رحم نبود؛ فقط کمی باختی.", {"coins": -0.3})]),
        ("🙅 قمار نمی‌کنم", [(100, "داور سر تکان داد: «عاقلانه... و کسل‌کننده.»", {"xp": 3})])]),
    ("🎪 بازارِ نیمه‌شب", "میان جاده، بازاری شبانه با فانوس‌های سبز برپاست؛ فروشنده‌ها هیچ‌کدام سایه ندارند.", [
        ("🛍 معامله کن", [(50, "🤝 یک یادگاری عجیب را ارزان خریدی!", {"coins": -0.4, "loot": 2}),
                         (30, "🪙 کالایی بدلی بود، ولی فروشنده سکه‌ای جبران کرد.", {"coins": 0.2}),
                         (20, "👻 پولت را گرفتند و بازار ناپدید شد.", {"coins": -0.7})]),
        ("🕵️ جیب‌بری کن", [(40, "🎯 کیسه‌ای زیر عبای فروشنده‌ای پیدا کردی!", {"coins": 1.6}),
                          (60, "🖐 دستی سرد مچت را گرفت!", {"hp": -20})])]),
    ("🩸 محراب فراموش‌شده", "محرابی سیاه میان درختان خمیده؛ روی سنگش جای‌خالی یک «نذر» دیده می‌شود.", [
        ("🩸 نذر کن (جان بده)", [(50, "🔥 محراب جان تو را گرفت و در عوض غنیمتی داد.", {"hp": -22, "loot": 2}),
                               (12, "🌈 محراب لرزید و گنجی از دورانی دیگر بیرون خزید...", {"hp": -22, "ultra": "adv_secret"}),
                               (38, "🌑 محراب فقط جانت را گرفت.", {"hp": -24})]),
        ("🙏 دعا بخوان", [(60, "🕊 آرامشی ناشناخته آمد.", {"hp": 14, "xp": 6}),
                         (40, "🌫 چیزی نشد.", {})]),
        ("🚶 دور شو", [(100, "محراب پشت سرت ماند و چیزی نگفت.", {})])]),
    # --- زنجیره‌ها (فقط وقتی پیامد قبلی انتخاب شده باشد) ---
    ("🎭 بازگشتِ بانوی نقاب‌دار", "همان بانو دوباره ظاهر شده؛ این‌بار نقابش را برداشته و تاجی شکسته در دست دارد.", [
        ("👑 تاج را بگیر", [(60, "🌟 «قولت را نگه داشتی.» بخشی از رازِ تاج را به تو سپرد.", {"quest": "q_crown", "loot": 1, "xp": 8}),
                           (40, "💰 تاج بدلی بود، اما پاداشت را داد.", {"coins": 1.6})]),
        ("🗡 تاج را بدزد", [(35, "😈 تاج را قاپیدی و گریختی!", {"coins": 2.2, "loot": 1}),
                           (65, "⚡ جادوی تاج، تو را پس زد!", {"hp": -26})])]),
    ("🐺 دوستِ دیرین", "همان گرگ سپید، این‌بار سالم و پرجلال، جلوی راه ایستاده و تو را به دنبال خودش می‌خواند.", [
        ("🐾 دنبالش برو", [(60, "🌟 تو را به غاری رساند که فقط خودش می‌شناخت!", {"loot": 2, "coins": 0.8, "relic": 1}),
                          (40, "🍖 لاشه‌ای نشانت داد و کاروانی غارت‌شده.", {"coins": 1.4})]),
        ("🙏 ازش تشکر کن", [(100, "🐺 زوزه‌ای کشید و زخم‌هایت را لیسید.", {"hp": 28, "xp": 6})])]),
    # --- مأموریت مخفی کاروان سایه‌ها ---
    ("🕯 کاروانِ سایه‌ها", "کاروانی بی‌صدا، با اسب‌هایی که سم ندارند، از میان مه می‌گذرد و کاروان‌سالارش تو را صدا می‌زند.", [
        ("🧳 همراهشان شو", [(45, "🌒 تا سپیده‌دم همراهشان رفتی و نقشه‌ی مسیرشان را گرفتی.", {"quest": "q_caravan", "xp": 8}),
                           (30, "💰 مزد همراهی را داد.", {"coins": 1.3}),
                           (25, "👻 ناگهان همه محو شدند و تو در مه ماندی.", {"hp": -13})]),
        ("🗡 بارشان را بزن", [(30, "😈 صندوقی از سایه به دستت افتاد!", {"loot": 2}),
                             (70, "🌑 سایه‌ها دورت حلقه زدند!", {"hp": -25})])]),
]
ADV_CHAIN = {"lady": _n0 + 7, "wolf": _n0 + 8}
ADV_CHAIN_IDX = set(ADV_CHAIN.values())
ADV_GENERIC_IDX = list(range(0, _n0)) + [_n0 + i for i in (0, 1, 2, 3, 4, 5, 6)]
ADV_ZONE_IDX = {2: [_n0 + 9], 4: [_n0 + 3], 6: [_n0 + 9, _n0 + 6], 1: [_n0 + 2], 3: [_n0 + 3, _n0 + 0], 5: [_n0 + 1, _n0 + 5]}
# 3) مأموریت‌های مخفی (پیشرفت در سفر جمع می‌شود و با پایان موفق سفر ثبت می‌شود؛ پاداش فقط یک‌بار)
ADV_QUESTS = {
    "q_crown": dict(name="ردِ تاجِ پادشاهِ گمشده", need=3, coins=6000, item="gu1", story="سه تکه‌ی رازِ تاج کنار هم نشست..."),
    "q_whisper": dict(name="عهدِ زمزمه‌گر", need=2, coins=4000, item=None, tier=5, story="زمزمه‌گرِ کهن عهدش را با تو بست."),
    "q_caravan": dict(name="کاروانِ سایه‌ها", need=2, coins=5000, item=None, tier=5, story="کاروانِ سایه‌ها تو را از خودشان دانست."),
}


def adv_ultra_try(run, u, zone, source, luck, lines):
    """یک قرعه‌ی Ultra؛ نتیجه در stats ذخیره می‌شود و در پایان سفر (حتی در صورت مرگ) به بازیکن تحویل می‌شود."""
    hit = ultra_roll(u["id"], u, source, luck, zone=zone["id"])
    if not hit:
        return False
    st = run["stats"]
    st.setdefault("ultra", []).append(hit[0])
    st.setdefault("ultra_f", []).append(1 if hit[1] else 0)
    lines.append("🌈 چیزی بسیار کمیاب در دستانت می‌درخشد... (در پایان سفر نمایان می‌شود)")
    return True


def adv_pick_event(zone, st):
    seen = st.setdefault("seen", [])
    pool = [i for i in ADV_ZONE_IDX.get(zone["id"], []) if i not in seen] if random.random() < 0.55 else []
    if not pool:
        pool = [i for i in ADV_GENERIC_IDX if i not in seen] or list(ADV_GENERIC_IDX)
    ev = random.choice(pool)
    seen.append(ev)
    return ev


def adv_trait_fx(uid, u, run, zone, node, won):
    """ویژگی دشمن‌های اختصاصی منطقه: زهرآگین، دزد و نگهبان گنج."""
    tr = ADV_TRAIT.get(node.get("name"))
    if tr == "venom" and not won:
        d = adv_dmg(uid, u, zone, random.randint(6, 12), adv_route_of(run)["dmg"])
        run["hp"] -= d
        return f"\n☠️ زهر در رگ‌هایت ماند: -{d} جان"
    if tr == "thief" and not won:
        s = int(run["coins"] * 0.2)
        run["coins"] -= s
        return f"\n🦝 در هیاهو، کیسه‌ات سبک‌تر شد: -{s:,} سکه" if s else ""
    if tr == "treasure" and won:
        return "\n💎 " + adv_roll(run, u, zone, adv_luck(uid, adv_route_of(run)["luck"], 0.15), 0.6)
    return ""


def adv_resolve_trap(uid, u, run, zone, arg):
    node, st = run["node"], run["stats"]
    route = adv_route_of(run)
    em, nm, _d = ADV_TRAPS[node["tr"]]
    cls = u["cls"]
    st["traps"] = st.get("traps", 0) + 1
    raw = random.randint(16, 30)
    skill = {"ninja": 0.25, "hunter": 0.20, "alchemist": 0.15, "mage": 0.15, "warrior": 0.0}.get(cls, 0.0)
    if arg == "d":
        ch = min(0.9, 0.5 + skill + race_mod(uid, "adv_win"))
        if random.random() < ch:
            run["xp"] += 3 + zone["id"]
            log = f"🛠 {em} {nm} را با دقت خنثی کردی!"
            if random.random() < 0.3:
                log += "\n" + adv_roll(run, u, zone, adv_luck(uid, route["luck"]), 0.5)
            else:
                c = int(zone["base"] * random.uniform(0.3, 0.7) * route["rw"])
                run["coins"] += c
                log += f"\n💰 +{c:,} سکه از مکانیزمش"
            return log
        d = adv_dmg(uid, u, zone, raw, route["dmg"])
        run["hp"] -= d
        return f"💥 {em} {nm} همان لحظه فعال شد!\n💔 -{d} جان"
    if arg == "e":
        ch = min(0.85, 0.40 + min(0.3, duel_power(u) / 120) + (0.1 if cls == "ninja" else 0.0))
        if random.random() < ch:
            run["xp"] += 2
            return f"💨 با یک جهش از {em} {nm} گذشتی."
        d = int(adv_dmg(uid, u, zone, raw, route["dmg"]) * 0.7)
        run["hp"] -= d
        return f"😖 جاخالی ناقص بود و {em} {nm} تو را خراشید.\n💔 -{d} جان"
    d = int(adv_dmg(uid, u, zone, raw, route["dmg"]) * 0.5)      # عبور با زور
    run["hp"] -= d
    log = f"🔨 {em} {nm} را شکستی و ضربه‌اش را به جان خریدی.\n💔 -{d} جان"
    if random.random() < 0.55:
        log += "\n🗝 پشت تله گنجی پنهان بود: " + adv_roll(run, u, zone, adv_luck(uid, route["luck"], 0.1), 0.6)
    return log


def adv_quest_finish(uid, st, lines):
    """ثبت پیشرفت مأموریت‌های مخفی؛ هر پاداش فقط یک‌بار (done=0 → 1 با rowcount) داده می‌شود."""
    got = []
    for q in st.get("qprog", []):
        d = ADV_QUESTS.get(q)
        if not d:
            continue
        db.execute("INSERT INTO v14_quests(user_id,quest,progress,done,ts) VALUES(?,?,1,0,?) "
                   "ON CONFLICT(user_id,quest) DO UPDATE SET progress=MIN(?, progress+1) WHERE done=0",
                   (uid, q, time.time(), d["need"]))
    for q in set(st.get("qprog", [])):
        d = ADV_QUESTS.get(q)
        row = db.execute("SELECT progress,done FROM v14_quests WHERE user_id=? AND quest=?", (uid, q)).fetchone() if d else None
        if not row:
            continue
        if row["done"]:
            continue
        if row["progress"] < d["need"]:
            lines.append(f"🗝 مأموریت مخفی «{d['name']}»: {row['progress']}/{d['need']}")
            continue
        if db.execute("UPDATE v14_quests SET done=1,ts=? WHERE user_id=? AND quest=? AND done=0", (time.time(), uid, q)).rowcount != 1:
            continue
        add_coins(uid, d["coins"])
        u = user_by_id(uid)
        txt = [f"🗝🌟 مأموریت مخفی «{d['name']}» کامل شد!", d["story"], f"💰 +{d['coins']:,} سکه"]
        if d.get("item"):
            if reward_once(uid, f"quest_{q}"):
                txt.append(grant_ultra(uid, d["item"], "quest"))
        else:
            key = roll_item(u, [0, 0, 0, 0, 1], 0.2)
            if key:
                txt.append("🎁 " + grant_loot_item(uid, key)[0])
        lines += [""] + txt


def adv_load(uid):
    r = db.execute("SELECT * FROM adventure_runs WHERE user_id=?", (uid,)).fetchone()
    if not r:
        return None
    run = dict(r)
    run["hp"], run["max_hp"] = int(run["hp"]), int(run["max_hp"])   # سفرهای قدیمی ممکنه HP اعشاری داشته باشن
    run["loot"] = json.loads(run["loot"] or "[]")
    run["stats"] = json.loads(run["stats"] or "{}")
    run["node"] = json.loads(run["node"]) if run["node"] else {}
    return run


def adv_save(run):
    db.execute("UPDATE adventure_runs SET zone=?, step=?, hp=?, max_hp=?, coins=?, xp=?, phase=?, node=?, loot=?, "
               "stats=?, ts=? WHERE user_id=?",
               (run["zone"], run["step"], run["hp"], run["max_hp"], run["coins"], run["xp"], run["phase"],
                json.dumps(run["node"], ensure_ascii=False), json.dumps(run["loot"]),
                json.dumps(run["stats"], ensure_ascii=False), run["ts"], run["user_id"]))


def adv_zone_of(run):
    return ZONES[run["zone"] - 1]


def adv_route_of(run):
    return ROUTES.get(run["node"].get("route", "unknown"), ROUTES["unknown"])


def adv_win_chance(uid, u, enemy_power, extra=0.0):
    c = (0.46 + (duel_power(u) - enemy_power) * 0.010 + race_mod(uid, "adv_win")
         + (pet_bonus(uid, "luck") + fal_bonus(uid, "luck")) / 100 + extra)
    return max(0.12, min(0.88, c))


def adv_dmg(uid, u, zone, raw, mult=1.0):
    armor = best_power(uid, "armor")
    red = min(0.75, armor / 200 + (0.05 if u["cls"] == "warrior" else 0) + race_mod(uid, "def")
              + pet_bonus(uid, "defense") / 100)
    return max(0, int(raw * (1 + (zone["id"] - 1) * 0.3) * mult * (1 - red)))


def adv_luck(uid, route_luck, extra=0.0):
    return route_luck + race_mod(uid, "rare") + extra


def adv_roll(run, u, zone, luck, item_bias=0.22):
    """یه قرعه‌ی غنیمت: آیتم متناسب با لول/کلاس یا سکه. متن نتیجه رو برمی‌گردونه."""
    if random.random() < item_bias:
        key = roll_item(u, LOOT_W[zone["id"]], luck)
        if key:
            run["loot"].append(key)
            return f"🎁 {rarity_label(key)} {ITEMS[key][0]}"
    amt = int(zone["base"] * random.uniform(0.4, 1.0))
    run["coins"] += amt
    return f"💰 +{amt:,} سکه"


def adv_apply(run, u, zone, eff):
    """اثر یه رویداد/نتیجه رو روی سفر اعمال می‌کنه و خطوط گزارش رو برمی‌گردونه."""
    uid = u["id"]
    route = adv_route_of(run)
    lines = []
    if "coins" in eff:
        amt = int(zone["base"] * eff["coins"] * route["rw"] * random.uniform(0.85, 1.15))
        if amt < 0:
            amt = -min(run["coins"], -amt)
        run["coins"] += amt
        if amt:
            lines.append(f"💰 {amt:+,} سکه")
    if "hp" in eff:
        if eff["hp"] < 0:
            d = adv_dmg(uid, u, zone, -eff["hp"], route["dmg"])
            run["hp"] -= d
            lines.append(f"💔 -{d} جان")
        else:
            heal = min(eff["hp"], run["max_hp"] - run["hp"])
            run["hp"] += heal
            lines.append(f"💚 +{heal} جان")
    if "xp" in eff:
        run["xp"] += eff["xp"]
        lines.append(f"✨ +{eff['xp']} XP")
    if "flag" in eff:
        run["stats"].setdefault("flags", []).append(eff["flag"])
    if "quest" in eff:
        run["stats"].setdefault("qprog", []).append(eff["quest"])
        lines.append("🗝 رازی در دفتر سفرت ثبت شد... (مأموریت مخفی)")
    if eff.get("relic") and zone["relic"] not in run["loot"]:
        run["loot"].append(zone["relic"])
        lines.append(f"🌟 غنیمت ویژه‌ی منطقه: {rarity_label(zone['relic'])} {ITEMS[zone['relic']][0]}")
    if "ultra" in eff:
        adv_ultra_try(run, u, zone, eff["ultra"], adv_luck(uid, route["luck"]), lines)
    for _ in range(eff.get("loot", 0)):
        lines.append(adv_roll(run, u, zone, adv_luck(uid, route["luck"]), 0.35))
    return lines


def adv_make_node(uid, u, zone, route_key, run=None):
    r = ROUTES[route_key]
    st = run["stats"] if run is not None else {}
    # پیامدِ انتخاب‌های قبلی (مثلاً کمک به گرگ یا بانوی نقاب‌دار) ممکن است در همین سفر برگردد
    pend = [f for f in st.get("flags", []) if f in ADV_CHAIN and f not in st.get("chain_done", [])]
    if pend and random.random() < 0.75:
        st.setdefault("chain_done", []).append(pend[0])
        return {"route": route_key, "kind": "event", "ev": ADV_CHAIN[pend[0]]}
    kind = random.choices(["enemy", "event", "chest"], r["w"])[0]
    node = {"route": route_key, "kind": kind}
    if route_key == "unknown" and random.random() < 0.3:
        kind = node["kind"] = random.choice(["enemy", "chest"])
        node["wild"] = True
    if kind == "enemy":
        em, nm, mult = random.choice(zone["enemies"])
        elite_p = 0.10 + (0.15 if route_key == "risky" else 0.05 if route_key == "unknown" else 0)
        elite = random.random() < elite_p or (node.get("wild") and random.random() < 0.5)
        node.update(emoji=em, name=nm, elite=bool(elite),
                    power=round(zone["power"] * 1.24 * mult * r["pw"] * (1.62 if elite else 1.0), 1))
    elif kind == "event":
        if random.random() < ADV_TRAP_P.get(route_key, 0.1):
            node["kind"] = "trap"
            node["tr"] = random.randrange(len(ADV_TRAPS))
        else:
            node["ev"] = adv_pick_event(zone, st)
    else:
        w = [60, 28, 10 + int(10 * r["luck"]), 2 + int(5 * r["luck"]), 0.5 + 2.5 * r["luck"]]
        if node.get("wild"):
            w = [30, 30, 30, 10, 3]
        node["tier"] = random.choices([1, 2, 3, 4, 5], w)[0]
    return node


def adv_make_final(zone, run=None):
    routes = run["stats"].get("routes", {}) if run is not None else {}
    zid = zone["id"]
    if routes.get("risky", 0) >= 2:           # مسیر پرخطر → باس قله‌ی خشم
        em, nm = ZONE_APEX[zid]
        return {"route": "risky", "kind": "boss", "emoji": em, "name": nm, "variant": "apex",
                "power": round(zone["power"] * 1.32 * 1.3, 1)}
    if routes.get("unknown", 0) >= 2 and random.random() < 0.5:   # مسیر ناشناخته → باس مخفی
        em, nm = ZONE_SECRET[zid]
        return {"route": "unknown", "kind": "boss", "emoji": em, "name": nm, "variant": "secret",
                "power": round(zone["power"] * 1.32 * 1.15, 1)}
    if random.random() < 0.6:
        em, nm, mult = zone["boss"]
        return {"route": "unknown", "kind": "boss", "emoji": em, "name": nm, "power": round(zone["power"] * mult * 1.32, 1)}
    return {"route": "unknown", "kind": "vault"}


def adv_hp_bar(run):
    return f"❤️ {max(0, run['hp'])}/{run['max_hp']} {bar(max(0, run['hp']), run['max_hp'], 8)}"


def adv_zone_menu(u):
    uid, lvl = u["id"], level_of(u["xp"])
    left = cd_left(u, "last_adv", ADVENTURE_COOLDOWN)
    prog = {r["zone"]: r for r in db.execute("SELECT * FROM zone_progress WHERE user_id=?", (uid,))}
    lines = ["⚔️ ماجراجویی — آزمون شجاعت و بقا", "━━━━━━━━━━━━━━",
             "هر سفر چهار مرحله دارد؛ سه برخورد سرنوشت‌ساز و یک آزمون نهایی.",
             "⚠️ دشمنان و باس‌ها قدرتمندتر شده‌اند؛ زره، مهارت کلاس و معجون‌ها را جدی بگیر.",
             "☠️ شکست، بخشی از سکه‌های سفر را از بین می‌برد؛ بازگشت به‌موقع هم یک تصمیم قهرمانانه است.", ""]
    if left > 0:
        lines += [f"⏳ سفر بعدی: {fmt_time(left)} دیگه", ""]
    rows = []
    for z in ZONES:
        p = prog.get(z["id"])
        mark = f" ✅×{p['clears']}" if p and p["clears"] else ""
        if lvl >= z["lvl"] or is_admin(uid):
            lines.append(f"{z['emoji']} {z['name']} — لول {z['lvl']}+ {'⭐' * z['id']}{mark}")
            rows.append([Btn(f"{z['emoji']} {z['name']}", f"ad:{uid}:z:{z['id']}")])
        else:
            lines.append(f"🔒 {z['name']} — با لول {z['lvl']} باز می‌شه")
    lines += ["", "🧭 «اکتشاف» = مأموریت‌های منطقه‌ای و پاداش‌هاشون"]
    return "\n".join(lines), Markup(rows)


def adv_view(run, u):
    zone = adv_zone_of(run)
    node = run["node"]
    clinic_level = run.get("stats", {}).get("clinic_level", 0)
    clinic_note = f"\n🏥 درمانگاه شهر: +{clinic_level * 2} جان آغازین" if clinic_level else ""
    head = (f"{zone['emoji']} {zone['name']} — مرحله {run['step']}/4\n{adv_hp_bar(run)}\n"
            f"💰 غنیمت: {run['coins']:,}   🎁 آیتم: {len(run['loot'])}{clinic_note}")
    last = run["stats"].get("last", "")
    if last:
        head += "\n━━━━━━━━━━━━━━\n" + last
    uid = run["user_id"]
    head += "\n━━━━━━━━━━━━━━\n"
    rows = []
    if run["phase"] == "route":
        text = head + f"📍 {zone['story']}\nکدوم مسیر رو انتخاب می‌کنی؟\n"
        for k, r in ROUTES.items():
            text += f"\n{r['emoji']} {r['name']}: {r['desc']}"
            rows.append([Btn(f"{r['emoji']} {r['name']}", f"ad:{uid}:r:{k}")])
        rows.append([Btn("🏳 بازگشت با غنیمت", f"ad:{uid}:q:x")])
    elif node.get("kind") == "enemy":
        ch = int(adv_win_chance(uid, u, node["power"]) * 100)
        tag = (" ⭐ نخبه" if node["elite"] else "") + (" • " + ADV_TRAIT_TEXT[ADV_TRAIT[node["name"]]] if node["name"] in ADV_TRAIT else "")
        text = (head + f"⚔️ {node['emoji']} {node['name']}{tag} سر راهته!\n💪 قدرت دشمن: {node['power']:.0f} • قدرت تو: {duel_power(u):.0f}\n"
                f"🎯 شانس پیروزی در نبرد: {ch}٪")
        rows = [[Btn("⚔️ نبرد", f"ad:{uid}:n:f"), Btn("🕵️ دزدکی", f"ad:{uid}:n:s")],
                [Btn("🏃 فرار", f"ad:{uid}:n:x")]]
    elif node.get("kind") == "trap":
        em, nm, desc = ADV_TRAPS[node["tr"]]
        text = head + f"⚠️ {em} تله: {nm}\n{desc}\nچطور از آن می‌گذری؟"
        rows = [[Btn("🛠 خنثی‌سازی", f"ad:{uid}:t:d"), Btn("💨 جاخالی", f"ad:{uid}:t:e")],
                [Btn("🔨 عبور با زور (ریسک/غنیمت)", f"ad:{uid}:t:b")]]
    elif node.get("kind") == "event":
        t, d, choices = ADV_EVENTS[node["ev"]]
        text = head + f"{t}\n{d}"
        rows = [[Btn(lb, f"ad:{uid}:e:{i}")] for i, (lb, _o) in enumerate(choices)]
    elif node.get("kind") == "chest":
        text = (head + f"{ADV_CHEST_NAMES[node['tier']]} پیدا کردی!\n"
                "🔓 باز کردن با احتیاط امنه؛ شکستنش پرخطره ولی غنیمت بهتری داره.")
        rows = [[Btn("🔓 با احتیاط باز کن", f"ad:{uid}:c:o"), Btn("🔨 بشکن", f"ad:{uid}:c:b")],
                [Btn("↪️ بی‌خیالش", f"ad:{uid}:c:x")]]
    elif node.get("kind") == "boss":
        ch = int(adv_win_chance(uid, u, node["power"]) * 100)
        text = (head + f"{ADV_VARIANT_LABEL.get(node.get('variant', ''), '👑 باس منطقه')}: {node['emoji']} {node['name']}!\n💪 قدرت: {node['power']:.0f} • قدرت تو: {duel_power(u):.0f}\n"
                f"🎯 شانس پیروزی: {ch}٪ (تاکتیکی: {max(15, ch - 8)}٪ با آسیب کمتر)")
        rows = [[Btn("⚔️ نبرد تمام‌عیار", f"ad:{uid}:b:a"), Btn("🛡 تاکتیکی", f"ad:{uid}:b:t")],
                [Btn("🏳 بازگشت با غنیمت", f"ad:{uid}:q:x")]]
    else:
        text = head + "🏛 به یه گنجینه‌ی باستانی رسیدی! سنگ‌های قفل‌شده‌ی در رو چطور باز می‌کنی؟"
        rows = [[Btn("🗝 باز کن", f"ad:{uid}:v:o"), Btn("🔨 قفل رو بشکن (ریسک)", f"ad:{uid}:v:p")],
                [Btn("🏳 بازگشت با غنیمت", f"ad:{uid}:q:x")]]
    if adv_skill_applicable(run, u):
        sk = SKILLS[u["cls"]]
        rows.insert(0, [Btn(f"{sk[0]} {sk[1]} (یک‌بار در سفر)", f"ad:{uid}:k:x")])
    return text, Markup(rows)


def adv_start(uid, u, zone_id, chat_id=0):
    try:
        zid = int(zone_id)
    except ValueError:
        return {"kind": "alert", "text": "منطقه نامعتبره."}
    if not 1 <= zid <= len(ZONES):
        return {"kind": "alert", "text": "منطقه نامعتبره."}
    zone = ZONES[zid - 1]
    if level_of(u["xp"]) < zone["lvl"] and not is_admin(uid):
        return {"kind": "alert", "text": f"این منطقه از لول {zone['lvl']} باز می‌شه."}
    old = adv_load(uid)
    if old and time.time() - old["ts"] <= ADV_TTL:
        text, kb = adv_view(old, u)
        return {"kind": "view", "text": "🗺 یه سفر نیمه‌کاره داری؛ ادامه بده:\n\n" + text, "kb": kb}
    if old:
        db.execute("DELETE FROM adventure_runs WHERE user_id=?", (uid,))
    left = cd_left(u, "last_adv", ADVENTURE_COOLDOWN)
    if left > 0:
        return {"kind": "alert", "text": f"⏳ {fmt_time(left)} دیگه می‌تونی بری ماجراجویی."}
    clinic = city_building_level(chat_id, "درمانگاه") if chat_id else 0
    max_hp = int(82 + level_of(u["xp"]) * 2.7 + best_power(uid, "armor") + clinic * 2)
    set_time(uid, "last_adv")
    db.execute("INSERT INTO adventure_runs(user_id, zone, step, hp, max_hp, phase, ts) VALUES(?,?,1,?,?,'route',?)",
               (uid, zid, max_hp, max_hp, time.time()))
    run = adv_load(uid)
    run["stats"]["city_chat_id"] = int(chat_id or 0)
    run["stats"]["clinic_level"] = clinic
    adv_save(run)
    text, kb = adv_view(run, u)
    return {"kind": "view", "text": text, "kb": kb}


def adv_revive(uid, u, run):
    """اگه جان تموم شده، معجون مصرف می‌کنه. متن برمی‌گردونه یا None (مرگ قطعی)."""
    if run["hp"] > 0:
        return ""
    if qty(uid, "potion2") > 0:
        use_one(uid, "potion2")
        run["hp"] = min(run["max_hp"], 75 if u["cls"] == "alchemist" else 60)
        return f"\n🧪✨ معجون بزرگ خوردی و برگشتی! (جان: {run['hp']})"
    if qty(uid, "potion") > 0:
        use_one(uid, "potion")
        run["hp"] = min(run["max_hp"], 40 if u["cls"] == "alchemist" else 25)
        return f"\n🧪 معجون خوردی و از مرگ نجات پیدا کردی! (جان: {run['hp']})"
    return None


def adv_finish(uid, u, run, outcome, chat_id):
    """outcome: complete | retreat | defeat. غنیمت رو تحویل می‌ده و گزارش کامل سفر رو می‌سازه."""
    zone = adv_zone_of(run)
    zid = zone["id"]
    st = run["stats"]
    db.execute("DELETE FROM adventure_runs WHERE user_id=?", (uid,))
    lines = [f"{zone['emoji']} گزارش سفر به {zone['name']}", "━━━━━━━━━━━━━━"]
    best_tier = 0
    if outcome == "defeat":
        penalty = min(u["coins"], int(zone["base"] * 1.5))
        add_coins(uid, -penalty)
        xp, note = grant_xp(uid, 3 + zid)
        lines += ["💀 جانت تموم شد و غنیمت سفر از دست رفت.",
                  f"💸 -{penalty:,} سکه خسارت", f"✨ +{xp} XP{note}",
                  "💡 معجون و زره بیشتر، شانس زنده‌موندنت رو بالا می‌بره."]
    else:
        mult = (reward_mult(uid) * season_perk("adv_coins") * race_mod(uid, "adv_loot") * event_mult()[0]
                * (1 + (pet_bonus(uid, "loot") + fal_bonus(uid, "loot")) / 100))
        coins = int(run["coins"] * mult)
        add_coins(uid, coins)
        base_xp = 8 + 4 * zid + st.get("kills", 0) * 3 + (zid * 6 if st.get("boss") else 0) + run["xp"]
        xp, note = grant_xp(uid, base_xp)
        lines.append(f"{'🏆 سفر کامل شد!' if outcome == 'complete' else '🏳 با غنیمت برگشتی.'}")
        lines.append(f"⚔️ دشمن شکست‌خورده: {st.get('kills', 0)}" + (f" (⭐ نخبه: {st['elites']})" if st.get("elites") else "")
                     + f" • 🎲 رویداد: {st.get('events', 0)} • 📦 صندوق: {st.get('chests', 0)}")
        if st.get("boss"):
            lines.append("👑 باس منطقه رو شکست دادی!")
        lines.append(f"💰 +{coins:,} سکه   ✨ +{xp} XP{note}")
        found = []
        for key in run["loot"]:
            text, t = grant_loot_item(uid, key)
            best_tier = max(best_tier, t)
            found.append(text)
            if t >= 4:
                found.append("   🌟✨ یه یافته‌ی " + ("افسانه‌ای" if t == 5 else "حماسی") + " نصیبت شد!")
        if found:
            lines += ["", "🎁 غنیمت‌ها:"] + found
        if outcome == "complete":
            row = db.execute("SELECT clears, boss_kills FROM zone_progress WHERE user_id=? AND zone=?", (uid, zid)).fetchone()
            first_clear = not row or row["clears"] == 0
            first_boss = st.get("boss") and (not row or row["boss_kills"] == 0)
            db.execute("INSERT INTO zone_progress(user_id, zone, clears, boss_kills) VALUES(?,?,1,?) "
                       "ON CONFLICT(user_id, zone) DO UPDATE SET clears=clears+1, boss_kills=boss_kills+?",
                       (uid, zid, 1 if st.get("boss") else 0, 1 if st.get("boss") else 0))
            fame = zid + (zid * 5 if st.get("boss") else 0)
            extra = []
            if first_clear:
                add_coins(uid, zid * 400)
                fame += zid * 10
                extra.append(f"🧭 اولین اکتشاف کامل {zone['name']}: +{zid * 400:,} سکه")
            if first_boss:
                add_coins(uid, zid * 800)
                fame += zid * 15
                extra.append(f"👑 اولین باس {zone['name']}: +{zid * 800:,} سکه")
            add_fame(uid, fame)
            war_add(uid, zid + (5 if st.get("boss") else 0))
            lines += [""] + extra + [f"🌠 +{fame} شهرت"]
        if st.get("boss"):
            db.execute("UPDATE users SET adv_boss_kills=adv_boss_kills+1 WHERE id=?", (uid,))
    if st.get("chests"):
        db.execute("UPDATE users SET adv_chests=adv_chests+? WHERE id=?", (st["chests"], uid))
    db.execute("UPDATE users SET adv_count=adv_count+1 WHERE id=?", (uid,))
    bump(uid, "adv")
    chat_score(chat_id, 1 if outcome == "defeat" else 3 + zid)
    ult = [grant_ultra(uid, k, "adventure", bool(f)) for k, f in zip(st.get("ultra", []), st.get("ultra_f", []))]
    if outcome != "defeat":
        adv_quest_finish(uid, st, lines)
    if ult:
        lines += [""] + ult
        best_tier = max(best_tier, 6)
    return {"kind": "end", "text": "\n".join(lines), "tier": best_tier, "outcome": outcome}


def adv_after_node(uid, u, run, log, chat_id):
    """بعد از حل یه گره: مرگ؟ مرحله‌ی بعد؟ پایان؟"""
    rv = adv_revive(uid, u, run)
    if rv is None:
        run["stats"]["last"] = log
        return adv_finish(uid, u, run, "defeat", chat_id)
    log += rv
    zone = adv_zone_of(run)
    run["stats"]["last"] = log
    if run["step"] >= 4:
        return adv_finish(uid, u, run, "complete" if run["stats"].get("done_final") else "retreat", chat_id)
    run["step"] += 1
    if run["step"] == 4:
        run["phase"], run["node"] = "final", adv_make_final(zone, run)
    else:
        run["phase"], run["node"] = "route", {}
    run["ts"] = time.time()
    adv_save(run)
    text, kb = adv_view(run, u)
    return {"kind": "view", "text": text, "kb": kb}


# ---------- مهارت فعال هر کلاس (هر سفر یک‌بار) ----------
SKILLS = {
    "warrior": ("🛡", "فریاد جنگجو", "در نبرد و باس: +۳۰٪ شانس پیروزی و نصف‌شدن خسارت"),
    "mage": ("🔮", "انفجار آرکان", "دشمن عادی رو بی‌درنگ و بی‌آسیب نابود می‌کنه؛ روی نخبه و باس +۳۵٪ شانس"),
    "hunter": ("🏹", "شکار دقیق", "در نبرد: +۱۵٪ شانس، پاداش دوبرابر و یه قرعه‌ی غنیمت تضمینی"),
    "ninja": ("🥷", "گام سایه", "دشمن: عبور بی‌آسیب با ۷۰٪ غنیمت • باس: +۱۵٪ شانس • صندوق: شکستن بدون تله"),
    "alchemist": ("⚗️", "اکسیر شفابخش", "هر لحظه از سفر ۴۵٪ جان کامل رو برمی‌گردونه"),
}
_BOSS_SKILL_BONUS = {"warrior": 0.25, "mage": 0.30, "hunter": 0.12, "ninja": 0.15}


def adv_skill_applicable(run, u):
    """آیا الان دکمه‌ی مهارت کلاس باید نمایش داده بشه؟"""
    cls = u["cls"]
    if cls not in SKILLS or run["stats"].get("skill"):
        return False
    if cls == "alchemist":
        return run["hp"] < run["max_hp"]
    kind, phase = run["node"].get("kind"), run["phase"]
    if phase == "node" and kind == "enemy":
        return True
    if phase == "final" and kind == "boss":
        return True
    return phase == "node" and kind == "chest" and cls == "ninja"


def adv_resolve_enemy(uid, u, run, zone, arg, skill=False):
    node, route = run["node"], adv_route_of(run)
    st = run["stats"]
    k0 = st.get("kills", 0)
    base, rw = zone["base"], route["rw"]
    elite = node.get("elite")
    name = f"{node['emoji']} {node['name']}"
    luck = adv_luck(uid, route["luck"], 0.3 if elite else 0)
    cls = u["cls"]
    if arg == "f":
        extra, dmg_mult, coin_mult, force_loot, force_win = 0.0, 1.0, 1.0, False, False
        if skill:
            if cls == "warrior":
                extra, dmg_mult = 0.30, 0.5
            elif cls == "mage":
                if elite:
                    extra = 0.35
                else:
                    force_win, dmg_mult = True, 0.0
            elif cls == "hunter":
                extra, coin_mult, force_loot = 0.15, 2.0, True
            elif cls == "ninja":
                force_win, dmg_mult, coin_mult = True, 0.0, 0.7
        tag = f"{SKILLS[cls][0]} {SKILLS[cls][1]}!\n" if skill and cls in SKILLS else ""
        if force_win or random.random() < adv_win_chance(uid, u, node["power"], extra):
            coins = int(base * random.uniform(0.6, 1.3) * rw * (1.7 if elite else 1.0) * coin_mult)
            run["coins"] += coins
            run["xp"] += 3 + zone["id"] + (3 if elite else 0)
            st["kills"] = st.get("kills", 0) + 1
            if elite:
                st["elites"] = st.get("elites", 0) + 1
            d = int(adv_dmg(uid, u, zone, random.randint(2, 9), route["dmg"]) * dmg_mult)
            run["hp"] -= d
            log = tag + f"⚔️ {name} رو شکست دادی!\n💰 +{coins:,} سکه • 💔 -{d} جان"
            if force_loot or random.random() < (0.75 if elite else 0.30):
                log += "\n" + adv_roll(run, u, zone, luck, 0.5)
        else:
            d = int(adv_dmg(uid, u, zone, random.randint(18, 36) * (1.4 if elite else 1.0), route["dmg"]) * dmg_mult)
            run["hp"] -= d
            log = tag + f"💥 {name} شکستت داد و غنیمتی نصیبت نشد.\n💔 -{d} جان"
    elif arg == "s":
        ratio = node["power"] / max(1.0, zone["power"])
        ch = max(0.4, min(0.9, 0.85 - (ratio - 1) * 0.4 + race_mod(uid, "adv_win")))
        if random.random() < ch:
            coins = int(base * random.uniform(0.25, 0.5) * rw)
            run["coins"] += coins
            run["xp"] += 1
            d = adv_dmg(uid, u, zone, random.randint(0, 4), route["dmg"])
            run["hp"] -= d
            log = f"🕵️ بی‌صدا از کنار {name} رد شدی و یه چیزی پیدا کردی.\n💰 +{coins:,} سکه" + (f" • 💔 -{d} جان" if d else "")
            if random.random() < 0.15:
                log += "\n" + adv_roll(run, u, zone, luck, 0.3)
        else:
            d = adv_dmg(uid, u, zone, random.randint(11, 24), route["dmg"])
            run["hp"] -= d
            log = f"👀 {name} دیدت و غافلگیرت کرد!\n💔 -{d} جان"
    else:
        if random.random() < 0.2:
            d = adv_dmg(uid, u, zone, random.randint(4, 10), route["dmg"])
            run["hp"] -= d
            log = f"🏃 فرار کردی ولی {name} ضربه‌ای بهت زد.\n💔 -{d} جان"
        else:
            log = f"🏃 از دست {name} سالم فرار کردی."
    if arg == "f":
        log += adv_trait_fx(uid, u, run, zone, node, st.get("kills", 0) > k0)
    return log


def adv_resolve_chest(uid, u, run, zone, arg, skill=False):
    node, route = run["node"], adv_route_of(run)
    st = run["stats"]
    tier = node["tier"]
    name = ADV_CHEST_NAMES[tier]
    if arg == "x":
        return f"↪️ {name} رو جا گذاشتی."
    risky = arg == "b"
    st["chests"] = st.get("chests", 0) + 1
    lines = []
    if skill:
        lines.append(f"{SKILLS['ninja'][0]} {SKILLS['ninja'][1]}! قفل بی‌صدا شکست؛ تله‌ای فعال نشد.")
    elif random.random() < (0.30 if risky else 0.10):
        d = adv_dmg(uid, u, zone, random.randint(14, 28) if risky else random.randint(6, 14), route["dmg"])
        run["hp"] -= d
        lines.append(f"💣 تله فعال شد! 💔 -{d} جان")
    coins = int(zone["base"] * (0.6 + 0.5 * tier) * random.uniform(0.8, 1.2) * route["rw"] * (1.3 if risky else 1.0))
    run["coins"] += coins
    lines.append(f"💰 +{coins:,} سکه")
    luck = adv_luck(uid, route["luck"], 0.2 if risky else 0)
    if tier >= 5:                      # صندوق افسانه‌ای: Pity برای Legendary + قرعه‌ی Ultra
        for _ in range(2):
            key = chest_legend_roll(uid, u, luck)
            if key:
                run["loot"].append(key)
                lines.append(f"🎁 {rarity_label(key)} {ITEMS[key][0]}")
        adv_ultra_try(run, u, zone, "chest5", luck, lines)
    for _ in range(tier + (1 if risky else 0)):
        lines.append(adv_roll(run, u, zone, luck, 0.30))
    return f"{name} باز شد!\n" + "\n".join(lines)


def adv_resolve_final(uid, u, run, zone, act, arg, skill=False):
    node, st = run["node"], run["stats"]
    luck = adv_luck(uid, 0.15)
    cls = u["cls"]
    if act == "b":
        extra = -0.08 if arg == "t" else 0.0
        dmg_mult = 0.6 if arg == "t" else 1.0
        tag = ""
        if skill and cls in _BOSS_SKILL_BONUS:
            extra += _BOSS_SKILL_BONUS[cls]
            if cls in ("warrior", "ninja"):
                dmg_mult *= 0.5
            tag = f"{SKILLS[cls][0]} {SKILLS[cls][1]}!\n"
        ch = adv_win_chance(uid, u, node["power"], extra)
        name = f"{node['emoji']} {node['name']}"
        if random.random() < ch:
            coins = int(zone["base"] * random.uniform(2.8, 3.6))
            run["coins"] += coins
            run["xp"] += 10 + zone["id"] * 5
            st["boss"] = 1
            st["done_final"] = 1
            d = int(adv_dmg(uid, u, zone, random.randint(8, 18)) * dmg_mult)
            run["hp"] -= d
            lines = [tag + f"👑 {name} رو شکست دادی!", f"💰 +{coins:,} سکه • 💔 -{d} جان"]
            for _ in range(2 + (1 if skill and cls == "hunter" else 0)):
                lines.append(adv_roll(run, u, zone, luck + 0.15, 0.4))
            if random.random() < min(0.35, 0.18 + luck / 10):
                run["loot"].append(zone["relic"])
                lines.append(f"🌟 غنیمت ویژه‌ی منطقه: {rarity_label(zone['relic'])} {ITEMS[zone['relic']][0]}")
            var = node.get("variant", "")
            if var == "apex":
                extra = int(coins * 0.5)
                run["coins"] += extra
                lines.append(f"🔥 پاداش قله‌ی خشم: +{extra:,} سکه")
                lines.append(adv_roll(run, u, zone, luck + 0.25, 0.7))
            if var == "secret" and zone["relic"] not in run["loot"]:
                run["loot"].append(zone["relic"])
                lines.append(f"🌌 گنجینه‌ی مخفی: {rarity_label(zone['relic'])} {ITEMS[zone['relic']][0]}")
            adv_ultra_try(run, u, zone, {"apex": "adv_apex", "secret": "adv_secret"}.get(var, "adv_boss"), luck, lines)
            return "\n".join(lines)
        d = int(adv_dmg(uid, u, zone, random.randint(28, 50)) * dmg_mult)
        run["hp"] -= d
        run["coins"] = int(run["coins"] * 0.6)
        return tag + f"💥 {name} خیلی قوی بود و عقب‌نشینی کردی!\n💔 -{d} جان • 💸 ۴۰٪ غنیمت پولی از دست رفت"
    # گنجینه
    st["done_final"] = 1
    st["chests"] = st.get("chests", 0) + 1
    pick = arg == "p"
    lines = ["🏛 گنجینه‌ی باستانی باز شد!"]
    if pick and random.random() < 0.25:
        d = adv_dmg(uid, u, zone, random.randint(14, 30))
        run["hp"] -= d
        lines.append(f"💣 تله‌ی قفل فعال شد! 💔 -{d} جان")
    coins = int(zone["base"] * random.uniform(1.8, 2.6) * (1.4 if pick else 1.0))
    run["coins"] += coins
    lines.append(f"💰 +{coins:,} سکه")
    for _ in range(3 if pick else 2):
        lines.append(adv_roll(run, u, zone, luck + (0.2 if pick else 0.1), 0.35))
    adv_ultra_try(run, u, zone, "vault", luck, lines)
    return "\n".join(lines)


def adv_action(uid, act, arg, chat_id):
    with tx():
        u = user_by_id(uid)
        if act == "z":
            return adv_start(uid, u, arg, chat_id)
        run = adv_load(uid)
        if not run:
            return {"kind": "alert", "text": "سفر فعالی نداری؛ «ماجراجویی» رو بزن."}
        if time.time() - run["ts"] > ADV_TTL:
            db.execute("DELETE FROM adventure_runs WHERE user_id=?", (uid,))
            return {"kind": "alert", "text": "این سفر منقضی شد؛ دوباره «ماجراجویی» رو بزن."}
        zone = adv_zone_of(run)
        phase, node = run["phase"], run["node"]
        if act == "q" and phase in ("route", "final"):
            return adv_finish(uid, u, run, "retreat", chat_id)
        if act == "r" and phase == "route" and arg in ROUTES:
            rt = run["stats"].setdefault("routes", {})
            rt[arg] = rt.get(arg, 0) + 1
            run["node"] = adv_make_node(uid, u, zone, arg, run)
            run["phase"] = "node"
            run["stats"]["last"] = random.choice(ZONE_ATMOS[zone["id"]])
            run["ts"] = time.time()
            adv_save(run)
            text, kb = adv_view(run, u)
            return {"kind": "view", "text": text, "kb": kb}
        if act == "k":
            cls = u["cls"]
            if cls not in SKILLS:
                return {"kind": "alert", "text": "کلاس تو مهارت فعالی نداره."}
            if run["stats"].get("skill"):
                return {"kind": "alert", "text": "مهارتت رو توی این سفر قبلاً استفاده کردی."}
            sk = SKILLS[cls]
            if cls == "alchemist":
                heal = min(int(run["max_hp"] * 0.45), run["max_hp"] - run["hp"])
                if heal <= 0:
                    return {"kind": "alert", "text": "جانت پره؛ الان لازم نیست."}
                run["stats"]["skill"] = 1
                run["hp"] += heal
                run["stats"]["last"] = f"{sk[0]} {sk[1]}!\n💚 +{heal} جان"
                adv_save(run)
                text, kb = adv_view(run, u)
                return {"kind": "view", "text": text, "kb": kb}
            if phase == "node" and node.get("kind") == "enemy":
                run["stats"]["skill"] = 1
                log = adv_resolve_enemy(uid, u, run, zone, "f", skill=True)
            elif phase == "node" and node.get("kind") == "chest" and cls == "ninja":
                run["stats"]["skill"] = 1
                log = adv_resolve_chest(uid, u, run, zone, "b", skill=True)
            elif phase == "final" and node.get("kind") == "boss":
                run["stats"]["skill"] = 1
                log = adv_resolve_final(uid, u, run, zone, "b", "a", skill=True)
                run["step"] = 4
            else:
                return {"kind": "alert", "text": f"مهارت «{sk[1]}» اینجا کاربرد نداره."}
            return adv_after_node(uid, u, run, log, chat_id)
        if phase == "node" and act == "n" and node.get("kind") == "enemy" and arg in ("f", "s", "x"):
            log = adv_resolve_enemy(uid, u, run, zone, arg)
        elif phase == "node" and act == "e" and node.get("kind") == "event" and arg.isdigit() \
                and int(arg) < len(ADV_EVENTS[node["ev"]][2]):
            title, _d, choices = ADV_EVENTS[node["ev"]]
            outs = choices[int(arg)][1]
            _w, text_o, eff = random.choices(outs, [o[0] for o in outs])[0]
            run["stats"]["events"] = run["stats"].get("events", 0) + 1
            lines = adv_apply(run, u, zone, eff)
            log = f"{title}\n{text_o}" + ("\n" + "\n".join(lines) if lines else "")
        elif phase == "node" and act == "t" and node.get("kind") == "trap" and arg in ("d", "e", "b"):
            log = adv_resolve_trap(uid, u, run, zone, arg)
        elif phase == "node" and act == "c" and node.get("kind") == "chest" and arg in ("o", "b", "x"):
            log = adv_resolve_chest(uid, u, run, zone, arg)
        elif phase == "final" and act in ("b", "v") and node.get("kind") == ("boss" if act == "b" else "vault") \
                and arg in ("a", "t", "o", "p"):
            log = adv_resolve_final(uid, u, run, zone, act, arg)
            run["step"] = 4
        else:
            return {"kind": "alert", "text": "این دکمه دیگه معتبر نیست."}
        return adv_after_node(uid, u, run, log, chat_id)


@command("ماجراجویی", "adventure", level=2)
async def cmd_adventure(update, ctx, args):
    u = get_user(update.effective_user)
    uid = u["id"]
    run = adv_load(uid)
    if run and time.time() - run["ts"] <= ADV_TTL:
        text, kb = adv_view(run, u)
        return await update.message.reply_text("🗺 سفر فعلیت:\n\n" + text, reply_markup=kb)
    if run:
        with tx():
            db.execute("DELETE FROM adventure_runs WHERE user_id=?", (uid,))
    text, kb = adv_zone_menu(u)
    await update.message.reply_text(text, reply_markup=kb)


async def cb_adventure(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) < 3 or not parts[1].isdigit():
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این سفر مال تو نیست 😅", show_alert=True)
    res = adv_action(uid, parts[2], parts[3] if len(parts) > 3 else "", q.message.chat_id)
    if res["kind"] == "alert":
        return await q.answer(res["text"], show_alert=True)
    await q.answer()
    await safe_edit(q, res["text"], res.get("kb"))
    if res["kind"] == "end":
        if res.get("tier", 0) >= 4:
            await send_event_sticker(ctx, q.message.chat_id, "bosswin", 1.0)
        elif res["outcome"] == "defeat":
            await send_event_sticker(ctx, q.message.chat_id, "lose", 1.0)
        elif res["outcome"] == "complete":
            await send_event_sticker(ctx, q.message.chat_id, "win", 0.6)


# ============================== v11: نژاد (انتخاب برای قدیمی‌ها و جدیدها) ==============================
def race_card(key):
    e, n, en, pro, con, _m = RACES[key]
    return f"{e} {n} ({en})\n   ✅ {pro}\n   ⚠️ {con}"


def race_list_text():
    return "\n\n".join(race_card(k) for k in RACES)


def race_pick_kb(uid):
    return Markup([[Btn(f"{v[0]} {v[1]} ({v[2]})", f"race_view:{uid}:{k}")] for k, v in RACES.items()])


@command("نژاد", "race")
async def cmd_race(update, ctx, args):
    u = get_user(update.effective_user)
    if u["race"] in RACES:
        text = (f"🧬 نژاد تو:\n{race_card(u['race'])}\n\n━━━━━━━━━━━━━━\nهمه‌ی نژادها:\n\n{race_list_text()}\n\n"
                "نژاد یک‌بار انتخاب می‌شه و دائمیه.")
        return await update.message.reply_text(text)
    text = ("🧬 هنوز نژادت رو انتخاب نکردی!\nهر نژاد مزیت و محدودیت مخصوص خودش رو داره.\n"
            "انتخاب دائمیه؛ با دقت انتخاب کن:\n\n" + race_list_text())
    await update.message.reply_text(text, reply_markup=race_pick_kb(u["id"]))


async def cb_race(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit() or (parts[2] not in RACES and parts[2] != "menu"):
        return await q.answer()
    uid, key = int(parts[1]), parts[2]
    if q.from_user.id != uid:
        return await q.answer("این انتخاب مال تو نیست 😅", show_alert=True)
    u = user_by_id(uid)
    if not has_char(u):
        return await q.answer()
    if u["race"] in RACES:
        return await q.answer("نژادت قبلاً انتخاب شده.", show_alert=True)
    if parts[0] == "race_view":
        await q.answer()
        if key == "menu":
            return await safe_edit(q, "🧬 نژادت رو انتخاب کن:\n\n" + race_list_text(), race_pick_kb(uid))
        kb = Markup([[Btn("✅ تأیید نژاد", f"race_ok:{uid}:{key}"), Btn("↩️ برگشت", f"race_view:{uid}:menu")]])
        return await safe_edit(q, f"🧬 {race_card(key)}\n\nمطمئنی؟ انتخاب نژاد دائمیه.", kb)
    if key == "menu":
        return await q.answer()
    with tx():
        cur = db.execute("UPDATE users SET race=? WHERE id=? AND race=''", (key, uid))
    if not cur.rowcount:
        return await q.answer("نژادت قبلاً انتخاب شده.", show_alert=True)
    await q.answer("نژاد ثبت شد!")
    await safe_edit(q, f"🎉 نژادت ثبت شد!\n\n{race_card(key)}\n\nجزئیات کامل توی «وضعیت قهرمان» و «راهنمای الدوریا».")


@command("ریست نژاد", "resetrace", admin=True)
async def cmd_reset_race(update, ctx, args):
    msg = update.message
    rt = msg.reply_to_message
    target = rt.from_user.id if rt and rt.from_user else update.effective_user.id
    with tx():
        db.execute("UPDATE users SET race='' WHERE id=?", (target,))
    await msg.reply_text("✅ نژاد این بازیکن ریست شد؛ می‌تونه دوباره با «نژاد» انتخاب کنه.")


_race_nag = {}


async def maybe_race_nudge(update, ctx):
    """یادآوری ملایم (حداکثر هر ۶ ساعت) برای بازیکن‌های قدیمی که هنوز نژاد انتخاب نکردن."""
    try:
        uid = update.effective_user.id
        u = user_by_id(uid)
        if not has_char(u) or u["race"] in RACES:
            return
        last = _race_nag.get(uid)
        if last is not None and time.time() - last < 6 * 3600:
            return
        if len(_race_nag) > 5000:
            _race_nag.clear()
        _race_nag[uid] = time.time()
        await update.message.reply_text("🧬 نژاد هنوز انتخاب نشده! هر نژاد مزیت مخصوص خودش رو داره.\nانتخاب کن:",
                                        reply_markup=race_pick_kb(uid))
    except Exception as e:
        logging.warning("race nudge failed: %s", e)


# ============================== v11: کد اختصاصی قهرمان ==============================
def hero_by_code(text):
    code = (text or "").translate(NORMALIZE).strip().upper()
    if not code.startswith("EL-"):
        code = "EL-" + code
    return db.execute("SELECT * FROM users WHERE hero_code=? AND cls<>''", (code,)).fetchone()


@command("کد قهرمان", "herocode", "جستجوی قهرمان", args=True)
async def cmd_hero_code(update, ctx, args):
    me = get_user(update.effective_user)
    if not args:
        code = ensure_hero_code(me["id"])
        return await update.message.reply_text(
            f"🆔 کد اختصاصی قهرمان تو: <code>{code}</code>\n"
            "این کد به آیدی تلگرامت وابسته نیست. دوستانت می‌تونن با «کد قهرمان EL-XXXXXX» وضعیتت رو ببینن.",
            parse_mode="HTML")
    u = hero_by_code(args[0])
    if not u:
        return await update.message.reply_text("❌ قهرمانی با این کد پیدا نشد. کد مثل EL-AB12CD هست.")
    text, kb = status_view(me["id"], u["id"], 1, ctx.bot.username)
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


# ============================== v11: وضعیت قهرمان (دو صفحه) ==============================
def _hero_rank(u, col):
    assert col in ("xp", "fame")
    expr = "(prestige*10000000+xp)" if col == "xp" else "fame"
    val = u["prestige"] * 10000000 + u["xp"] if col == "xp" else u["fame"]
    return db.execute(f"SELECT COUNT(*)+1 FROM users WHERE cls<>'' AND id NOT IN (SELECT user_id FROM banned) "
                      f"AND ({expr}>? OR ({expr}=? AND id<?))",
                      (val, val, u["id"])).fetchone()[0]


def _bank_amount(uid):
    r = db.execute("SELECT amount FROM bank WHERE user_id=?", (uid,)).fetchone()
    return r["amount"] if r else 0


def status_page1(u):
    uid, lvl = u["id"], level_of(u["xp"])
    code = ensure_hero_code(uid)
    ct = equipped_title(uid)
    race = RACES.get(u["race"])
    race_line = f"{race[0]} <b>{race[1]}</b> ({race[2]})" if race else "انتخاب نشده — بنویس «نژاد»"
    if lvl >= LEVEL_CAP:
        xp_line = f"✨ XP: {u['xp']:,}  •  <b>حداکثر لول</b> 👑"
    else:
        base, nxt = xp_for_level(lvl), xp_for_level(lvl + 1)
        pct = max(0, min(100, int(100 * (u["xp"] - base) / max(1, nxt - base))))
        xp_line = f"✨ تجربه: <b>{u['xp']:,} / {nxt:,}</b>\n{bar(u['xp'] - base, nxt - base)}  {pct}٪ تا لول بعدی"
    ftitle, fnext = fame_title(u["fame"])
    fame_lines = [f"🌠 شهرت دائمی: <b>{u['fame']:,}</b>  •  {html.escape(ftitle)}"]
    if fnext:
        fame_lines.append(f"{bar(u['fame'], fnext)}  {fnext - u['fame']:,} تا عنوان بعدی")
    sn = season_now()["no"]
    sp = sp_of(uid)
    sr = sp_rank(uid)
    bank = _bank_amount(uid)
    return "\n".join([
        "╔══════════════════════╗",
        "       🌌 <b>ELDORIA</b> 🌌",
        "       📜 <b>منشور قهرمان</b>",
        "╚══════════════════════╝",
        f"👑 <b>{html.escape(u['name'])}</b>  {GENDERS.get(u['gender'], '❔')}"
        + (f"  <b>{stars(u['prestige'])}</b>" if u["prestige"] else ""),
        *([f"🎖 لقب ویژه: <b>{html.escape(ct)}</b>"] if ct else []),
        f"🆔 کد قهرمان: <code>{code}</code>",
        f"🧬 نژاد: {race_line}",
        f"🎭 کلاس: <b>{CLASSES[u['cls']][0]}</b>",
        LINE,
        f"⭐ سطح: <b>{lvl}/{LEVEL_CAP}</b>",
        xp_line,
        f"🏅 لقب: <b>{html.escape(title_of(lvl))}</b>",
        LINE,
        *fame_lines,
        f"🌍 رتبه‌ی جهانی سطح: <b>#{_hero_rank(u, 'xp')}</b>  •  رتبه‌ی شهرت: <b>#{_hero_rank(u, 'fame')}</b>",
        f"🌟 امتیاز فصل {sn}: <b>{sp:,}</b>  •  رتبه: {sr if sr else 'بدون رتبه'}",
        LINE,
        "💰 <b>ثروت و دارایی</b>",
        f"🪙 سکه: <b>{u['coins']:,}</b>  •  🏦 بانک: {bank:,}",
        f"💎 دارایی کل: <b>{u['coins'] + bank:,}</b>",
        LINE,
        "🎒 <i>کوله‌پشتی، تجهیزات، آمار نبردها و افتخاراتت یه دکمه فاصله داره...</i>",
    ])


def status_page2(u):
    uid, lvl = u["id"], level_of(u["xp"])
    eq = equipped_items(uid)
    eq_lines = []
    for sl in SLOTS:
        key = eq.get(sl)
        if key and key in ITEMS:
            eq_lines.append(f"{SLOT_LABELS[sl]}: {html.escape(gear_name(uid, key))} {ITEM_RARITY.get(key, '')} "
                            f"<i>(قدرت +{enhanced_power(uid, key)})</i>")
        else:
            eq_lines.append(f"{SLOT_LABELS[sl]}: —")
    active = active_pet(uid)
    if active and active["species"] in SPECIES:
        pet_line = (f"{SPECIES[active['species']][0]} <b>{html.escape(active['name'])}</b>  •  لول {pet_level(active['xp'])}")
    else:
        pet_line = "ندارد"
    g = guild_of(uid)
    guild_line = "بدون انجمن"
    if g:
        guild_line = f"{html.escape(g['name'])}  •  {html.escape(g['role'])}"
    sp = spouse_of(uid)
    spouse_line = html.escape(sp[0]["name"]) if sp else "—"
    games = u["duel_wins"] + u["duel_losses"]
    rate = int(100 * u["duel_wins"] / games) if games else 0
    zones = db.execute("SELECT COUNT(*) FROM zone_progress WHERE user_id=? AND clears>0", (uid,)).fetchone()[0]
    best = f"{RARITY[u['loot_best']][0]} {RARITY[u['loot_best']][1]}" if u["loot_best"] else "—"
    season_award = season_title(uid)
    abyss = db.execute("SELECT floor,deepest,bosses_defeated FROM abyss_players WHERE user_id=?", (uid,)).fetchone()
    artifacts = db.execute("SELECT g.name FROM artifact_owners o JOIN global_artifacts g ON g.artifact_key=o.artifact_key WHERE o.user_id=? ORDER BY o.acquired", (uid,)).fetchall()
    abyss_line = f"طبقه {abyss['floor']} / 50  •  رکورد {abyss['deepest']}" if abyss else "هنوز وارد پرتگاه نشده"
    artifact_line = "، ".join(html.escape(r['name']) for r in artifacts) if artifacts else "هنوز اثری کشف نکرده‌ای"
    return "\n".join([
        "╔══════════════════════╗",
        "       🌌 <b>ELDORIA</b> 🌌",
        "       🎒 <b>کوله‌پشتی و افتخارات</b>",
        "╚══════════════════════╝",
        f"👑 <b>{html.escape(u['name'])}</b>  •  سطح {lvl}",
        LINE,
        "🎒 <b>تجهیزات فعال</b>",
        *eq_lines,
        f"⚡ قدرت رزمی: <b>{int(duel_power(u))}</b>",
        LINE,
        f"🐾 همراه: {pet_line}",
        f"🏰 انجمن: {guild_line}",
        f"💍 ازدواج: {spouse_line}",
        LINE,
        "⚔️ <b>آمار نبرد</b>",
        f"🏆 دوئل: {u['duel_wins']} برد / {u['duel_losses']} باخت  •  نرخ پیروزی: {rate}٪",
        f"🐉 غول‌های شکست‌داده‌شده: {u['boss_kills']}  •  🌍 غول‌های جهانی: {u['world_wins']}",
        LINE,
        "🗺 <b>ماجراجویی</b>",
        f"🧭 سفرها: {u['adv_count']}  •  🔨 کارها: {u['work_count']}",
        f"🗺 مناطق کامل‌شده: {zones}/{len(ZONES)}  •  👑 باس منطقه: {u['adv_boss_kills']}",
        f"📦 صندوق‌های بازشده: {u['adv_chests']}  •  ✨ بهترین یافته: {best}",
        LINE,
        "🌌 <b>پرتگاه</b>",
        f"🧭 پیشروی: {abyss_line}  •  👹 نگهبانان شکست‌خورده: {abyss['bosses_defeated'] if abyss else 0}/5",
        f"🏛 آثار جاودان: {artifact_line}",
        LINE,
        "🏆 <b>افتخارات</b>",
        f"🎖 مدال‌ها: {ach_badges(uid)}",
        f"🌠 شهرت: {u['fame']:,} ({html.escape(fame_title(u['fame'])[0])})",
        f"✨ تولد دوباره: {stars(u['prestige']) if u['prestige'] else 'هنوز نه'}  •  🏟 آرنا (این هفته): {arena_pts_of(uid)}",
        *([f"👑 عنوان فصلی: {html.escape(season_award)}"] if season_award else []),
        LINE,
        "📖 <i>افسانه‌ات هنوز نوشته می‌شود؛ ماجراجویی ادامه دارد...</i>",
    ])


def arena_pts_of(uid):
    r = db.execute("SELECT pts FROM arena WHERE user_id=? AND week=?", (uid, week_id())).fetchone()
    return r["pts"] if r else 0


def status_text(u, page=1):
    return status_page2(u) if page == 2 else status_page1(u)


def profile_text(u):          # سازگاری با کدهای قدیمی
    return status_page1(u)


def status_view(viewer, target_id, page, bot_username):
    u = user_by_id(target_id)
    text = status_text(u, page)
    if page == 1:
        rows = [[Btn("🎒 کوله‌پشتی و تجهیزات ▶️", f"st:{viewer}:{target_id}:2")]]
        if viewer == target_id and bot_username:
            rows.append([Btn("📤 اشتراک‌گذاری کارت قهرمان",
                             url=share_url(ref_link(bot_username, viewer), share_card_text(u)))])
    else:
        rows = [[Btn("📜 بازگشت به منشور قهرمان", f"st:{viewer}:{target_id}:1")]]
    return text, Markup(rows)


@command("وضعیت قهرمان", "status", "پروفایل", "profile")
async def cmd_status(update, ctx, args):
    """نمایش وضعیت خود بازیکن یا بازیکنِ پیامِ ریپلای‌شده؛ عکس متعلق به هدف پروفایل است."""
    msg = update.message
    rt = msg.reply_to_message
    me = get_user(update.effective_user)
    if rt and rt.from_user and not rt.from_user.is_bot and rt.from_user.id != me["id"]:
        u = user_by_id(rt.from_user.id)
        if not has_char(u):
            return await msg.reply_text("این بازیکن هنوز قهرمانی نساخته.")
    else:
        u = me

    await send_event_sticker(ctx, update.effective_chat.id, "profile", 0.6)
    text, kb = status_view(me["id"], u["id"], 1, ctx.bot.username)

    # عکس پروفایل را از حسابِ هدف می‌گیریم، نه از فرستنده‌ی دستور.
    # ممکن است تلگرام برای این کاربر عکسی در دسترس ربات نگذارد؛ در آن حالت متن عادی می‌فرستیم.
    # سقف کپشن تلگرام بر مبنای واحدهای UTF-16 است، نه تعداد code pointهای پایتون.
    if len(text.encode("utf-16-le")) // 2 <= 1024:
        try:
            photos = await ctx.bot.get_user_profile_photos(user_id=int(u["id"]), limit=1)
            if photos and photos.total_count and photos.photos:
                photo_id = photos.photos[0][-1].file_id
                await msg.reply_photo(
                    photo=photo_id, caption=text, parse_mode="HTML", reply_markup=kb
                )
                return
        except Exception:
            logging.exception("profile photo lookup/send failed for user_id=%s", u["id"])

    await msg.reply_text(text, parse_mode="HTML", reply_markup=kb)


async def cb_status(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 4 or not all(p.isdigit() for p in parts[1:]) or parts[3] not in ("1", "2"):
        return await q.answer()
    viewer, target, page = int(parts[1]), int(parts[2]), int(parts[3])
    if q.from_user.id != viewer:
        return await q.answer("این صفحه مال کس دیگه‌ایه؛ خودت «وضعیت قهرمان» رو بزن.", show_alert=True)
    if not has_char(user_by_id(target)):
        return await q.answer("این قهرمان دیگه در دسترس نیست.", show_alert=True)
    if page == 2 and viewer == target:
        db.execute("UPDATE users SET guide_seen=guide_seen|2 WHERE id=?", (viewer,))
    text, kb = status_view(viewer, target, page, ctx.bot.username)
    await q.answer()
    # کپشن عکس حداکثر ۱۰۲۴ واحد UTF-16 دارد؛ صفحه‌ی دوم ممکن است از این سقف عبور کند.
    # در این حالت کپشن عکس را به پیام راهنما تبدیل می‌کنیم و صفحه‌ی کامل را در پیام متنی می‌فرستیم.
    caption_units = len(text.encode("utf-16-le")) // 2
    if getattr(q.message, "photo", None) and caption_units > 1024:
        await safe_edit(q, "📜 ادامه‌ی وضعیت قهرمان در پیام بعدی نمایش داده شده است.", None)
        return await q.message.reply_text(text, parse_mode="HTML", reply_markup=kb)
    await safe_edit(q, text, kb, parse_mode="HTML")


# ============================== v11: رتبه‌بندی شهرت ==============================
@command("برترین شهرت", "fame", "شهرت")
async def cmd_fame_top(update, ctx, args):
    u = get_user(update.effective_user)
    rows = db.execute("SELECT * FROM users WHERE cls<>'' AND fame>0 ORDER BY fame DESC, id LIMIT 10").fetchall()
    medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
    lines = ["🌠 برترین‌های شهرت دائمی", "━━━━━━━━━━━━━━"]
    if not rows:
        lines.append("هنوز کسی شهرتی نداره!")
    for i, r in enumerate(rows):
        lines.append(f"{medals[i]} {r['name']} — {r['fame']:,} ({fame_title(r['fame'])[0]})")
    ft, fn = fame_title(u["fame"])
    lines += ["", f"🙋 تو: {u['fame']:,} — {ft} (رتبه‌ی #{_hero_rank(u, 'fame')})",
              "", "شهرت از غول‌کشی، ماجراجویی، باس منطقه، مدال‌ها، آهنگری سطح بالا و رتبه‌ی فصل میاد و هیچ‌وقت پاک نمی‌شه."]
    await update.message.reply_text("\n".join(lines))


# ============================== v12: یادآوری آماده‌شدن ==============================
REMIND_DAILY_CAP = 2                 # حداکثر یادآوری در هر روز برای هر بازیکن (اسپم نشه)
REMIND_ACTIVE_WINDOW = 3 * 86400     # فقط برای بازیکن‌های فعال سه روز اخیر
REMIND_QUIET_HOURS = (0, 8)          # ساعت سکوت به وقت ایران


def remind_candidates(now):
    """[(uid، ستون علامت، مقدار علامت، متن)] برای یادآوری‌هایی که الان باید ارسال بشن."""
    out = []
    t = time.gmtime(tehran_now(now))
    if REMIND_QUIET_HOURS[0] <= t.tm_hour < REMIND_QUIET_HOURS[1]:
        return out
    day = tehran_day(now)
    since = now - REMIND_ACTIVE_WINDOW
    rows = db.execute("SELECT * FROM users WHERE cls<>'' AND remind_on=1 AND "
                      "(last_adv>? OR last_dungeon>? OR last_daily>?)", (since, since, since)).fetchall()
    for r in rows:
        used = r["rem_n"] if r["rem_day"] == day else 0
        if used >= REMIND_DAILY_CAP:
            continue
        lvl = level_of(r["xp"])
        if lvl >= 9 and r["last_dungeon"] > since and now >= r["last_dungeon"] + DUNGEON_COOLDOWN \
                and r["rem_dun"] < r["last_dungeon"]:
            out.append((r["id"], "rem_dun", r["last_dungeon"],
                        "🕳 سرداب دوباره بازه!\nغنیمت‌های Rare و Epic منتظرتن. توی گروه بنویس «سرداب»."))
        elif lvl >= 2 and r["last_adv"] > since and now >= r["last_adv"] + ADVENTURE_COOLDOWN \
                and r["rem_adv"] < r["last_adv"] \
                and not db.execute("SELECT 1 FROM adventure_runs WHERE user_id=?", (r["id"],)).fetchone():
            out.append((r["id"], "rem_adv", r["last_adv"],
                        "🗺 ماجراجویی‌ات آماده‌ست!\nمناطق و غنیمت‌ها منتظرتن. توی گروه بنویس «ماجراجویی»."))
        elif r["last_daily"] > since and now >= r["last_daily"] + DAILY_COOLDOWN \
                and now < r["last_daily"] + 48 * 3600 and r["rem_dly"] < r["last_daily"]:
            left = max(1, int((r["last_daily"] + 48 * 3600 - now) // 3600))
            out.append((r["id"], "rem_dly", r["last_daily"],
                        f"🎁 جایزه‌ی روزانه‌ات آماده‌ست!\n🔥 استریک {r['streak']} روزه‌ات حدود {left} ساعت دیگه می‌سوزه. "
                        "توی گروه بنویس «جایزه»."))
    return out


async def remind_job(context):
    try:
        now = time.time()
        day = tehran_day(now)
        for uid, col, mark, text in remind_candidates(now):
            sent = True
            try:
                await context.bot.send_message(uid, text + "\n\n🔕 خاموش‌کردن: «یادآوری خاموش»")
            except Exception:
                sent = False          # بازیکن PV رو استارت نکرده؛ دوباره تلاش نمی‌کنیم
            r = db.execute("SELECT rem_day, rem_n FROM users WHERE id=?", (uid,)).fetchone()
            n = (r["rem_n"] if r["rem_day"] == day else 0) + (1 if sent else 0)
            db.execute(f"UPDATE users SET {col}=?, rem_day=?, rem_n=? WHERE id=?", (mark, day, n, uid))
            await asyncio.sleep(0.05)
    except Exception:
        logging.exception("remind_job failed")


@command("یادآوری", "remind", args=True)
async def cmd_remind(update, ctx, args):
    u = get_user(update.effective_user)
    if args and args[0] in ("خاموش", "off"):
        db.execute("UPDATE users SET remind_on=0 WHERE id=?", (u["id"],))
        return await update.message.reply_text("🔕 یادآوری‌ها خاموش شد. هر وقت خواستی «یادآوری روشن» رو بزن.")
    if args and args[0] in ("روشن", "on"):
        db.execute("UPDATE users SET remind_on=1 WHERE id=?", (u["id"],))
        u = user_by_id(u["id"])
    on = bool(u["remind_on"])
    await update.message.reply_text(
        "🔔 <b>یادآوری آماده‌شدن</b>\n━━━━━━━━━━━━━━\n"
        f"وضعیت: <b>{'روشن ✅' if on else 'خاموش 🔕'}</b>\n\n"
        "وقتی ماجراجویی، سرداب یا جایزه‌ی روزانه‌ات آماده بشه، توی PV ربات بهت خبر می‌دم.\n"
        f"• حداکثر {fa(REMIND_DAILY_CAP)} پیام در روز، و شبا (۰۰ تا ۰۸) ساکتم\n"
        "• فقط برای بازیکن‌های فعال\n\n"
        "⚠️ برای گرفتن پیام‌ها باید یه‌بار توی PV ربات «/start» بزنی.\n"
        "تنظیم: «یادآوری روشن» یا «یادآوری خاموش»", parse_mode="HTML")


# ============================== v12: رویدادهای زمان‌دار (تقویم ایرانی) ==============================
def _event_clock(now):
    """(تاریخ جلالی، روز هفته (دوشنبه=۰)، ساعت) به وقت ایران."""
    t = time.gmtime(tehran_now(now))
    return gregorian_to_jalali(t.tm_year, t.tm_mon, t.tm_mday), t.tm_wday, t.tm_hour


# کلید، نام، ضریب، شرط (جلالی، روزهفته، ساعت)، توضیح، «روزانه؟» (برای فهرست آینده)
SCHEDULED_EVENTS = [
    ("nowruz", "🌸 نوروز باستانی", 2.0, lambda j, w, h: j[1] == 1 and 1 <= j[2] <= 4,
     "۴ روز اول سال نو؛ جشن بزرگ الدوریا!", True),
    ("sizdah", "🌿 سیزده‌بدر", 1.75, lambda j, w, h: j[1] == 1 and j[2] == 13,
     "طبیعت‌گردی با پاداش بیشتر", True),
    ("tirgan", "💧 تیرگان", 1.5, lambda j, w, h: j[1] == 4 and j[2] == 13,
     "جشن آب و باران", True),
    ("mehregan", "🍂 مهرگان", 1.75, lambda j, w, h: j[1] == 7 and j[2] == 16,
     "جشن پاییزی دوستی و مهر", True),
    ("yalda", "🍉 شب یلدا", 2.0, lambda j, w, h: (j[1] == 9 and j[2] == 30) or (j[1] == 10 and j[2] == 1),
     "بلندترین شب سال؛ پاداش دوبرابر", True),
    ("chaharshanbe", "🔥 چهارشنبه‌سوری", 1.75, lambda j, w, h: j[1] == 12 and w == 1 and j[2] >= 22,
     "آتش و شادی آخر سال", True),
    ("friday", "🌟 جمعه‌ی طلایی", None, lambda j, w, h: w == 4,
     "هر جمعه (به وقت ایران)", False),
    ("golden_hour", "⏰ ساعت طلایی", 1.25, lambda j, w, h: 21 <= h <= 22,
     "هر شب ۲۱ تا ۲۳", False),
]


def _festival_ok(key, t):
    """چهارشنبه‌سوری فقط آخرین سه‌شنبه‌ی سال است (هفته‌ی بعد دیگه اسفند نیست)."""
    if key == "chaharshanbe":
        return _event_clock(t + 7 * 86400)[0][1] == 1
    return True


def active_events(now=None):
    now = time.time() if now is None else now
    j, w, h = _event_clock(now)
    out = []
    for key, name, mult, cond, desc, _fest in SCHEDULED_EVENTS:
        if cond(j, w, h) and _festival_ok(key, now):
            out.append((key, name, GOLDEN_FRIDAY if mult is None else mult, desc))
    return out


def event_mult(now=None):
    """(ضریب، برچسب): بزرگ‌ترین بین رویدادهای تقویمی (جمعه‌ی طلایی، نوروز، یلدا، ساعت طلایی...) و رویداد ادمین."""
    now = time.time() if now is None else now
    mult, label = 1.0, ""
    for _k, name, m, _d in active_events(now):
        if m > mult:
            mult, label = m, name
    ev = _event_load()
    if ev["until"] > now and ev["mult"] > mult:
        mult, label = ev["mult"], ev["name"]
    return mult, label


def upcoming_events(now=None, limit=4):
    """نزدیک‌ترین جشن‌های تقویمی بعدی: [(نام، ضریب، تاریخ، چند روز دیگه)]."""
    now = time.time() if now is None else now
    festivals = [e for e in SCHEDULED_EVENTS if e[5]]
    seen, out = set(), []
    for d in range(1, 400):
        t = now + d * 86400
        j, w, _h = _event_clock(t)
        for key, name, mult, cond, _desc, _f in festivals:
            if key in seen or not cond(j, w, 12) or not _festival_ok(key, t):
                continue
            seen.add(key)
            out.append((name, mult, f"{fa(j[2])} {JALALI_MONTHS[j[1] - 1]}", d))
        if len(out) >= len(festivals):
            break
    out.sort(key=lambda x: x[3])
    return out[:limit]


def event_text():
    now = time.time()
    lines = ["🎪 <b>رویدادها</b>", "━━━━━━━━━━━━━━"]
    act = active_events(now)
    ev = _event_load()
    if ev["until"] > now:
        act = act + [("admin", ev["name"], ev["mult"], "رویداد ویژه‌ی ادمین")]
    if act:
        lines.append("🔥 <b>الان فعاله:</b>")
        for _k, name, m, desc in act:
            lines.append(f"• {html.escape(name)} — ×{m:g}  <i>{html.escape(desc)}</i>")
        if ev["until"] > now:
            lines.append(f"⏳ رویداد ادمین تا {fmt_time(ev['until'] - now)} دیگه")
    else:
        lines.append("الان رویداد ویژه‌ای فعال نیست.")
    lines += ["", "📅 <b>جشن‌های بعدی:</b>"]
    for name, m, date, days in upcoming_events(now):
        lines.append(f"• {html.escape(name)} (×{m:g}) — {date} • {fa(days)} روز دیگه")
    lines += ["", "🌟 هر جمعه و ⏰ هر شب ۲۱ تا ۲۳ هم پاداش ویژه داریم.",
              "اثر: XP، سکه‌ی کار و غنیمت ماجراجویی (بزرگ‌ترین ضریب فعال، بدون جمع‌شدن)."]
    return "\n".join(lines)


async def event_announce_job(context):
    """اولین باری که یه جشن تقویمی شروع می‌شه، توی گروه‌های فعال خبرش رو می‌ده (هر جشن، هر روز فقط یک‌بار)."""
    try:
        now = time.time()
        day = tehran_day(now)
        for key, name, m, desc in active_events(now):
            if key in ("golden_hour",) or meta_get(f"ev_ann:{key}") == str(day):
                continue
            meta_set(f"ev_ann:{key}", day)
            chats = db.execute("SELECT chat_id FROM chats WHERE last_active>? ORDER BY last_active DESC LIMIT 300",
                               (now - 7 * 86400,)).fetchall()
            text = (f"🎉 <b>{html.escape(name)}</b> شروع شد!\n━━━━━━━━━━━━━━\n"
                    f"✨ XP، سکه‌ی کار و غنیمت ماجراجویی ×{m:g}\n{html.escape(desc)}\nبدوید که فرصت محدوده ⚡")
            for c in chats:
                try:
                    await context.bot.send_message(c["chat_id"], text, parse_mode="HTML")
                except Exception:
                    logging.debug("event announce failed for chat %s", c["chat_id"], exc_info=True)
                await asyncio.sleep(0.05)
    except Exception:
        logging.exception("event_announce_job failed")


@command("رویداد", "event", args=True)
async def cmd_event(update, ctx, args):
    if args and is_admin(update.effective_user.id):
        if args[0] in ("پایان", "end", "stop"):
            meta_set("event_until", 0)
            _EVENT.clear()
            return await update.message.reply_text("🛑 رویداد ادمین پایان یافت.")
        try:
            mult = float(args[0])
            hours = float(args[1]) if len(args) > 1 else 1.0
        except ValueError:
            return await update.message.reply_text("مثال: رویداد 2 3 نام‌اختیاری  (۲ برابر برای ۳ ساعت)\nپایان: رویداد پایان")
        if not (1.0 < mult <= 5) or not (0 < hours <= 72):
            return await update.message.reply_text("ضریب باید بین ۱ تا ۵ و مدت بین ۰ تا ۷۲ ساعت باشه.")
        meta_set("event_mult", mult)
        meta_set("event_until", time.time() + hours * 3600)
        meta_set("event_name", " ".join(args[2:]) or "🎉 رویداد ویژه")
        _EVENT.clear()
        await send_event_sticker(ctx, update.effective_chat.id, "welcome", 1.0)
        return await update.message.reply_text(
            f"🎉🔥 رویداد شروع شد!\n━━━━━━━━━━━━━━\nXP و سکه‌ی کار ×{mult:g} تا {hours:g} ساعت دیگه!\nبدوید که فرصت کمه ⚡")
    await update.message.reply_text(event_text(), parse_mode="HTML")


# ============================== v12: تولد دوباره (پرستیژ) ==============================
PRESTIGE_MAX = 10
PRESTIGE_XP_PER_STAR = 0.08      # +۸٪ XP برای هر ستاره
PRESTIGE_COIN_PER_STAR = 0.04    # +۴٪ سکه‌ی کار و غنیمت برای هر ستاره
REBIRTH_COIN_REWARD = 15000      # × شماره‌ی ستاره
REBIRTH_FAME_REWARD = 150        # × شماره‌ی ستاره


def prestige_of(uid):
    u = user_by_id(uid)
    return u["prestige"] if u else 0


def prestige_xp_mult(uid):
    return 1 + PRESTIGE_XP_PER_STAR * prestige_of(uid)


def prestige_coin_mult(uid):
    return 1 + PRESTIGE_COIN_PER_STAR * prestige_of(uid)


def stars(n):
    return "✦" * n if n <= 5 else f"✦×{n}"


def rebirth_panel(u):
    uid, lvl, n = u["id"], level_of(u["xp"]), u["prestige"]
    lines = ["✨ <b>تولد دوباره</b>", "━━━━━━━━━━━━━━",
             f"ستاره‌های تو: <b>{stars(n) if n else 'هنوز نداری'}</b> (حداکثر {PRESTIGE_MAX})", ""]
    if n >= PRESTIGE_MAX:
        lines.append("👑 به بالاترین مرحله‌ی تولد دوباره رسیدی؛ افسانه‌ای!")
        return "\n".join(lines), None
    if lvl < LEVEL_CAP:
        lines += [f"🔒 از لول {LEVEL_CAP} باز می‌شه (الان لول {lvl}).",
                  f"{bar(lvl, LEVEL_CAP, 12)}  {lvl}/{LEVEL_CAP}", ""]
    nxt = n + 1
    lines += [f"🌟 <b>با ستاره‌ی {fa(nxt)} چی می‌گیری؟</b>",
              f"• 💰 {REBIRTH_COIN_REWARD * nxt:,} سکه و 🌠 {REBIRTH_FAME_REWARD * nxt} شهرت",
              f"• +{int(PRESTIGE_XP_PER_STAR * nxt * 100)}٪ XP و +{int(PRESTIGE_COIN_PER_STAR * nxt * 100)}٪ سکه‌ی کار/غنیمت (دائمی)",
              f"• لقب ویژه‌ی «{rebirth_title(nxt)}» و مدال" + ("\n• 🥚 تخم Epic هدیه (فقط ستاره‌ی اول)" if nxt == 1 else ""),
              "", "🔄 <b>ریست می‌شه:</b> سطح و XP (از لول ۱ شروع می‌کنی) و شغل",
              "🛡 <b>می‌مونه:</b> سکه، بانک، وسایل، همراه‌ها، انجمن، ازدواج، شهرت، مدال‌ها، نژاد و کلاس"]
    kb = None
    if lvl >= LEVEL_CAP:
        kb = Markup([[Btn("✨ تولد دوباره (تأیید)", f"rb:{uid}:ok"), Btn("↩️ پشیمون شدم", f"rb:{uid}:no")]])
    return "\n".join(lines), kb


def rebirth_title(n):
    return f"✦ تولد‌یافته {fa(n)}" if n <= 1 else f"✦ {fa(n)} بار متولد"


@command("تولد دوباره", "rebirth")
async def cmd_rebirth(update, ctx, args):
    u = get_user(update.effective_user)
    text, kb = rebirth_panel(u)
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


def do_rebirth(uid):
    with tx():
        u = user_by_id(uid)
        if not has_char(u):
            return None, "قهرمان پیدا نشد."
        if u["prestige"] >= PRESTIGE_MAX:
            return None, "به حداکثر ستاره رسیدی."
        if level_of(u["xp"]) < LEVEL_CAP:
            return None, f"فقط از لول {LEVEL_CAP} می‌تونی دوباره متولد بشی."
        n = u["prestige"] + 1
        db.execute("UPDATE users SET xp=0, job='', prestige=? WHERE id=?", (n, uid))
        add_coins(uid, REBIRTH_COIN_REWARD * n)
        add_fame(uid, REBIRTH_FAME_REWARD * n)
        db.execute("INSERT OR IGNORE INTO cosmetics(user_id, kind, key) VALUES(?, 'title', ?)", (uid, f"rb{n}"))
        egg = give_item(uid, "egg3") if n == 1 else ""
    return n, egg


async def cb_rebirth(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit() or parts[2] not in ("ok", "no"):
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این دکمه برای تو نیست 😅", show_alert=True)
    if parts[2] == "no":
        await q.answer("لغو شد")
        return await safe_edit(q, "🕯 تصمیم گرفتی هنوز صبر کنی. هر وقت آماده بودی «تولد دوباره» رو بزن.")
    n, extra = do_rebirth(uid)
    if n is None:
        return await q.answer(extra, show_alert=True)
    await q.answer("✨ دوباره متولد شدی!")
    await safe_edit(q, f"✨ <b>تولد دوباره!</b>\n━━━━━━━━━━━━━━\nستاره‌ی {fa(n)} گرفتی: <b>{stars(n)}</b>\n"
                       f"💰 +{REBIRTH_COIN_REWARD * n:,} سکه • 🌠 +{REBIRTH_FAME_REWARD * n} شهرت\n"
                       f"🏅 لقب تازه: «{rebirth_title(n)}» (توی «ویترین» فعالش کن)\n"
                       + (f"{extra}\n" if extra else "")
                       + f"\n🚀 سفرت از لول ۱ دوباره شروع شد؛ این‌بار با +{int(PRESTIGE_XP_PER_STAR * n * 100)}٪ XP!",
                    parse_mode="HTML")
    await send_event_sticker(ctx, q.message.chat_id, "bosswin", 1.0)


# ============================== v12: هفته‌ی بازی (شنبه تا جمعه به وقت ایران) ==============================
def week_id(now=None):
    d = tehran_day(now)
    return (d - ((d - 2) % 7)) // 7


def week_end_ts(now=None):
    d = tehran_day(now)
    return (d - ((d - 2) % 7) + 7) * 86400 - 3.5 * 3600


def weekly_tick():
    """پایان هفته: جایزه‌ی آرنا و جنگ انجمن‌ها رو می‌ده و هفته‌ی تازه رو شروع می‌کنه (فقط یک‌بار)."""
    try:
        w = week_id()
        cur = meta_get("week_cur")
        if cur is None:
            meta_set("week_cur", w)
            return
        if int(cur) == w:
            return
        with tx():
            settle_arena(int(cur))
            settle_guild_war(int(cur))
            meta_set("week_cur", w)
    except Exception:
        logging.exception("weekly_tick failed")


# ============================== v12: آرنای هفتگی ==============================
ARENA_MIN_LEVEL = 10
ARENA_DAILY_TRIES = 5
ARENA_REWARDS = {1: (12000, 80), 2: (7000, 50), 3: (4000, 30)}


def arena_row(uid):
    w, day = week_id(), tehran_day()
    r = db.execute("SELECT * FROM arena WHERE user_id=?", (uid,)).fetchone()
    if not r:
        db.execute("INSERT INTO arena(user_id, week, pts, wins, losses, day, tries) VALUES(?,?,0,0,0,?,0)",
                   (uid, w, day))
    elif r["week"] != w:
        db.execute("UPDATE arena SET week=?, pts=0, wins=0, losses=0, day=?, tries=0 WHERE user_id=?", (w, day, uid))
    elif r["day"] != day:
        db.execute("UPDATE arena SET day=?, tries=0 WHERE user_id=?", (day, uid))
    return db.execute("SELECT * FROM arena WHERE user_id=?", (uid,)).fetchone()


def arena_find_opponent(u):
    mp = duel_power(u)
    cands = db.execute(f"SELECT * FROM users WHERE {_PLAYER} AND id<>? AND xp>=? ORDER BY RANDOM() LIMIT 40",
                       (u["id"], xp_for_level(ARENA_MIN_LEVEL))).fetchall()
    if not cands:
        return None
    scored = sorted(cands, key=lambda c: abs(duel_power(c) - mp) / max(8.0, mp))
    return random.choice(scored[:3])


def arena_fight(uid):
    weekly_tick()      # اگه هفته عوض شده، اول جایزه‌ی هفته‌ی قبل پرداخت بشه تا امتیازها ریست نشن
    with tx():
        u = user_by_id(uid)
        if not has_char(u) or level_of(u["xp"]) < ARENA_MIN_LEVEL:
            return {"ok": False, "text": f"آرنا از لول {ARENA_MIN_LEVEL} باز می‌شه."}
        row = arena_row(uid)
        if row["tries"] >= ARENA_DAILY_TRIES:
            return {"ok": False, "text": "امروز تلاش‌هات تموم شد؛ فردا برگرد. 🌙"}
        opp = arena_find_opponent(u)
        if not opp:
            return {"ok": False, "text": "هنوز حریف مناسبی توی آرنا نیست؛ کمی بعد دوباره امتحان کن."}
        mp, op = duel_power(u), duel_power(opp)
        chance = max(0.15, min(0.85, 0.5 + (mp - op) * 0.012
                               + (pet_bonus(uid, "luck") + fal_bonus(uid, "luck")) / 200))
        win = random.random() < chance
        opp_pts = arena_row(opp["id"])["pts"]
        if win:
            gain = 20 + max(0, min(15, (opp_pts - row["pts"]) // 10))
            coins, xp_base = 60 + level_of(u["xp"]) * 2, 6
            db.execute("UPDATE arena SET pts=pts+?, wins=wins+1, tries=tries+1 WHERE user_id=?", (gain, uid))
            war_add(uid, 5)
            delta = f"🏆 +{gain} امتیاز"
        else:
            lose = min(10, row["pts"])
            coins, xp_base = 15, 2
            db.execute("UPDATE arena SET pts=pts-?, losses=losses+1, tries=tries+1 WHERE user_id=?", (lose, uid))
            delta = f"📉 -{lose} امتیاز"
        add_coins(uid, coins)
        xp, note = grant_xp(uid, xp_base)
        left = ARENA_DAILY_TRIES - row["tries"] - 1
    head = "🏆 <b>پیروز شدی!</b>" if win else "💥 <b>این دور باختی...</b>"
    text = (f"🏟 <b>آرنا</b>\n━━━━━━━━━━━━━━\n{head}\n"
            f"🥊 حریف: <b>{html.escape(opp['name'])}</b> (لول {level_of(opp['xp'])})\n"
            f"💪 قدرت: تو {int(mp)} • او {int(op)} • شانس تو {int(chance * 100)}٪\n"
            f"{delta} • 💰 +{coins:,} سکه • ✨ +{xp} XP{note}\n🎟 تلاش باقی‌مونده‌ی امروز: {left}")
    return {"ok": True, "text": text}


def arena_panel(uid):
    weekly_tick()
    u = user_by_id(uid)
    row = arena_row(uid)
    rank = db.execute("SELECT COUNT(*)+1 FROM arena WHERE week=? AND pts>?", (row["week"], row["pts"])).fetchone()[0]
    total = db.execute("SELECT COUNT(*) FROM arena WHERE week=? AND (wins+losses)>0", (row["week"],)).fetchone()[0]
    last = meta_get("arena_last", "")
    lines = ["🏟 <b>آرنای هفتگی</b>", "━━━━━━━━━━━━━━",
             f"⏳ پایان هفته: {fmt_time(week_end_ts() - time.time())} دیگه",
             f"🏆 امتیاز تو: <b>{row['pts']}</b>" + (f" • رتبه‌ی #{rank} از {total}" if row["wins"] + row["losses"] else ""),
             f"⚔️ برد: {row['wins']} • باخت: {row['losses']}",
             f"🎟 تلاش امروز: {ARENA_DAILY_TRIES - row['tries']}/{ARENA_DAILY_TRIES}", "",
             "🎁 <b>جایزه‌ی پایان هفته</b>",
             f"🥇 {ARENA_REWARDS[1][0]:,} سکه + {ARENA_REWARDS[1][1]} شهرت + لقب «🏟 قهرمان آرنا»",
             f"🥈 {ARENA_REWARDS[2][0]:,} • 🥉 {ARENA_REWARDS[3][0]:,} • رتبه‌ی ۴ تا ۱۰: ۱٬۵۰۰",
             "هر کس حداقل ۳ نبرد کرده باشه هم جایزه‌ی دلگرمی داره.", ""]
    if last:
        name, pts = last.rsplit("|", 1)
        lines.append(f"👑 قهرمان هفته‌ی قبل: <b>{html.escape(name)}</b> ({pts} امتیاز)")
    if level_of(u["xp"]) < ARENA_MIN_LEVEL:
        lines.append(f"🔒 از لول {ARENA_MIN_LEVEL} می‌تونی وارد میدان بشی.")
    lines.append("💡 حریف‌ها از میان بازیکن‌های هم‌قدرت تو انتخاب می‌شن؛ حریف مطلع نمی‌شه و چیزی از دست نمی‌ده.")
    rows = []
    if level_of(u["xp"]) >= ARENA_MIN_LEVEL:
        rows.append([Btn("⚔️ برو به میدان", f"ar:{uid}:go")])
    rows.append([Btn("📜 جدول آرنا", f"ar:{uid}:top")])
    return "\n".join(lines), Markup(rows)


def arena_top_text():
    w = week_id()
    rows = db.execute("SELECT u.name, a.pts, a.wins, a.losses FROM arena a JOIN users u ON u.id=a.user_id "
                      "WHERE a.week=? AND (a.wins+a.losses)>0 ORDER BY a.pts DESC, a.wins DESC LIMIT 10", (w,)).fetchall()
    medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
    lines = ["📜 <b>جدول آرنا (این هفته)</b>", "━━━━━━━━━━━━━━"]
    if not rows:
        lines.append("هنوز کسی نجنگیده؛ اولین نفر باش!")
    for i, r in enumerate(rows):
        lines.append(f"{medals[i]} {html.escape(r['name'])} — {r['pts']} امتیاز ({r['wins']}ب/{r['losses']}ب)")
    return "\n".join(lines)


@command("آرنا", "arena")
async def cmd_arena(update, ctx, args):
    u = get_user(update.effective_user)
    text, kb = arena_panel(u["id"])
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


@command("برترین آرنا", "arenatop")
async def cmd_arena_top(update, ctx, args):
    await update.message.reply_text(arena_top_text(), parse_mode="HTML")


async def cb_arena(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit() or parts[2] not in ("go", "top", "home"):
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این پنل برای تو نیست؛ خودت «آرنا» رو بزن.", show_alert=True)
    if parts[2] == "top":
        await q.answer()
        return await safe_edit(q, arena_top_text(), Markup([[Btn("↩️ برگشت", f"ar:{uid}:home")]]), parse_mode="HTML")
    if parts[2] == "home":
        await q.answer()
        text, kb = arena_panel(uid)
        return await safe_edit(q, text, kb, parse_mode="HTML")
    res = arena_fight(uid)
    if not res["ok"]:
        return await q.answer(res["text"], show_alert=True)
    await q.answer()
    kb = Markup([[Btn("⚔️ دور بعدی", f"ar:{uid}:go"), Btn("📜 جدول", f"ar:{uid}:top")],
                 [Btn("🏟 پنل آرنا", f"ar:{uid}:home")]])
    await safe_edit(q, res["text"], kb, parse_mode="HTML")


def settle_arena(week):
    rows = db.execute("SELECT user_id, pts, wins+losses AS n FROM arena WHERE week=? AND (wins+losses)>0 "
                      "ORDER BY pts DESC, wins DESC, user_id", (week,)).fetchall()
    for i, r in enumerate(rows):
        place = i + 1
        coins, fame = ARENA_REWARDS.get(place, (1500, 15) if place <= 10 else ((300, 3) if r["n"] >= 3 else (0, 0)))
        if not coins:
            continue
        add_coins(r["user_id"], coins)
        add_fame(r["user_id"], fame)
        notify(r["user_id"], f"🏟 آرنای هفته تموم شد!\nرتبه‌ی #{place} با {r['pts']} امتیاز → 💰 {coins:,} سکه و 🌠 {fame} شهرت")
        if place == 1:
            db.execute("INSERT OR IGNORE INTO cosmetics(user_id, kind, key) VALUES(?, 'title', 'arena_champ')",
                       (r["user_id"],))
            name = uname(r["user_id"]).replace("|", " ")
            meta_set("arena_last", f"{name}|{r['pts']}")
    db.execute("DELETE FROM arena WHERE week=?", (week,))        # تسویه‌شده؛ هیچ‌وقت دوبار پرداخت نمی‌شه


# ============================== v12: جنگ انجمن‌ها ==============================
WAR_REWARDS = {1: (3000, 30), 2: (2000, 20), 3: (1000, 10)}
WAR_DONATE_UNIT = 200      # هر ۲۰۰ سکه اهدا = ۱ امتیاز جنگ
WAR_DONATE_CAP = 10000    # سقف اهدا برای هر بازیکن در هر هفته


def war_add(uid, pts):
    """امتیاز جنگ هفتگی انجمن بازیکن (اگه انجمن داشته باشه) و سهم خودش."""
    if pts <= 0:
        return
    g = guild_of(uid)
    if not g:
        return
    w = week_id()
    db.execute("INSERT INTO guild_war(week, guild_id, pts) VALUES(?,?,?) "
               "ON CONFLICT(week, guild_id) DO UPDATE SET pts=pts+?", (w, g["id"], pts, pts))
    db.execute("INSERT INTO guild_war_member(week, user_id, guild_id, pts) VALUES(?,?,?,?) "
               "ON CONFLICT(week, user_id) DO UPDATE SET pts=pts+?, guild_id=excluded.guild_id",
               (w, uid, g["id"], pts, pts))


def settle_guild_war(week):
    rows = db.execute("SELECT w.guild_id, w.pts, g.name FROM guild_war w JOIN guilds g ON g.id=w.guild_id "
                      "WHERE w.week=? AND w.pts>0 ORDER BY w.pts DESC, w.guild_id", (week,)).fetchall()
    for i, r in enumerate(rows):
        place = i + 1
        coins, fame = WAR_REWARDS.get(place, (200, 2))
        members = db.execute("SELECT user_id FROM guild_war_member WHERE week=? AND guild_id=? AND pts>0",
                             (week, r["guild_id"])).fetchall()
        for m in members:
            add_coins(m["user_id"], coins)
            add_fame(m["user_id"], fame)
            notify(m["user_id"], f"🏰 جنگ انجمن‌ها تموم شد!\nانجمن «{r['name']}» رتبه‌ی #{place} با {r['pts']} امتیاز → "
                                 f"💰 {coins:,} سکه و 🌠 {fame} شهرت")
            if place == 1:
                db.execute("INSERT OR IGNORE INTO cosmetics(user_id, kind, key) VALUES(?, 'title', 'war_champ')",
                           (m["user_id"],))
        if place == 1:
            db.execute("UPDATE guilds SET wars_won=wars_won+1 WHERE id=?", (r["guild_id"],))
            meta_set("gw_last", f"{r['name'].replace('|', ' ')}|{r['pts']}")
    db.execute("DELETE FROM guild_war WHERE week=?", (week,))    # تسویه‌شده؛ هیچ‌وقت دوبار پرداخت نمی‌شه
    db.execute("DELETE FROM guild_war_member WHERE week=?", (week,))


def war_text(uid):
    w = week_id()
    rows = db.execute("SELECT w.guild_id, w.pts, g.name, g.wars_won FROM guild_war w JOIN guilds g ON g.id=w.guild_id "
                      "WHERE w.week=? AND w.pts>0 ORDER BY w.pts DESC, w.guild_id LIMIT 10", (w,)).fetchall()
    medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
    lines = ["🏰 <b>جنگ انجمن‌ها</b>", "━━━━━━━━━━━━━━",
             f"⏳ پایان هفته: {fmt_time(week_end_ts() - time.time())} دیگه", ""]
    if not rows:
        lines.append("هنوز هیچ انجمنی امتیازی نگرفته؛ شروع‌کننده باش!")
    for i, r in enumerate(rows):
        crown = f" 👑×{r['wars_won']}" if r["wars_won"] else ""
        lines.append(f"{medals[i]} {html.escape(r['name'])}{crown} — {r['pts']} امتیاز")
    g = guild_of(uid)
    lines.append("")
    if g:
        mine = db.execute("SELECT pts FROM guild_war WHERE week=? AND guild_id=?", (w, g["id"])).fetchone()
        mypts = mine["pts"] if mine else 0
        rank = db.execute("SELECT COUNT(*)+1 FROM guild_war WHERE week=? AND pts>?", (w, mypts)).fetchone()[0]
        share = db.execute("SELECT pts, donated FROM guild_war_member WHERE week=? AND user_id=?", (w, uid)).fetchone()
        lines.append(f"🛡 انجمن تو: <b>{html.escape(g['name'])}</b> — {mypts} امتیاز"
                     + (f" • رتبه #{rank}" if mypts else ""))
        lines.append(f"🙋 سهم تو: {share['pts'] if share else 0} امتیاز")
        donated = share["donated"] if share else 0
        lines.append(f"💰 اهدای تو: {donated:,}/{WAR_DONATE_CAP:,} سکه در این هفته")
    else:
        lines.append("🛡 هنوز عضو انجمن نیستی؛ با «انجمن‌ها» یکی رو پیدا کن یا «ساخت انجمن» بزن.")
    last = meta_get("gw_last", "")
    if last:
        name, pts = last.rsplit("|", 1)
        lines.append(f"👑 برنده‌ی هفته‌ی قبل: <b>{html.escape(name)}</b> ({pts} امتیاز)")
    lines += ["", "📈 <b>امتیاز از کجا میاد؟</b>",
              "• ماجراجویی کامل: شماره‌ی منطقه • باس منطقه: +۵",
              "• سرداب: +۸ • پیروزی آرنا: +۵ • غول گروه: +۱۰",
              f"• «اهدا [مبلغ]»: هر {WAR_DONATE_UNIT} سکه = ۱ امتیاز؛ سقف هر نفر در هفته {WAR_DONATE_CAP:,} سکه",
              "", "🎁 جایزه برای اعضایی که امتیاز آوردن: 🥇 ۳٬۰۰۰ • 🥈 ۲٬۰۰۰ • 🥉 ۱٬۰۰۰ سکه + شهرت و لقب «🏰 فاتح جنگ انجمن»"]
    return "\n".join(lines)


@command("جنگ انجمن", "guildwar")
async def cmd_war(update, ctx, args):
    u = get_user(update.effective_user)
    await update.message.reply_text(war_text(u["id"]), parse_mode="HTML")


@command("donate", args=True)
async def cmd_donate(update, ctx, args):
    u = get_user(update.effective_user)
    amount = parse_int(args[0]) if args else None
    if not guild_of(u["id"]):
        return await update.message.reply_text("🛡 برای اهدا باید عضو یه انجمن باشی.")
    if amount is None or amount < WAR_DONATE_UNIT or amount % WAR_DONATE_UNIT:
        return await update.message.reply_text(
            f"💡 مثال: اهدا 1000\nمبلغ باید مضربی از {WAR_DONATE_UNIT} سکه باشه؛ "
            f"هر {WAR_DONATE_UNIT} سکه = ۱ امتیاز جنگ انجمن.")
    w = week_id()
    row = db.execute("SELECT donated FROM guild_war_member WHERE week=? AND user_id=?", (w, u["id"])).fetchone()
    donated = row["donated"] if row else 0
    remaining = max(0, WAR_DONATE_CAP - donated)
    if amount > remaining:
        return await update.message.reply_text(
            f"🛡 سقف اهدای هفتگی هر بازیکن {WAR_DONATE_CAP:,} سکه‌ست.\n"
            f"این هفته {donated:,} سکه اهدا کردی و {remaining:,} سکه دیگه می‌تونی اهدا کنی.")
    insufficient = False
    with tx():
        if not spend(u["id"], amount):
            insufficient = True
        else:
            pts = amount // WAR_DONATE_UNIT
            war_add(u["id"], pts)
            db.execute("UPDATE guild_war_member SET donated=donated+? WHERE week=? AND user_id=?",
                       (amount, w, u["id"]))
    if insufficient:
        return await update.message.reply_text("💸 سکه‌ات کافی نیست.")
    await update.message.reply_text(
        f"🏰 {amount:,} سکه به خزانه‌ی جنگ انجمنت اهدا کردی!\n✨ +{pts} امتیاز برای انجمن.\n"
        f"💰 سقف باقی‌مانده‌ی اهدای این هفته: {remaining - amount:,} سکه. بنویس «جنگ انجمن».")


@command("اهدا", args=True)
async def cmd_donate_dispatch(update, ctx, args):
    """«اهدا سنگ ۱۰» برای شهر و «اهدا ۱۰۰۰» برای جنگ انجمن؛ بدون تداخل دستورها."""
    if len(args) >= 2 and args[0] in CITY_RESOURCE_COST:
        return await cmd_city_donate(update, ctx, args)
    return await cmd_donate(update, ctx, args)


# ============================== v12: ویترین (لقب، قاب کارت، تغییر نام) ==============================
RENAME_COST = 5000
TITLES_SHOP = [  # (کلید، نمایش، قیمت)
    ("knight", "⚔️ شوالیه‌ی الدوریا", 3000), ("sage", "📜 خردمند", 3000), ("lucky", "🍀 خوش‌شانس", 4000),
    ("shadow", "🌑 سایه‌ی شب", 5000), ("merchant", "💰 تاجر بزرگ", 8000), ("slayer", "🐉 اژدها‌کش", 12000),
    ("phoenix", "🔥 ققنوس", 25000), ("starborn", "🌟 ستاره‌زاده", 40000), ("lord", "👑 لرد", 80000),
    ("eternal", "🏛 جاودانه", 150000),
]
SPECIAL_TITLES = {"arena_champ": "🏟 قهرمان آرنا", "war_champ": "🏰 فاتح جنگ انجمن"}
FRAMES = {  # کلید: (نام، قیمت، رنگ)
    "classic": ("💙 آبی کلاسیک", 0, (91, 116, 181)),
    "frost": ("❄️ یخی", 10000, (120, 210, 240)),
    "emerald": ("💚 زمردی", 10000, (70, 200, 130)),
    "ember": ("🔥 آتشین", 12000, (230, 90, 50)),
    "gold": ("🏅 طلایی", 15000, (230, 190, 70)),
    "royal": ("💜 ارغوانی سلطنتی", 20000, (160, 90, 230)),
    "obsidian": ("🖤 ابسیدین نقره‌ای", 30000, (200, 200, 215)),
}
CS_PER_PAGE = 6


def title_label(key):
    for k, label, _p in TITLES_SHOP:
        if k == key:
            return label
    if key in SPECIAL_TITLES:
        return SPECIAL_TITLES[key]
    if key.startswith("rb") and key[2:].isdigit():
        return rebirth_title(int(key[2:]))
    return ""


def cosmetics_owned(uid, kind):
    owned_keys = {r["key"] for r in db.execute("SELECT key FROM cosmetics WHERE user_id=? AND kind=?", (uid, kind))}
    if kind == "frame":
        owned_keys.add("classic")
    return owned_keys


def equipped_title(uid):
    u = user_by_id(uid)
    if u and u["title_key"] and u["title_key"] in cosmetics_owned(uid, "title"):
        return title_label(u["title_key"])
    return ""


def frame_color(u):
    key = u["frame_key"] if u["frame_key"] in FRAMES else "classic"
    return FRAMES[key][2]


def cs_items(uid, kind):
    """فهرست قابل‌نمایش: [(کلید، نام، قیمت یا None برای ویژه)]"""
    owned_keys = cosmetics_owned(uid, kind)
    if kind == "title":
        items = [(k, label, price) for k, label, price in TITLES_SHOP]
        items += [(k, title_label(k), None) for k in sorted(owned_keys) if k not in {i[0] for i in items}]
        return items
    return [(k, v[0], v[1]) for k, v in FRAMES.items()]


def cs_home(uid):
    u = user_by_id(uid)
    cur_t = equipped_title(uid) or "—"
    cur_f = FRAMES[u["frame_key"] if u["frame_key"] in FRAMES else "classic"][0]
    text = ("🛍 <b>ویترین الدوریا</b>\n━━━━━━━━━━━━━━\n"
            f"💰 سکه‌ات: <b>{u['coins']:,}</b>\n\n"
            f"🏅 لقب فعلی: {html.escape(cur_t)}\n🖼 قاب کارت: {html.escape(cur_f)}\n\n"
            "اینجا سکه‌هات رو به هویت و اعتبار تبدیل کن:\n"
            "• 🏅 <b>لقب‌ها</b> کنار اسمت توی «وضعیت قهرمان» می‌درخشن\n"
            "• 🖼 <b>قاب‌ها</b> رنگ کارت تصویری قهرمانت رو عوض می‌کنن\n"
            f"• ✏️ «تغییر نام [اسم جدید]» — {RENAME_COST:,} سکه\n\n"
            "🎖 لقب‌های ویژه (تولد دوباره، آرنا، جنگ انجمن) با افتخارآفرینی رایگان باز می‌شن.")
    kb = Markup([[Btn("🏅 لقب‌ها", f"cs:{uid}:ls:title:0"), Btn("🖼 قاب‌ها", f"cs:{uid}:ls:frame:0")]])
    return text, kb


def cs_list(uid, kind, page):
    u = user_by_id(uid)
    items = cs_items(uid, kind)
    pages = max(1, (len(items) + CS_PER_PAGE - 1) // CS_PER_PAGE)
    page = max(0, min(page, pages - 1))
    owned_keys = cosmetics_owned(uid, kind)
    cur = u["title_key"] if kind == "title" else (u["frame_key"] or "classic")
    head = "🏅 <b>لقب‌ها</b>" if kind == "title" else "🖼 <b>قاب‌های کارت</b>"
    lines = [f"{head}  (صفحه {fa(page + 1)} از {fa(pages)})", "━━━━━━━━━━━━━━", f"💰 سکه‌ات: {u['coins']:,}", ""]
    rows = []
    for key, label, price in items[page * CS_PER_PAGE:(page + 1) * CS_PER_PAGE]:
        if key in owned_keys:
            state = "✅ فعال" if key == cur else "✔️ داری"
            lines.append(f"{label} — {state}")
            if key != cur:
                rows.append([Btn(f"✨ فعال‌سازی: {label}", f"cs:{uid}:eq:{kind}:{key}")])
        else:
            lines.append(f"{label} — 💰 {price:,}")
            rows.append([Btn(f"🛒 {label} • {price:,}", f"cs:{uid}:buy:{kind}:{key}")])
    nav = []
    if page > 0:
        nav.append(Btn("◀️ قبلی", f"cs:{uid}:ls:{kind}:{page - 1}"))
    if page < pages - 1:
        nav.append(Btn("بعدی ▶️", f"cs:{uid}:ls:{kind}:{page + 1}"))
    if nav:
        rows.append(nav)
    if kind == "title" and u["title_key"]:
        rows.append([Btn("🚫 بدون لقب", f"cs:{uid}:eq:title:none")])
    rows.append([Btn("⬅️ ویترین", f"cs:{uid}:home:x:0")])
    return "\n".join(lines), Markup(rows)


def cs_buy(uid, kind, key):
    prices = {k: p for k, _l, p in TITLES_SHOP} if kind == "title" else {k: v[1] for k, v in FRAMES.items()}
    labels = {k: l for k, l, _p in TITLES_SHOP} if kind == "title" else {k: v[0] for k, v in FRAMES.items()}
    if key not in prices:
        return False, "این مورد نامعتبره."
    with tx():
        if key in cosmetics_owned(uid, kind):
            return False, "این رو قبلاً داری."
        if not spend(uid, prices[key]):
            return False, f"سکه‌ات کافی نیست! قیمت: {prices[key]:,}"
        db.execute("INSERT OR IGNORE INTO cosmetics(user_id, kind, key) VALUES(?,?,?)", (uid, kind, key))
        col = "title_key" if kind == "title" else "frame_key"
        db.execute(f"UPDATE users SET {col}=? WHERE id=?", (key, uid))
    return True, f"🛍✨ «{labels[key]}» مال توئه و فعال شد! (−{prices[key]:,} سکه)"


def cs_equip(uid, kind, key):
    col = "title_key" if kind == "title" else "frame_key"
    if key == "none" and kind == "title":
        db.execute("UPDATE users SET title_key='' WHERE id=?", (uid,))
        return True, "لقب برداشته شد."
    if key not in cosmetics_owned(uid, kind) or (kind == "frame" and key not in FRAMES):
        return False, "این مورد رو نداری."
    db.execute(f"UPDATE users SET {col}=? WHERE id=?", (key, uid))
    return True, "فعال شد ✨"


@command("ویترین", "vitrine", "فروشگاه زیبایی")
async def cmd_vitrine(update, ctx, args):
    u = get_user(update.effective_user)
    text, kb = cs_home(u["id"])
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


async def cb_cosmetics(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 5 or not parts[1].isdigit() or parts[2] not in ("home", "ls", "buy", "eq") \
            or (parts[2] != "home" and parts[3] not in ("title", "frame")):
        return await q.answer()
    uid, act, kind, key = int(parts[1]), parts[2], parts[3], parts[4]
    if q.from_user.id != uid:
        return await q.answer("این ویترین برای تو نیست؛ خودت «ویترین» رو بزن.", show_alert=True)
    if act == "home":
        await q.answer()
        text, kb = cs_home(uid)
        return await safe_edit(q, text, kb, parse_mode="HTML")
    if act == "ls":
        await q.answer()
        text, kb = cs_list(uid, kind, int(key) if key.isdigit() else 0)
        return await safe_edit(q, text, kb, parse_mode="HTML")
    ok, msg = cs_buy(uid, kind, key) if act == "buy" else cs_equip(uid, kind, key)
    await q.answer(msg, show_alert=not ok)
    if ok:
        text, kb = cs_list(uid, kind, 0)
        await safe_edit(q, text, kb, parse_mode="HTML")


@command("تغییر نام", "rename", args=True)
async def cmd_rename(update, ctx, args):
    u = get_user(update.effective_user)
    new = clean_name(" ".join(args)) if args else ""
    if not args:
        return await update.message.reply_text(f"✏️ مثال: تغییر نام ارس\nهزینه: {RENAME_COST:,} سکه • ۲ تا ۱۶ حرف (فارسی/انگلیسی/عدد)")
    if not NAME_RE.fullmatch(new):
        return await update.message.reply_text("❌ اسم باید ۲ تا ۱۶ حرف (فارسی/انگلیسی/عدد) باشه.")
    if new == u["name"]:
        return await update.message.reply_text("این همون اسم فعلیته 😅")
    try:
        with tx():
            if not spend(u["id"], RENAME_COST):
                raise _Early(update.message.reply_text(f"💸 برای تغییر نام {RENAME_COST:,} سکه لازمه."))
            db.execute("UPDATE users SET name=? WHERE id=?", (new, u["id"]))
    except _Early as _e:
        return await _e.coro
    await update.message.reply_text(f"✅ از این به بعد اسمت «{new}» هست! (−{RENAME_COST:,} سکه)")


@command("مهارت", "skill")
async def cmd_skill(update, ctx, args):
    u = get_user(update.effective_user)
    sk = SKILLS.get(u["cls"])
    if not sk:
        return await update.message.reply_text("کلاس تو مهارت فعالی نداره.")
    await update.message.reply_text(
        f"{sk[0]} <b>{sk[1]}</b>\n━━━━━━━━━━━━━━\n{sk[2]}\n\n"
        "🗺 توی ماجراجویی، وقتی برخورد مناسب پیش بیاد دکمه‌ی مهارت ظاهر می‌شه؛ هر سفر فقط یک‌بار قابل استفاده‌ست.",
        parse_mode="HTML")


# ============================== v12: راهنمای الدوریا (بازطراحی‌شده) ==============================
GUIDE_TOPICS = [("classes", "⚔️ کلاس‌ها و مهارت"), ("races", "🧬 نژادها"), ("level", "⭐ لول و تولد دوباره"),
                ("gear", "🎒 تجهیزات و آهنگری"), ("shop", "🛒 فروشگاه و کمیابی"), ("adv", "🗺 ماجراجویی"),
                ("dungeon", "🕳 سرداب"), ("pets", "🐾 همراه‌ها"), ("arena", "🏟 آرنا"),
                ("guild", "🏰 انجمن و جنگ"), ("fame", "🌠 شهرت و فصل"), ("events", "🎪 رویدادها"),
                ("abyss", "🌌 پرتگاه و آثار جاودان"), ("city", "🏰 شهرسازی و پادشاهی"), ("vitrine", "🛍 ویترین"), ("eco", "💰 اقتصاد"),
                ("fight", "👹 غول، دوئل و دزدی")]
_GL = "━━━━━━━━━━━━━━"


def guide_text(topic):
    if topic == "classes":
        rows = []
        for k, (name, desc) in CLASSES.items():
            sk = SKILLS[k]
            rows.append(f"{name}\n   ▫️ مزیت دائمی: {desc}\n   ✨ مهارت فعال: <b>{sk[1]}</b> — {sk[2]}")
        return (f"⚔️ <b>کلاس‌ها و مهارت‌های فعال</b>\n{_GL}\nکلاس رو موقع ساخت قهرمان انتخاب می‌کنی و تغییر نمی‌کنه. "
                "هر کلاس یه مزیت دائمی، یه مهارت فعال و وسایل اختصاصی توی فروشگاه داره.\n\n" + "\n\n".join(rows) +
                "\n\n💡 <i>مهارت فعال توی ماجراجویی ظاهر می‌شه و هر سفر فقط یک‌بار قابل استفاده‌ست؛ بنویس «مهارت» تا مال خودت رو ببینی.</i>"
                "\n🗡 <i>شمشیرهای عمومی فقط مخصوص جنگجو و نینجاست.</i>")
    if topic == "races":
        return (f"🧬 <b>نژادها</b>\n{_GL}\nنژاد، شخصیت حماسی قهرمانته. هر نژاد یه مزیت و یه محدودیت متعادل داره:\n\n"
                + "\n\n".join(f"{v[0]} <b>{v[1]}</b> ({v[2]})\n   ✅ {v[3]}\n   ⚠️ {v[4]}" for v in RACES.values()) +
                "\n\n💡 <i>انتخاب نژاد یک‌باره و دائمیه. بازیکن‌های قدیمی با «نژاد» انتخاب می‌کنن. روی XP، کار، ماجراجویی، نبرد و دزدی اثر داره.</i>")
    if topic == "level":
        ul = "\n".join(f"   🔓 لول {fa(lv)}: {t}" for lv, t in sorted(UNLOCK_TEXT.items()))
        return (f"⭐ <b>لول و تولد دوباره</b>\n{_GL}\nحداکثر لول <b>{fa(LEVEL_CAP)}</b>. XP از کار، ماجراجویی، سرداب، غول‌ها، آرنا، "
                f"ماموریت‌ها و مدال‌ها میاد.\n\n<b>قابلیت‌هایی که با لول باز می‌شن:</b>\n{ul}\n\n"
                f"✨ <b>تولد دوباره</b> (از لول {fa(LEVEL_CAP)})\nسطح و XPت ریست می‌شه ولی هر ستاره بونوس دائمی می‌ده: "
                f"+{fa(int(PRESTIGE_XP_PER_STAR * 100))}٪ XP و +{fa(int(PRESTIGE_COIN_PER_STAR * 100))}٪ سکه‌ی کار/غنیمت، "
                f"پاداش سکه و شهرت، لقب ویژه و مدال. تا {fa(PRESTIGE_MAX)} ستاره! سکه، بانک، وسایل، همراه و انجمنت می‌مونن.\n"
                "بنویس «تولد دوباره».")
    if topic == "gear":
        return (f"🎒 <b>تجهیزات و آهنگری</b>\n{_GL}\n۴ جایگاه داری:\n"
                "   ⛏ <b>ابزار</b> → سکه‌ی بیشتر در هر کار\n   ⚔️ <b>سلاح</b> → شانس پیروزی\n"
                "   🛡 <b>زره</b> → کاهش خسارت و جان بیشتر\n   🍀 <b>طلسم</b> → جایزه‌ی بیشتر\n\n"
                "بهترین وسیله‌ی هر جایگاه خودکار فعال می‌شه. با «آهنگری» وسیله رو تا +۱۰ ارتقا بده؛ هر مرحله ریسک شکست داره.\n\n"
                "💰 فروش وسیله به نصف قیمت می‌ره، ولی وسیله‌هایی که از ماجراجویی/سرداب پیدا کردی فقط ۲٪ قیمتشون "
                "رو برمی‌گردونن (برای حفظ تعادل اقتصاد). بنویس «کوله» برای دیدن وسایل.")
    if topic == "shop":
        rar = "\n".join(f"   {v[0]} <b>{v[1]}</b> — {v[2]}" for v in RARITY.values())
        return (f"🛒 <b>فروشگاه و کمیابی</b>\n{_GL}\nفروشگاه دسته‌بندی شده و برای هر وسیله قیمت، قدرت، ویژگی و لول موردنیاز "
                f"رو نشون می‌ده. وسیله‌های قفل‌شده شرط بازشدنشون رو می‌گن (🔒).\n\n<b>درجه‌های کمیابی:</b>\n{rar}\n\n"
                "💡 <i>وسایل Epic و Legendary معمولاً از لول‌های بالا باز می‌شن؛ بعضی غنیمت‌های ویژه فقط از ماجراجویی و سرداب میان.</i>")
    if topic == "adv":
        zl = "\n".join(f"   {z['emoji']} {z['name']} — لول {fa(z['lvl'])}+ {'⭐' * z['id']}" for z in ZONES)
        return (f"🗺 <b>ماجراجویی</b>\n{_GL}\nکار = درآمد معمولی • سرداب = نبرد سخت • <b>ماجراجویی = اکتشاف و غنیمت</b>.\n\n"
                "<b>هر سفر چهار مرحله داره:</b>\n   ۱️⃣ ۳ برخورد پشت‌سرهم، با انتخاب مسیر قبل از هرکدوم\n"
                "   ۲️⃣ مرحله‌ی نهایی: باس منطقه یا گنجینه‌ی باستانی\n\n"
                "<b>سه مسیر:</b> 🌲 امن • ⛰ پرخطر (غنیمت و شانس کمیاب بیشتر) • 🌫 ناشناخته (غافلگیری!)\n"
                "<b>برخوردها:</b> دشمن (نبرد، دزدکی، فرار)، رویداد تصادفی با انتخاب، و صندوق گنج. دشمن نخبه ⭐ سخت‌تره ولی ارزشمندتره.\n\n"
                "❤️ جان محدوده؛ معجون خودکار نجاتت می‌ده و هر لحظه می‌تونی با غنیمتت برگردی. اگه بمیری غنیمت سفر از دست می‌ره.\n"
                "✨ مهارت فعال کلاست رو هم یادت نره!\n\n"
                f"<b>مناطق:</b>\n{zl}\n\n🧭 «اکتشاف» پاداش‌های یک‌باره‌ی هر منطقه رو نشون می‌ده.")
    if topic == "dungeon":
        return (f"🕳 <b>سرداب</b>\n{_GL}\nنبرد ۳مرحله‌ای؛ مرحله‌ی آخر باس سرداب. هر مرحله یا می‌جنگی (ریسک و پاداش بالا) یا دزدکی رد می‌شی.\n\n"
                "• دشمن‌ها و خسارتشون با لول و قدرت تو بزرگ می‌شن\n• معجون جونت رو نجات می‌ده\n"
                "• اگه بمیری غنیمت از دست می‌ره\n• اگه زنده بیرون بیای: سکه، XP، شهرت و غنیمت Rare/Epic (و گاهی غنیمت ویژه‌ی سرداب)\n\n"
                "⏳ هر ساعت یک‌بار • لول ۹+")
    if topic == "abyss":
        return (f"🌌 <b>ELDORIA: THE ABYSS — پرتگاه</b>\n{_GL}\nپرتگاه یک مسیر اکتشافی ۵۰ طبقه‌ای است؛ هرچه پایین‌تر بروی، منابع ارزشمندتر و نگهبانان مرگبارتر می‌شوند.\n\n"
                "⛏ <b>استخراج:</b> هر بار یک واحد انرژی و یک واحد دوام کلنگ مصرف می‌کند. هر سه استخراج موفق، یک طبقه پیش می‌روی.\n"
                "⚡ انرژی هر ۴۵ دقیقه یک واحد بازیابی می‌شود؛ کلنگ را با «تعمیر کلنگ» تعمیر کن.\n"
                "👹 در طبقات ۱۰، ۲۰، ۳۰، ۴۰ و ۵۰ نگهبانان ویژه منتظرند؛ برای مبارزه «حمله پرتگاه» را بنویس.\n"
                "🏛 <b>آثار جاودان:</b> پنج اثر با عرضه‌ی جهانی محدود وجود دارد. کشف آن‌ها به عمق زیاد و شانس بسیار پایین نیاز دارد؛ پس از تمام‌شدن نسخه‌ها، دیگر ساخته نمی‌شوند.\n\n"
                "فرمان‌ها: «پرتگاه»، «استخراج»، «حمله پرتگاه»، «کیسه پرتگاه»، «ابزار پرتگاه»، «تعمیر کلنگ»، «اهدای پرتگاه»، «آثار جاودان» و «تاریخچه آثار».\n"
                "برای کمک به شهر گروه، سنگ یا آهن را با «اهدای پرتگاه سنگ ۲۰» به خزانه منتقل کن.\n"
                "<i>توجه: محدودیت جهانی آثار در محدوده‌ی همان دیتابیس مشترک بازی اعمال می‌شود.</i>")
    if topic == "city":
        buildings = "\n".join(f"   {label} — {desc}" for label, desc in CITY_BUILDINGS.values())
        specialties = "\n".join(f"   {key} — {value[0]}: {value[1]}" for key,value in CITY_SPECIALTIES.items())
        return (f"🏰 <b>شهرسازی و پادشاهی</b>\n{_GL}\nهر گروه می‌تواند سرزمین خودش را بسازد؛ خزانه‌ی مشترک، ساختمان‌ها، پروژه‌های عمرانی و آوازه‌ی شهر با همکاری اعضا رشد می‌کنند.\n\n"
                "<b>فرمان‌های اصلی:</b>\n"
                "• «شهر» — ورود به تالار پادشاهی و دیدن صفحه‌های شهر\n"
                "• «کمک شهر چوب ۱۰» — کمک به خزانه\n"
                "• «کمک پروژه چوب ۱۰۰» — پیشبرد طرح عمرانی جاری\n"
                "• «ارتقای ساختمان آهنگری» — ساخت‌وساز با منابع خزانه\n"
                "• «نام شهر نام تازه» و «شعار شهر متن شعار» — ویژه‌ی مدیران گروه\n"
                "• «تخصص شهر industry» — انتخاب گرایش دائمی شهر توسط مدیر گروه\n\n"
                "<b>مناطق و بناها:</b>\n" + buildings + "\n\n"
                "<b>گرایش‌های پادشاهی:</b>\n" + specialties + "\n\n"
                "🧭 <b>طرح‌های عمرانی:</b> اعضا با اهدای منبع موردنیاز، پروژه‌ی فعال را پیش می‌برند. با تکمیل هر طرح، آوازه‌ی پادشاهی افزایش می‌یابد و پروژه‌ی بعدی آغاز می‌شود.\n"
                "🏅 <b>افتخارات:</b> با ساخت بناها، تکمیل پروژه‌ها و رشد شهر، نشان‌های ویژه باز می‌شوند و آوازه‌ی پادشاهی را بالا می‌برند.\n"
                "🏆 <b>رقابت:</b> آوازه، سطح شهر، بناها و مشارکت اعضا در شناخته‌شدن پادشاهی نقش دارند.\n"
                "<i>شکوه یک شهر را یک نفر نمی‌سازد؛ نامش با تلاش همه‌ی شهروندان جاودانه می‌شود.</i>")
    if topic == "pets":
        return (f"🐾 <b>همراه‌ها</b>\n{_GL}\nاز تخم‌ها همراه به دنیا میاد (از فروشگاه یا رویدادها). همراه رو غذا بده و باهاش بازی کن تا رشد کنه؛ "
                "هر گونه بونوس مخصوص خودش رو داره (XP، سکه، شانس، دفاع...). همراه‌ها می‌تونن به سفر برن و غنیمت بیارن.\n\n"
                "بنویس «همراه»، «تخم‌ها» و «برترین همراه‌ها».")
    if topic == "arena":
        return (f"🏟 <b>آرنای هفتگی</b>\n{_GL}\nرقابت رتبه‌دار بین قهرمان‌ها؛ هر هفته (شنبه تا جمعه) از صفر شروع می‌شه.\n\n"
                f"• از لول {fa(ARENA_MIN_LEVEL)} باز می‌شه • روزی {fa(ARENA_DAILY_TRIES)} نبرد\n"
                "• حریف از بین بازیکن‌های هم‌قدرت تو انتخاب می‌شه (او مطلع نمی‌شه و چیزی از دست نمی‌ده)\n"
                "• برد = امتیاز + سکه + XP، باخت = ضرر کوچیک\n"
                "• پایان هفته: 🥇🥈🥉 و ۱۰ نفر اول جایزه‌ی سکه و شهرت می‌گیرن؛ قهرمان هفته لقب «🏟 قهرمان آرنا» رو می‌بره\n\n"
                "بنویس «آرنا» و «برترین آرنا».")
    if topic == "guild":
        return (f"🏰 <b>انجمن و جنگ انجمن‌ها</b>\n{_GL}\nانجمن بساز یا عضو شو تا بونوس سکه‌ی کار بگیری و با هم غول بزنید.\n\n"
                "⚔️ <b>جنگ انجمن‌ها (هفتگی):</b> فعالیت اعضا امتیاز می‌سازه — ماجراجویی کامل، باس منطقه، سرداب، پیروزی آرنا، غول گروه و "
                f"«اهدا [مبلغ]» (هر {fa(WAR_DONATE_UNIT)} سکه = ۱ امتیاز). انجمن‌های برتر جایزه و لقب «🏰 فاتح جنگ انجمن» می‌گیرن.\n\n"
                f"💍 ازدواج بونوس +{fa(MARRY_BONUS)}٪ سکه‌ی کار می‌ده (با «ازدواج» روی پیام طرف ریپلای کن).\n"
                "بنویس «جنگ انجمن»، «انجمن‌ها» و «دوست».")
    if topic == "fame":
        tl = "\n".join(f"   {'🌠' if i else '▫️'} {n} — از {fa(t)} شهرت" for i, (t, n) in enumerate(FAME_TITLES))
        return (f"🌠 <b>شهرت و فصل</b>\n{_GL}\n<b>شهرت دائمی</b> هیچ‌وقت پاک نمی‌شه و با کارهای ارزشمند زیاد می‌شه: غول‌کشی، باس منطقه، "
                "اکتشاف کامل، سرداب، مدال‌ها، آهنگری +۵/+۱۰، تولد دوباره، دعوت دوستان و رتبه‌ی فصل و آرنا.\n\n"
                f"<b>عنوان‌های شهرت:</b>\n{tl}\n\n🌟 <b>امتیاز فصل</b> جداست و هر فصل ریست می‌شه؛ برندگان فصل جایزه می‌گیرن.\n"
                "بنویس «برترین شهرت» و «فصل».")
    if topic == "events":
        evs = "\n".join(f"   {name} (×{m:g}) — {desc}" for _k, name, m, _c, desc, _f in
                        [(e[0], e[1], GOLDEN_FRIDAY if e[2] is None else e[2], e[3], e[4], e[5]) for e in SCHEDULED_EVENTS])
        return (f"🎪 <b>رویدادها</b>\n{_GL}\nتقویم الدوریا با جشن‌های ایرانی و زمان‌های طلایی پر شده. توی رویداد فعال، XP، سکه‌ی کار و "
                f"غنیمت ماجراجویی بیشتر می‌شن (بزرگ‌ترین ضریب فعال، بدون جمع‌شدن):\n\n{evs}\n\n"
                "ربات اولین باری که جشن بزرگی شروع بشه توی گروه‌ها خبر می‌ده. بنویس «رویداد» برای دیدن رویدادهای فعال و بعدی.")
    if topic == "vitrine":
        return (f"🛍 <b>ویترین</b>\n{_GL}\nجایی برای خرج‌کردن سکه روی هویت و اعتبار:\n\n"
                "• 🏅 <b>لقب‌ها</b> — کنار اسمت توی «وضعیت قهرمان» می‌درخشن\n• 🖼 <b>قاب‌ها</b> — رنگ کارت تصویری قهرمانت\n"
                f"• ✏️ <b>تغییر نام</b> — {fa(RENAME_COST)} سکه\n\n🎖 لقب‌های ویژه (تولد دوباره، قهرمان آرنا، فاتح جنگ انجمن) فقط با افتخارآفرینی به دست میان.\n"
                "بنویس «ویترین».")
    if topic == "eco":
        return (f"💰 <b>اقتصاد</b>\n{_GL}\n• «کار» هر چند دقیقه سکه می‌ده\n• «بانک» سکه‌ت رو امن نگه می‌داره و سود می‌ده\n"
                "• «بازار» برای خرید و فروش وسیله بین بازیکن‌هاست (کارمزد دارد)\n• «انتقال» برای فرستادن سکه (سقف روزانه داره)\n"
                "• «جایزه»، «ماموریت» و «چرخ» درآمد جانبی‌ان\n• «سرآغاز» ماموریت‌های نوآموز با جایزه‌ی خوب\n\n"
                "💡 <i>سکه‌هات رو توی ویترین، آهنگری، همراه‌ها و اهدا به انجمن خرج کن؛ اقتصاد با خرج‌کردن زنده می‌مونه.</i>")
    return (f"👹 <b>غول، دوئل و دزدی</b>\n{_GL}\n• «غول» وضعیت غول گروه رو نشون می‌ده؛ با «حمله» بهش ضربه بزن\n"
            "• «غول جهانی» و «حمله جهانی» برای نبرد بزرگ همه‌ی گروه‌ها\n• «دوئل [مبلغ]» (ریپلای) شرط‌بندی یک‌به‌یک با دوست\n"
            "• «دزدی» (ریپلای) ریسک داره؛ قفل و زره دفاع می‌کنن\n• «شرط [مبلغ]» برای شانس‌آزمایی\n\n"
            "🏟 برای رقابت رتبه‌دار «آرنا» رو امتحان کن.")


def guide_menu_kb(uid):
    rows, row = [], []
    for k, label in GUIDE_TOPICS:
        row.append(Btn(label, f"gd:{uid}:{k}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return Markup(rows)


GUIDE_INTRO = (f"📖 <b>راهنمای الدوریا</b>\n{_GL}\nدانشنامه‌ی کامل بازی؛ از اولین قدم تا افسانه‌شدن.\n"
               "یه موضوع رو انتخاب کن 👇\n\n<i>برای شروع قدم‌به‌قدم، «سرآغاز» رو بزن و جایزه بگیر.</i>")


@command("راهنمای الدوریا", "guide", "الدوریا", "دانشنامه")
async def cmd_guide(update, ctx, args):
    await update.message.reply_text(GUIDE_INTRO, parse_mode="HTML", reply_markup=guide_menu_kb(update.effective_user.id))


async def cb_guide(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) != 3 or not parts[1].isdigit():
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این راهنما رو خودت باز کن: «راهنمای الدوریا»", show_alert=True)
    await q.answer()
    if parts[2] == "menu":
        return await safe_edit(q, GUIDE_INTRO, guide_menu_kb(uid), parse_mode="HTML")
    if parts[2] not in dict(GUIDE_TOPICS):
        return
    db.execute("UPDATE users SET guide_seen=guide_seen|1 WHERE id=?", (uid,))
    kb = Markup([[Btn("📖 فهرست راهنما", f"gd:{uid}:menu")]])
    await safe_edit(q, guide_text(parts[2]), kb, parse_mode="HTML")


# ============================== v12: اکتشاف (متن زیباتر) ==============================
@command("اکتشاف", "explore")
async def cmd_explore(update, ctx, args):
    u = get_user(update.effective_user)
    prog = {r["zone"]: r for r in db.execute("SELECT * FROM zone_progress WHERE user_id=?", (u["id"],))}
    lvl = level_of(u["xp"])
    lines = ["🧭 <b>اکتشاف الدوریا</b>", _GL,
             "نقشه ۶ منطقه داره و هر منطقه ۲ ماموریت یک‌باره:",
             "🏁 <b>اکتشاف کامل</b> — سفر رو تا مرحله‌ی نهایی ببر",
             "👑 <b>شکار باس</b> — باس منطقه رو شکست بده", ""]
    done, nxt = 0, None
    for z in ZONES:
        p = prog.get(z["id"])
        c_ok, b_ok = bool(p and p["clears"]), bool(p and p["boss_kills"])
        done += c_ok + b_ok
        if lvl < z["lvl"] and not is_admin(u["id"]):
            lines.append(f"🔒 <b>{z['name']}</b> — <i>از لول {fa(z['lvl'])} باز می‌شه</i>\n")
            continue
        if nxt is None and not (c_ok and b_ok):
            nxt = z
        clears = f"  <i>({fa(p['clears'])} بار)</i>" if p and p["clears"] else ""
        lines.append(f"{z['emoji']} <b>{z['name']}</b> {'⭐' * z['id']}{clears}\n"
                     f"   {'✅' if c_ok else '⬜️'} اکتشاف کامل  ➜  💰 {fa(z['id'] * 400)} • 🌠 {fa(z['id'] * 10)}\n"
                     f"   {'✅' if b_ok else '⬜️'} {z['boss'][0]} {z['boss'][1]}  ➜  💰 {fa(z['id'] * 800)} • 🌠 {fa(z['id'] * 15)}\n"
                     f"   🎁 غنیمت ویژه‌ی باس: {ITEMS[z['relic']][0]}\n")
    total = len(ZONES) * 2
    lines.append(f"📈 <b>پیشرفت کلی:</b> {fa(done)} از {fa(total)}\n{bar(done, total, 12)}")
    if nxt:
        lines.append(f"\n👉 <b>قدم بعدی:</b> «ماجراجویی» ➜ {nxt['emoji']} {nxt['name']}")
    elif done >= total:
        lines.append("\n👑 همه‌ی مناطق رو فتح کردی؛ نقشه‌ی الدوریا مال توئه!")
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


# ============================== v12: راهنمای سریع ==============================
@command("راهنما", "help")
async def cmd_help(update, ctx, args):
    uid = update.effective_user.id
    await update.message.reply_text(
        f"⚔️ <b>الدوریا — میان‌بر دستورها</b>\n{_GL}\n"
        "🔥 <b>شروع قدرتمند</b>\nسرآغاز • کار • پوینت • جایزه\n\n"
        "🗺 <b>ماجراجویی</b>\nماجراجویی • اکتشاف • سرداب • جاده • پرتگاه\n\n"
        "⚔️ <b>نبرد و رقابت</b>\nآرنا • دوئل • غول • حمله • حمله پرتگاه • جنگ انجمن\n\n"
        "🏰 <b>پادشاهی</b>\nشهر • کمک شهر • کمک پروژه • ارتقای ساختمان • شهرهای برتر\n\n"
        "🛒 <b>رشد و ثروت</b>\nفروشگاه • کوله • آهنگری • بانک • بازار • ویترین\n\n"
        "🐾 <b>همراه و شانس</b>\nهمراه • تخم‌ها • چرخ • فال\n\n"
        "👤 <b>هویت</b>\nوضعیت قهرمان • نژاد • مهارت • کد قهرمان • تولد دوباره\n\n"
        "💍 <b>اجتماعی</b>\nانجمن • دوست • ازدواج • دعوت دوست\n\n"
        "🎪 <b>تقویم و تنظیمات</b>\nرویداد • فصل • یادآوری\n"
        f"{_GL}\n💡 <i>بازی فقط توی گروه فعاله. برای توضیح کامل هر بخش، دکمه‌ی زیر رو بزن.</i>",
        parse_mode="HTML", reply_markup=Markup([[Btn("📖 راهنمای کامل الدوریا", f"gd:{uid}:menu")]]))


# ============================== v12: فهرست بازیکن‌ها (فقط ادمین) ==============================
PLAYERS_PER_PAGE = 15


def _truncate_utf8(value, max_bytes):
    """متن را بدون شکستن نویسه‌ی چندبایتی، به سقف بایت محدود می‌کند."""
    raw = (value or "").encode("utf-8")[:max(0, max_bytes)]
    while raw:
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            raw = raw[:-1]
    return ""


def players_page(query, page):
    """فهرست صفحه‌بندی‌شده‌ی قهرمان‌ها با سطح، XP، سکه، شهرت و وضعیت فعالیت؛ بدون افشای آیدی تلگرام."""
    now = time.time()
    total = db.execute("SELECT COUNT(*) FROM users WHERE cls<>''").fetchone()[0]
    new_day = db.execute("SELECT COUNT(*) FROM users WHERE cls<>'' AND created>?", (now - 86400,)).fetchone()[0]
    new_week = db.execute("SELECT COUNT(*) FROM users WHERE cls<>'' AND created>?", (now - 7 * 86400,)).fetchone()[0]
    where, params = "cls<>''", []
    if query:
        like = "%" + query.replace("%", "").replace("_", "") + "%"
        where += " AND (name LIKE ? OR UPPER(hero_code) LIKE UPPER(?))"
        params += [like, like]
    count = db.execute(f"SELECT COUNT(*) FROM users WHERE {where}", params).fetchone()[0]
    pages = max(1, (count + PLAYERS_PER_PAGE - 1) // PLAYERS_PER_PAGE)
    page = max(0, min(page, pages - 1))
    rows = db.execute(f"SELECT users.*, COALESCE((SELECT MAX(ts) FROM chat_players p WHERE p.user_id=users.id),0) AS last_seen "
                      f"FROM users WHERE {where} ORDER BY xp DESC, fame DESC, prestige DESC, id "
                      f"LIMIT ? OFFSET ?", params + [PLAYERS_PER_PAGE, page * PLAYERS_PER_PAGE]).fetchall()
    lines = ["👑 <b>دفتر ثبت قهرمانان Eldoria</b>", "━━━━━━━━━━━━━━━━━━",
             f"🧙 قهرمانان ثبت‌نام‌کرده: <b>{total:,}</b> • 🆕 امروز: {new_day} • این هفته: {new_week}",
             "مرتب‌سازی پیش‌فرض: سطح قهرمان از بالاترین به پایین‌ترین"]
    if query:
        lines.append(f"🔎 جست‌وجو: «{html.escape(query)}» — {count:,} نتیجه")
    lines.append(f"📄 صفحه {page + 1} از {pages}\n")
    if not rows:
        lines.append("چیزی پیدا نشد.")
    for i, r in enumerate(rows, page * PLAYERS_PER_PAGE + 1):
        race = RACES.get(r["race"])
        seen = "🟢 فعال در هفته اخیر" if r["last_seen"] >= now - 7 * 86400 else "⚪ کم‌فعال/قدیمی"
        lines.append(f"{i}. <b>{html.escape(r['name'])}</b>{(' ' + stars(r['prestige'])) if r['prestige'] else ''}\n"
                     f"   ⚔️ لول {level_of(r['xp'])} • ✨ {r['xp']:,} XP • 💰 {r['coins']:,} سکه\n"
                     f"   🌠 شهرت {r['fame']:,} • {seen}"
                     + (f"\n   🧬 {race[0]}" if race else "") + f" • <code>{r['hero_code']}</code>")
    return "\n".join(lines), page, pages


def players_kb(uid, query, page, pages):
    # Telegram callback_data حداکثر ۶۴ بایت است (نه ۶۴ نویسه).
    q = (query or "").replace(":", "")
    nav = []
    if page > 0:
        target = page - 1
        prefix = f"pl:{uid}:{target}:"
        nav.append(Btn("◀️ قبلی", prefix + _truncate_utf8(q, 64 - len(prefix.encode("utf-8")))))
    if page < pages - 1:
        target = page + 1
        prefix = f"pl:{uid}:{target}:"
        nav.append(Btn("بعدی ▶️", prefix + _truncate_utf8(q, 64 - len(prefix.encode("utf-8")))))
    return Markup([nav]) if nav else None


@command("بازیکنان", "بازیکن‌ها", "players", admin=True, args=True)
async def cmd_players(update, ctx, args):
    # برای اینکه متن جست‌وجو در دکمه‌های صفحه‌بندی جا شود، سقف را برحسب بایت
    # از ابتدا اعمال می‌کنیم تا نتایج صفحه‌های بعدی با صفحه‌ی اول یکسان بمانند.
    query = _truncate_utf8(" ".join(args).strip().replace(":", ""), 24)
    text, page, pages = players_page(query, 0)
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=players_kb(update.effective_user.id, query, page, pages))


@command("ثروتمندترین بازیکنان", "بازیکنان ثروتمند", "playerwealth", admin=True)
async def cmd_players_wealth(update, ctx, args):
    rows = db.execute("SELECT u.name,u.coins+COALESCE(b.amount,0) AS wealth,u.fame,u.xp FROM users u "
                      "LEFT JOIN bank b ON b.user_id=u.id WHERE u.cls<>'' ORDER BY wealth DESC,u.xp DESC LIMIT 20").fetchall()
    lines=["💎 <b>گنجینه‌داران الدوریا</b>","━━━━━━━━━━━━━━━━━━"]
    lines += [f"{i}. <b>{html.escape(r['name'])}</b> — 💰 {r['wealth']:,} سکه | لول {level_of(r['xp'])}" for i,r in enumerate(rows,1)]
    await update.message.reply_text("\n".join(lines) if rows else "هنوز قهرمانی ثبت نشده.",parse_mode="HTML")


@command("مشهورترین بازیکنان", "بازیکنان مشهور", "playerfame", admin=True)
async def cmd_players_fame(update, ctx, args):
    rows=db.execute("SELECT name,fame,xp FROM users WHERE cls<>'' ORDER BY fame DESC,xp DESC LIMIT 20").fetchall()
    lines=["🌠 <b>نام‌آوران الدوریا</b>","━━━━━━━━━━━━━━━━━━"]
    lines += [f"{i}. <b>{html.escape(r['name'])}</b> — شهرت {r['fame']:,} | لول {level_of(r['xp'])}" for i,r in enumerate(rows,1)]
    await update.message.reply_text("\n".join(lines) if rows else "هنوز قهرمانی ثبت نشده.",parse_mode="HTML")


@command("فعال‌ترین بازیکنان", "بازیکنان فعال", "playeractive", admin=True)
async def cmd_players_active(update, ctx, args):
    rows=db.execute("SELECT u.name,u.xp,MAX(p.ts) AS seen FROM users u JOIN chat_players p ON p.user_id=u.id "
                    "WHERE u.cls<>'' GROUP BY u.id ORDER BY seen DESC LIMIT 20").fetchall()
    lines=["🔥 <b>قهرمانان پرتلاش هفته</b>","━━━━━━━━━━━━━━━━━━"]
    lines += [f"{i}. <b>{html.escape(r['name'])}</b> — لول {level_of(r['xp'])} | آخرین حضور: {fmt_time(max(0,time.time()-r['seen']))} پیش" for i,r in enumerate(rows,1)]
    await update.message.reply_text("\n".join(lines) if rows else "هنوز فعالیت گروهی ثبت نشده.",parse_mode="HTML")


async def cb_players(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":", 3)
    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return await q.answer()
    if int(parts[1]) != q.from_user.id or not is_admin(q.from_user.id):
        return await q.answer("این بخش فقط برای ادمینه.", show_alert=True)
    query = parts[3] if len(parts) > 3 else ""
    text, page, pages = players_page(query, int(parts[2]))
    await q.answer()
    await safe_edit(q, text, players_kb(q.from_user.id, query, page, pages), parse_mode="HTML")


# ============================== ELDORIA: THE ABYSS ==============================
ABYSS_MAX_FLOOR = 50
ABYSS_ENERGY_MAX = 8
ABYSS_ENERGY_SECONDS = 45 * 60
ABYSS_MINE_COOLDOWN = 45
ABYSS_HIT_COOLDOWN = 60
ABYSS_BOSSES = {
    10: ("سنگ‌خوار باستانی", "🪨", 2200),
    20: ("پادشاه آهنین", "⚙️", 6200),
    30: ("سایه‌بلع", "🌑", 14500),
    40: ("اژدهای تباهی", "🐉", 33000),
    50: ("امپراتور پرتگاه", "👑", 85000),
}
ABYSS_FLOOR_NAMES = {
    1: "دهانه‌ی خاموش", 5: "تالار ریشه‌های سنگی", 10: "قبرستان غول‌ها",
    15: "شکاف آهنین", 20: "تختگاه فراموش‌شده", 25: "دریای کریستال‌ها",
    30: "قلمرو سایه‌ها", 35: "دالان استخوانی", 40: "آشیانه‌ی تباهی",
    45: "مرز جهان مردگان", 50: "تاجگاه ابدی",
}
ABYSS_ARTIFACT_LINES = [
    "✨ برای یک لحظه، تمام صداهای پرتگاه خاموش شد... چیزی افسانه‌ای در دستانت می‌درخشید.",
    "🌌 سنگ‌ها کنار رفتند و رازی کهن خودش را به تو سپرد؛ چنین کشفی شاید دیگر تکرار نشود.",
    "👁️ حتی نگهبانان تاریکی هم عقب نشستند؛ تو چیزی پیدا کردی که نامش در افسانه‌هاست.",
]


def abyss_floor_name(floor):
    keys = [k for k in ABYSS_FLOOR_NAMES if k <= floor]
    return ABYSS_FLOOR_NAMES[max(keys)] if keys else "دهانه‌ی خاموش"


def abyss_required_level(floor):
    return min(30, 5 + max(0, floor - 1) // 2)


def abyss_player(uid):
    db.execute("INSERT OR IGNORE INTO abyss_players(user_id,energy_ts) VALUES(?,?)", (uid, time.time()))
    db.execute("INSERT OR IGNORE INTO abyss_bag(user_id) VALUES(?)", (uid,))
    row = db.execute("SELECT * FROM abyss_players WHERE user_id=?", (uid,)).fetchone()
    now = time.time()
    elapsed = max(0, now - (row["energy_ts"] or now))
    gained = int(elapsed // ABYSS_ENERGY_SECONDS)
    if gained:
        energy = min(ABYSS_ENERGY_MAX, row["energy"] + gained)
        new_ts = now if energy >= ABYSS_ENERGY_MAX else row["energy_ts"] + gained * ABYSS_ENERGY_SECONDS
        db.execute("UPDATE abyss_players SET energy=?,energy_ts=? WHERE user_id=?", (energy, new_ts, uid))
        row = db.execute("SELECT * FROM abyss_players WHERE user_id=?", (uid,)).fetchone()
    return row


def abyss_global_artifact(uid, floor):
    """Attempt a globally capped mint inside the caller's BEGIN IMMEDIATE transaction."""
    pool = db.execute("SELECT * FROM global_artifacts WHERE min_floor<=? AND minted<world_limit "
                      "AND artifact_key NOT IN (SELECT artifact_key FROM artifact_owners WHERE user_id=?) "
                      "ORDER BY min_floor", (floor,uid)).fetchall()
    if not pool:
        return None
    # احتمال پایه عمداً بسیار پایین است؛ عمق بیشتر فقط اندکی شانس را بالا می‌برد.
    chance = min(0.00022, 0.000012 + max(0, floor - 20) * 0.000004)
    if random.random() >= chance:
        return None
    weights = [max(1, (r["min_floor"] - 10) ** 2) for r in pool]
    chosen = random.choices(pool, weights=weights, k=1)[0]
    changed = db.execute("UPDATE global_artifacts SET minted=minted+1 WHERE artifact_key=? AND minted<world_limit",
                         (chosen["artifact_key"],)).rowcount
    if not changed:
        return None
    now = time.time()
    db.execute("INSERT INTO artifact_owners(artifact_key,user_id,acquired,floor) VALUES(?,?,?,?)",
               (chosen["artifact_key"], uid, now, floor))
    db.execute("INSERT INTO artifact_history(artifact_key,user_id,action,detail,ts) VALUES(?,?,?,?,?)",
               (chosen["artifact_key"], uid, "discovered", f"کشف در طبقه {floor}", now))
    return chosen["name"]


def abyss_overview(uid):
    a = abyss_player(uid)
    u = user_by_id(uid)
    lvl = level_of(u["xp"])
    bag = db.execute("SELECT * FROM abyss_bag WHERE user_id=?", (uid,)).fetchone()
    total_artifacts = db.execute("SELECT COUNT(*) FROM artifact_owners WHERE user_id=?", (uid,)).fetchone()[0]
    lines = ["🌌 <b>ELDORIA: THE ABYSS</b>", "<i>هرچه عمیق‌تر بروی، بازگشت دشوارتر می‌شود...</i>",
             "━━━━━━━━━━━━━━━━━━", f"📍 طبقه‌ی فعلی: <b>{a['floor']}</b> / {ABYSS_MAX_FLOOR} — {abyss_floor_name(a['floor'])}",
             f"🏔 عمیق‌ترین رکورد: طبقه‌ی {a['deepest']}",
             f"⚡ انرژی: {a['energy']}/{ABYSS_ENERGY_MAX}  |  ⛏ دوام کلنگ: {a['durability']}/30",
             f"🧭 پیشروی این طبقه: {a['progress']}/3", f"🎒 آثار جاودان کشف‌شده: {total_artifacts}",
             "━━━━━━━━━━━━━━━━━━", "🗝 هر سه استخراج موفق، تو را یک طبقه پایین‌تر می‌برد.",
             f"🔒 حداقل لول ورود به طبقه‌ی فعلی: {abyss_required_level(a['floor'])} (لول تو: {lvl})"]
    if a["floor"] == 50 and a["bosses_defeated"] >= 5:
        lines += ["", "👑 <b>تو امپراتور پرتگاه را شکست داده‌ای!</b>", "نامت برای همیشه در تالار فاتحان پرتگاه ثبت شد."]
    elif a["floor"] in ABYSS_BOSSES:
        boss = ABYSS_BOSSES[a["floor"]]
        state = db.execute("SELECT hp,max_hp FROM abyss_boss_state WHERE user_id=? AND floor=?", (uid,a["floor"])).fetchone()
        if state:
            lines += ["", f"⚠️ نگهبان این طبقه: {boss[1]} <b>{boss[0]}</b>", f"❤️ جان: {state['hp']:,}/{state['max_hp']:,}", "برای نبرد بنویس: حمله پرتگاه"]
        else:
            lines += ["", f"👁️ دروازه‌ی نگهبان {boss[0]} در این طبقه منتظر توست.", "برای آغاز نبرد بنویس: حمله پرتگاه"]
    lines += ["", "<b>فرمان‌ها</b>", "• استخراج — جست‌وجوی منابع و رازها", "• حمله پرتگاه — نبرد نوبتی با نگهبان (Extreme)", "• نبرد نگهبان — شکار غنیمت کمیاب از نگهبانان شکست‌خورده",
              "• رتبه پرتگاه  |  راهنمای پرتگاه — رتبه‌بندی و آموزش نبرد",
              "• کیسه پرتگاه — دیدن منابع", "• ابزار پرتگاه — وضعیت کلنگ", "• تعمیر کلنگ — تعمیر ابزار"]
    return "\n".join(lines)


@command("پرتگاه", "abyss")
async def cmd_abyss(update, ctx, args):
    u = get_user(update.effective_user)
    a = abyss_player(u["id"])
    await update.message.reply_text(abyss_overview(u["id"]), parse_mode="HTML")
    if a["floor"] in ABYSS_BOSSES and not (a["floor"] == 50 and a["bosses_defeated"] >= 5):
        boss_name = ABYSS_BOSSES[a["floor"]][0]
        await send_creature_photo(ctx, update.effective_chat.id, boss_name,
                                  f"👁️ <b>نگهبان طبقه‌ی {a['floor']}</b>\n{ABYSS_BOSSES[a['floor']][1]} {boss_name}\nبرای نبرد: «حمله پرتگاه»",
                                  parse_mode="HTML")


@command("استخراج", "mine abyss", level=5)
async def cmd_abyss_mine(update, ctx, args):
    uid = update.effective_user.id
    u = get_user(update.effective_user)
    now = time.time()
    error = None
    result = None
    encounter = None
    with tx():
        a = abyss_player(uid)
        lvl = level_of(u["xp"])
        need = abyss_required_level(a["floor"])
        if lvl < need:
            error = f"🔒 این عمق هنوز برای تو زود است. لول موردنیاز: {need}؛ لول تو: {lvl}"
        elif a["floor"] == 50 and a["bosses_defeated"] >= 5:
            error = "👑 تو پرتگاه را فتح کرده‌ای؛ این پایان افسانه‌ی توست."
        elif a["floor"] in ABYSS_BOSSES:
            error = "👁️ راه پیشروی بسته است؛ ابتدا با نگهبان این طبقه روبه‌رو شو: «حمله پرتگاه»."
        elif ab_active(uid):
            error = "⚔️ دشمنی سر راهت است! اول با او بجنگ یا فرار کن (دکمه‌های پیام نبرد؛ یا بنویس: حمله پرتگاه)."
        else:
            left = max(0, ABYSS_MINE_COOLDOWN - (now - a["last_mine"]))
            if left:
                error = f"⏳ غبار هنوز فرو ننشسته؛ {fmt_time(left)} دیگر می‌توانی استخراج کنی."
            elif a["energy"] <= 0:
                error = "⚡ انرژی‌ات تمام شده. هر ۴۵ دقیقه یک واحد انرژی بازیابی می‌شود."
            elif a["durability"] <= 0:
                error = "⛏ کلنگت از کار افتاده؛ با دستور «تعمیر کلنگ» دوباره آماده‌اش کن."
            else:
                db.execute("UPDATE abyss_players SET energy=energy-1,durability=durability-1,last_mine=? WHERE user_id=?", (now,uid))
                floor = a["floor"]
                stone = random.randint(1, 2 + floor // 12)
                iron = random.randint(0, 1 + floor // 18)
                crystal = 1 if floor >= 12 and random.random() < min(.45, .04 + floor * .007) else 0
                shard = 1 if floor >= 25 and random.random() < min(.22, .008 + floor * .003) else 0
                core = 1 if floor >= 40 and random.random() < .012 else 0
                db.execute("UPDATE abyss_bag SET stone=stone+?,iron=iron+?,crystal=crystal+?,void_shard=void_shard+?,ancient_core=ancient_core+? WHERE user_id=?",
                           (stone,iron,crystal,shard,core,uid))
                artifact = abyss_global_artifact(uid, floor) if floor >= 25 else None
                progress = a["progress"] + 1
                next_floor = floor
                if progress >= 3:
                    progress = 0
                    if floor < ABYSS_MAX_FLOOR:
                        next_floor = floor + 1
                db.execute("UPDATE abyss_players SET floor=?,progress=?,deepest=MAX(deepest,?) WHERE user_id=?",
                           (next_floor,progress,next_floor,uid))
                grant_xp(uid, 2 + floor // 8)
                encounter = ab_maybe_encounter(uid, user_by_id(uid), floor)
                result = (floor, stone, iron, crystal, shard, core, artifact, next_floor, a["energy"]-1, a["durability"]-1)
    if error:
        return await update.message.reply_text(error)
    floor, stone, iron, crystal, shard, core, artifact, next_floor, energy, durability = result
    lines = ["⛏ <b>ضربه‌ی کلنگ در دل تاریکی پیچید...</b>", f"📍 طبقه {floor} — {abyss_floor_name(floor)}",
             f"🪨 سنگ: +{stone}  |  ⚙️ آهن: +{iron}"]
    if crystal: lines.append(f"💎 کریستال کهن: +{crystal}")
    if shard: lines.append(f"🌑 تکه‌ی سایه: +{shard}")
    if core: lines.append(f"🔮 هسته‌ی باستانی: +{core}")
    if random.random() < min(.28, .06 + floor * .004):
        lines.append(random.choice(["🕯 صدایی از پشت دیوارها شنیدی؛ چیزی در این طبقه بیدار است...", "🦇 سایه‌ای از کنارت گذشت، اما چیزی برای تعقیب‌کردن پیدا نکردی.", "🧭 نشانه‌ای قدیمی روی دیوار پیدا کردی؛ مسیر پایین‌تر را بهتر می‌شناسی."]))
    if artifact:
        lines += ["", random.choice(ABYSS_ARTIFACT_LINES), f"🏆 <b>اثر جاودان: {artifact}</b>", "📜 نامت در دفتر کشفیات جاودان الدوریا ثبت شد!"]
    if next_floor > floor:
        lines += ["", f"⬇️ مسیر باز شد! به طبقه‌ی {next_floor} رسیدی: {abyss_floor_name(next_floor)}"]
        if next_floor in ABYSS_BOSSES:
            lines += ["", f"🚨 <b>نگهبان طبقه ظاهر شد: {ABYSS_BOSSES[next_floor][1]} {ABYSS_BOSSES[next_floor][0]}</b>", "برای آغاز نبرد بنویس: حمله پرتگاه"]
    lines += ["", f"⚡ انرژی باقی‌مانده: {energy}/{ABYSS_ENERGY_MAX} | ⛏ دوام: {durability}/30"]
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    if encounter:
        text, kb = ab_view(encounter, uid)
        await update.message.reply_text(text, reply_markup=kb, parse_mode="HTML")

# ============================== v14: پرتگاه Extreme — موتور مبارزه ==============================
# موتور نوبتی کاملاً مستقل از دیتابیس و تلگرام است (تابع‌های خالص روی یک dict) تا هم تست‌پذیر باشد هم حالتش
# در جدول v14_abyss_fight ذخیره شود و بعد از ری‌استارت ادامه پیدا کند.
AB_FIGHT_TTL = 3600           # نبرد رهاشده بعد از این‌مدت خودکار «فرار» حساب می‌شود
AB_BOSS_ENERGY = 2            # هزینه‌ی انرژی شروع نبرد با نگهبان
AB_REMATCH_ENERGY = 3         # هزینه‌ی انرژی نبرد مجدد با نگهبان
AB_REMATCH_DAILY = 3          # حداکثر نبرد مجدد «پاداش‌دار» در روز
AB_MAX_TURNS = 40             # بعد از این‌همه نوبت، خستگی غالب می‌شود و نبرد با شکست تمام می‌شود
AB_POTS_PER_FIGHT = 2
AB_TYPES = {"phys": "⚔️ فیزیکی", "pierce": "🎯 نفوذی", "arcane": "🔮 آرکان", "acid": "☣️ اسید"}
CLASS_DTYPE = {"warrior": "phys", "mage": "arcane", "hunter": "pierce", "ninja": "phys", "alchemist": "acid"}
# مهارت ویژه‌ی هر کلاس: (ایموجی، نام، کول‌داون نوبتی، توضیح)
AB_SKILLS = {
    "warrior": ("🛡", "ضربه‌ی سپرشکن", 4, "۱.۶× آسیب و حریف یک نوبت گیج می‌شود"),
    "mage": ("🌪", "طوفان آرکان", 4, "۲.۳× آسیب آرکان؛ زره و سپر دشمن را نادیده می‌گیرد"),
    "hunter": ("🎯", "تیر نشان‌دار", 5, "۱.۳× آسیب؛ ۳ نوبت آسیب بیشتر (+۳۵٪) به هدف"),
    "ninja": ("🌑", "گام سایه", 4, "از حمله‌ی بعدی کاملاً جاخالی می‌دهی و ۱.۵× ضدحمله می‌زنی"),
    "alchemist": ("⚗️", "بمب اسید", 4, "۱.۱× آسیب اسید و ۴ نوبت سوزش زهر"),
}
AB_SKILL_DEFAULT = ("💥", "ضربه‌ی نیرومند", 4, "۱.۵× آسیب")
# حرکات دشمن: کلید -> (نام، ضریب آسیب، ویژگی‌ها)
AB_MOVES = {
    "hit": ("ضربه", 1.0, {}),
    "claw": ("چنگ‌زدن", 0.85, {}),
    "heavy": ("ضربه‌ی کوبنده", 1.9, {"tele": 1}),
    "quake": ("لرزش زمین", 1.25, {"guard_pen": 0.5}),
    "poison": ("نیش زهرآلود", 0.65, {"dot": (3, 0.20, "☠️ مسموم")}),
    "burn": ("نفس سوزان", 0.85, {"dot": (2, 0.28, "🔥 سوختگی")}),
    "drain": ("بلعیدن جان", 0.9, {"drain": 0.6}),
    "blind": ("ظلمت", 0.55, {"blind": 1}),
    "silence": ("غرش فلج‌کننده", 0.6, {"silence": 1}),
    "fortify": ("سپرسازی", 0.0, {"shield": 0.09}),
    "enrage": ("خشم", 0.0, {"enrage": 3}),
    "decree": ("فرمان پرتگاه", 2.4, {"tele": 1}),
}
# دشمنان عادی: key -> (ایموجی، نام، ضریب جان، ضریب حمله، دفاع، مقاومت/ضعف، [(حرکت، وزن)])
_R = lambda **k: k
AB_BANDS = [
    (9, "دهانه تا قبرستان غول‌ها", {
        "bat": ("🦇", "خفاش غارنشین", 0.8, 0.85, 0.0, _R(phys=1.0, pierce=1.2), [("claw", 6), ("poison", 2)]),
        "spd": ("🕷", "عنکبوت تاریک", 0.9, 0.95, 0.0, _R(acid=1.2), [("hit", 4), ("poison", 4)]),
        "gol": ("🪨", "گولم شن‌زار", 1.35, 0.9, 0.18, _R(phys=0.8, arcane=1.3), [("hit", 5), ("heavy", 2)]),
        "ske": ("💀", "اسکلت معدنچی", 1.0, 1.0, 0.05, _R(phys=0.9, acid=1.25), [("hit", 5), ("claw", 3)]),
    }),
    (19, "شکاف آهنین تا تخت‌گاه", {
        "chn": ("⛓", "نگهبان زنجیری", 1.2, 1.0, 0.12, _R(acid=1.3, pierce=0.9), [("hit", 4), ("silence", 2), ("heavy", 2)]),
        "rob": ("🔩", "غول آهن‌زنگ‌زده", 1.4, 1.05, 0.2, _R(acid=1.4, phys=0.8), [("hit", 4), ("heavy", 3)]),
        "rat": ("🐀", "موش‌غول آهن‌خوار", 0.85, 1.1, 0.0, _R(pierce=1.2), [("claw", 5), ("poison", 3)]),
        "fur": ("🔥", "روح کوره‌ی خاموش", 1.0, 1.1, 0.0, _R(phys=0.7, arcane=1.3), [("burn", 4), ("hit", 3)]),
    }),
    (29, "دریای کریستال‌ها", {
        "gen": ("💠", "جن کریستالی", 1.1, 1.1, 0.0, _R(arcane=0.7, phys=1.3), [("hit", 4), ("blind", 2), ("heavy", 2)]),
        "eye": ("🧿", "دیده‌بان بلورین", 1.0, 1.15, 0.05, _R(pierce=1.3, arcane=0.8), [("blind", 3), ("hit", 4)]),
        "gua": ("🗿", "نگهبان تخت‌گاه", 1.6, 1.0, 0.22, _R(acid=1.3, phys=0.85), [("hit", 4), ("heavy", 3), ("fortify", 1)]),
        "scr": ("🦂", "عقرب بلورین", 0.9, 1.2, 0.0, _R(pierce=1.1), [("poison", 4), ("claw", 4)]),
    }),
    (39, "قلمرو سایه‌ها و دالان استخوانی", {
        "wra": ("👻", "شبح بی‌چهره", 0.9, 1.2, 0.0, _R(phys=0.6, pierce=0.7, arcane=1.4, acid=1.2), [("drain", 4), ("blind", 2), ("hit", 2)]),
        "bon": ("🦴", "غول استخوانی", 1.5, 1.1, 0.15, _R(pierce=1.3, phys=0.85), [("hit", 4), ("heavy", 3)]),
        "vam": ("🧛", "خون‌آشام تاریکی", 1.1, 1.2, 0.0, _R(arcane=1.2, acid=1.2), [("drain", 5), ("claw", 3)]),
        "web": ("🕸", "ملکه‌ی تار", 1.2, 1.15, 0.05, _R(acid=1.3, phys=1.0), [("poison", 4), ("silence", 2), ("heavy", 1)]),
    }),
    (50, "آشیانه‌ی تباهی تا تاجگاه", {
        "mag": ("🌋", "اهریمن گدازه", 1.4, 1.25, 0.1, _R(acid=1.3, arcane=0.8), [("burn", 4), ("heavy", 3)]),
        "dra": ("🐲", "نوزاد اژدهای تباهی", 1.3, 1.25, 0.1, _R(arcane=1.2, phys=0.9), [("burn", 3), ("hit", 3), ("enrage", 1)]),
        "kni": ("☠️", "شوالیه‌ی بی‌پایان", 1.6, 1.2, 0.2, _R(pierce=1.3, phys=0.8), [("hit", 4), ("heavy", 3), ("fortify", 1)]),
        "hor": ("👁", "چشم هراس", 1.0, 1.3, 0.0, _R(phys=1.2, arcane=0.8), [("blind", 3), ("silence", 2), ("drain", 3)]),
    }),
]
AB_ELITE_HP, AB_ELITE_ATK = 1.7, 1.3
AB_ENEMY_HPK, AB_ENEMY_ATKK = 4.0, 0.1562       # مقیاس‌ها (نسبت به بازیکن «معمولیِ» همان طبقه)؛ با شبیه‌سازی تنظیم شده‌اند
# باس‌ها: جان و حمله بر حسب ضریب «بازیکن معمولی همان طبقه»
AB_BOSS_DEF = {
    10: dict(emoji="🪨", name="سنگ‌خوار باستانی", hpk=10.8, atkk=0.1689, ed=0.10, res=_R(phys=0.91, pierce=1.06, arcane=1.03, acid=1.23),
             thr=[(0.5, 2)], intro="زمین زیر پایت می‌لرزد؛ دیوارهای قبرستان غول‌ها کنار می‌روند و موجودی از جنس کوه بیدار می‌شود...",
             win="سنگ‌خوار فرو ریخت و غباری از هزاران سال سکوت برخاست.", lose="سنگ‌خوار تو را مثل ذره‌ای غبار از تالار بیرون انداخت.",
             phases={1: [("hit", 5), ("heavy", 2)], 2: [("hit", 3), ("heavy", 3), ("quake", 3)]},
             p_text={2: "💥 پوسته‌ی سنگی ترک خورد؛ سنگ‌خوار خشمگین‌تر و بی‌پناه‌تر شد!"}),
    20: dict(emoji="⚙️", name="پادشاه آهنین", hpk=10.83, atkk=0.2456, ed=0.08, res=_R(phys=0.9, pierce=0.99, arcane=1.1, acid=1.3),
             thr=[(0.5, 2)], intro="چرخ‌دنده‌های تختگاه به حرکت درمی‌آیند و پادشاهی از آهن و کینه بر تخت راست می‌شود...",
             win="تاج آهنین از سر پادشاه افتاد و زنجیرهای تخت‌گاه برای همیشه خاموش شدند.", lose="پادشاه آهنین با یک اشاره‌ی زنجیر، تو را از تخت‌گاه راند.",
             phases={1: [("hit", 4), ("heavy", 2), ("silence", 2)], 2: [("hit", 3), ("heavy", 3), ("silence", 2), ("enrage", 1)]},
             p_text={2: "🔥 کوره‌ی درون پادشاه شعله‌ور شد؛ حالا زنجیرها و خشمش دوچندان است!"}),
    30: dict(emoji="🌑", name="سایه‌بلع", hpk=11.99, atkk=0.1984, ed=0.0, res=_R(phys=0.99, pierce=0.89, arcane=1.06, acid=1.16),
             thr=[(0.5, 2)], intro="روشنایی یکی‌یکی خاموش می‌شود؛ از دل تاریکی، دهانی بی‌انتها به سویت باز می‌شود...",
             win="سایه‌بلع پراکنده شد و برای نخستین بار در قلمرو سایه‌ها نوری روشن شد.", lose="سایه‌بلع تو را بلعید و فقط پژواکی از فریادت ماند.",
             phases={1: [("hit", 3), ("drain", 3), ("blind", 2)], 2: [("drain", 4), ("blind", 3), ("heavy", 2)]},
             p_text={2: "🌌 شب مطلق! سایه‌بلع با تاریکی یکی شد و جانِ ربوده‌شده را پس نمی‌دهد."}),
    40: dict(emoji="🐉", name="اژدهای تباهی", hpk=16.38, atkk=0.145, ed=0.10, res=_R(phys=0.88, pierce=1.04, arcane=1.07, acid=1.24),
             thr=[(0.6, 2), (0.25, 3)], intro="آشیانه از گرما می‌سوزد؛ دو چشم مذاب در تاریکی باز می‌شوند و غرشی کوه‌ها را می‌لرزاند...",
             win="اژدهای تباهی با غرشی واپسین فرو افتاد و آتش آشیانه برای همیشه سرد شد.", lose="اژدهای تباهی تو را در شعله‌ای فرو برد؛ فقط خاکستر ماند.",
             phases={1: [("hit", 3), ("burn", 3), ("heavy", 2)], 2: [("burn", 3), ("heavy", 3), ("silence", 2), ("hit", 2)],
                     3: [("burn", 3), ("heavy", 4), ("hit", 2)]},
             p_text={2: "🔥 زره‌ی شعله‌ور اژدها بیدار شد؛ ضربات سردتر از همیشه بر آن می‌نشینند!",
                     3: "💢 اژدها در آستانه‌ی مرگ دیوانه شد؛ هر حمله‌اش اکنون سنگین‌تر است!"}),
    50: dict(emoji="👑", name="امپراتور پرتگاه", hpk=13.79, atkk=0.1702, ed=0.08, res=_R(phys=0.9, pierce=1.02, arcane=1.08, acid=1.22),
             thr=[(0.66, 2), (0.33, 3)], intro="تاجگاه ابدی در سکوتی مطلق فرو می‌رود... و بر تختی از استخوان‌ها، فرمانروای پرتگاه چشم می‌گشاید.",
             win="امپراتور پرتگاه فرو ریخت و تاجش روی سنگ‌های تاجگاه غلتید. پرتگاه برای نخستین‌بار تو را «پادشاه» نامید.",
             lose="امپراتور با یک فرمان، تو را از تاجگاه بیرون راند؛ پرتگاه هنوز فاتح خود را برنگزیده است.",
             phases={1: [("hit", 3), ("drain", 2), ("heavy", 2), ("silence", 1)], 2: [("hit", 2), ("drain", 3), ("heavy", 3), ("blind", 2)],
                     3: [("decree", 3), ("drain", 3), ("heavy", 3), ("blind", 2)]},
             p_text={2: "👑 تاج باستانی بیدار شد؛ بخشی از نیروی ضربات تو به خودت برمی‌گردد!",
                     3: "🌌 فاز نهایی! امپراتور با قلب پرتگاه یکی شد؛ تاریکی از او محافظت می‌کند و جان می‌گیرد."}),
}
AB_CLASS_ATK = {"warrior": 1.0, "mage": 0.627, "hunter": 0.796, "ninja": 1.118, "alchemist": 0.631}   # با شبیه‌سازی هم‌تراز شده
AB_CLASS_TAKEN = {"warrior": 1.0, "mage": 0.69, "hunter": 0.66, "ninja": 1.0, "alchemist": 0.86}   # ضریب آسیب دریافتی (هم‌ترازسازی کلاس‌ها)
AB_FLAVOR_KILL = ["⚔️ {n} با ناله‌ای در تاریکی فرو رفت.", "💥 ضربه‌ی آخر بر {n} نشست و دیگر برنخاست.",
                  "🔥 {n} در برابر تو زانو زد.", "🌑 پرتگاه یکی دیگر از فرزندانش را از دست داد: {n}."]
AB_FLAVOR_LOSE = ["💀 زانوهایت خم شد و تاریکی همه‌چیز را بلعید...", "🩸 جانت تمام شد؛ پرتگاه این‌بار برنده بود.",
                  "☠️ ضربه‌ی آخر نشست و صداها یکی‌یکی خاموش شدند...", "🕯 نور مشعلت لرزید و خاموش شد."]
AB_APPEAR = ["🕯 سایه‌ای از دل دیوار جدا شد:", "👁 چشمانی در تاریکی درخشید:", "🦇 صدای قدم‌هایی نزدیک شد:",
             "🌫 غبار کنار رفت و رو‌به‌رویت ایستاد:"]


def ab_band_index(floor):
    for i, (mx, _n, _e) in enumerate(AB_BANDS):
        if floor <= mx:
            return i
    return len(AB_BANDS) - 1


def ab_enemy_static(s):
    """اطلاعات ثابت دشمن (از روی کلید) — در state ذخیره نمی‌شود تا حجم کم بماند و با تغییر تنظیمات ناسازگار نشود."""
    if s["bkey"]:
        b = AB_BOSS_DEF[s["bkey"]]
        return dict(emoji=b["emoji"], name=b["name"], res=b["res"], moves=b["phases"])
    e = AB_BANDS[ab_band_index(s["floor"])][2][s["ekey"]]
    return dict(emoji=e[0], name=e[1], res=e[5], moves={1: e[6]})


# ---------- مقیاس «بازیکن معمولی» هر طبقه (مبنای تنظیم تعادل؛ تجهیزات بهتر = برتری واقعی) ----------
def ab_typ_level(floor):
    return abyss_required_level(floor)


def ab_profile_from(lvl, cls, weapon, armor, race_def=0.0, race_dmg=1.0, pet_def=0.0):
    """ویژگی‌های مبارزه‌ی بازیکن از لول/کلاس/تجهیزات. مستقل از دیتابیس (برای تست و شبیه‌سازی)."""
    p_max = int((95 + lvl * 7 + armor * 2.0))
    atk = (12 + lvl * 2.0 + weapon * 1.5) * race_dmg * AB_CLASS_ATK.get(cls, 1.0)
    red = min(0.65, armor / 170 + (0.08 if cls == "warrior" else 0.0) + race_def + pet_def)
    return dict(lvl=lvl, cls=cls, pm=p_max, pa=atk, pr=red, tk=AB_CLASS_TAKEN.get(cls, 1.0),
                pc=0.10 + (0.08 if cls == "hunter" else 0.12 if cls == "ninja" else 0.0),
                pd=0.04 + (0.10 if cls == "ninja" else 0.0), dt=CLASS_DTYPE.get(cls, "phys"))


def ab_typical(floor, cls="warrior"):
    L = ab_typ_level(floor)
    return ab_profile_from(L, cls, min(30, int(L * 1.05)), min(44, int(L * 1.35)))


def ab_new_state(prof, floor, kind, ekey=None, elite=False, boss_hp=None, pots=None, rng=random):
    """ساخت حالت نبرد. boss_hp: جان فعلیِ باس (برای ادامه‌ی نبرد قبلی)."""
    typ = ab_typical(floor, "warrior")          # مبنای مقیاس: بازیکن مرجع (ضریب کلاس ۱)، نه کلاس خودِ بازیکن
    if kind in ("boss", "rematch"):
        b = AB_BOSS_DEF[floor]
        em = int(typ["pa"] * b["hpk"])
        ea = typ["pm"] * b["atkk"]
        ed, bkey = b["ed"], floor
        eh = em if boss_hp is None else max(1, min(em, int(boss_hp)))
        if kind == "rematch":
            em = int(em * 0.85)
            eh = em
    else:
        e = AB_BANDS[ab_band_index(floor)][2][ekey]
        em = int(typ["pa"] * AB_ENEMY_HPK * e[2] * (AB_ELITE_HP if elite else 1.0))
        ea = typ["pm"] * AB_ENEMY_ATKK * e[3] * (AB_ELITE_ATK if elite else 1.0) * (1.0 + max(0.0, 0.55 * (1 - floor / 45)))   # طبقه‌های بالا نسبت به بازیکن معمولی‌شان نیرومندترند
        ed, bkey, eh = e[4], 0, em
    s = dict(v=1, floor=floor, kind=kind, ekey=ekey or "", elite=bool(elite), bkey=bkey,
             eh=eh, em=em, ea=ea, ed=ed, ph=1, en="hit", last="", enr=0, esh=0, est=0, emk=0,
             epo=[0, 0], potion_used="", hp=prof["pm"], pm=prof["pm"], pa=prof["pa"], pr=prof["pr"], tk=prof.get("tk", 1.0), pc=prof["pc"], pd=prof["pd"],
             cls=prof["cls"], dt=prof["dt"], cd=0, sil=0, bl=0, pdot=[0, 0], grd=False, dg=False,
             pots=dict(pots or {}), pu=0, turn=1, dealt=0, taken=0, log=[], hits=0)
    s["ph"] = ab_phase_of(s)
    s["en"] = ab_pick_move(s, rng)
    return s


def ab_phase_of(s):
    if not s["bkey"]:
        return 1
    ph, frac = 1, s["eh"] / max(1, s["em"])
    for th, n in AB_BOSS_DEF[s["bkey"]]["thr"]:
        if frac <= th:
            ph = n
    return ph


def ab_pick_move(s, rng):
    st = ab_enemy_static(s)
    table = st["moves"].get(s["ph"]) or st["moves"][max(st["moves"])]
    opts = []
    for mv, w in table:
        if mv in ("heavy", "decree") and s["last"] in ("heavy", "decree"):
            continue                      # هیچ‌وقت دو حمله‌ی سنگین پشت‌سرهم
        if mv == "fortify" and s["esh"] > 0:
            continue
        if mv == "enrage" and s["enr"] > 0:
            continue
        opts.append((mv, w))
    if not opts:
        opts = [("hit", 1)]
    return rng.choices([m for m, _ in opts], [w for _, w in opts])[0]


def ab_skill_of(s):
    return AB_SKILLS.get(s["cls"], AB_SKILL_DEFAULT)


def ab_incoming_mod(s, dt):
    """ضریب‌ها و قوانین اختصاصی باس‌ها روی آسیبی که بازیکن می‌زند. خروجی: (ضریب، یادداشت)."""
    b, ph, note, m = s["bkey"], s["ph"], "", 1.0
    if b == 10 and ph == 1 and dt in ("phys", "pierce"):
        m, note = 0.80, "🪨 پوسته‌ی سنگی بخشی از ضربه را دفع کرد."
    elif b == 20 and s["turn"] % 3 == 0:
        m, note = 0.5, "🛡 سپر آهنین فعال است؛ نیمی از ضربه مهار شد."
    elif b == 40 and ph == 2 and dt in ("phys", "pierce"):
        m, note = 0.80, "🔥 زره‌ی شعله‌ور بخشی از آسیب را جذب کرد."
    elif b == 40 and ph == 3:
        m = 1.1
    elif b == 50 and ph == 2:
        m, note = 0.85, "👑 تاج امپراتور نیروی ضربه را پس می‌زند."
    elif b == 50 and ph >= 3:
        m, note = 0.74, "🌌 قلب پرتگاه از امپراتور محافظت می‌کند."
    return m, note


def ab_player_hit(s, mult, rng, dt=None, ignore_def=False, lines=None):
    """یک ضربه‌ی بازیکن به دشمن؛ آسیب نهایی را برمی‌گرداند و حالت را به‌روز می‌کند."""
    lines = lines if lines is not None else []
    dt = dt or s["dt"]
    st = ab_enemy_static(s)
    if s["bl"] > 0 and rng.random() < 0.28:
        lines.append("🌫 ظلمت دیدت را گرفت و ضربه به خطا رفت!")
        return 0
    if s["bkey"] == 30 and dt in ("phys", "pierce") and s["emk"] <= 0 and rng.random() < 0.18:
        lines.append("🌑 سایه‌بلع به دود تبدیل شد و ضربه از آن گذشت!")
        return 0
    res = st["res"].get(dt, 1.0)
    dmg = s["pa"] * mult * rng.uniform(0.9, 1.1) * res
    if not (ignore_def or dt == "arcane"):
        dmg *= (1 - s["ed"])
    crit = rng.random() < s["pc"]
    if crit:
        dmg *= 1.8
    if s["emk"] > 0:
        dmg *= 1.35
    mm, note = ab_incoming_mod(s, dt)
    dmg = max(1, int(dmg * mm))
    if s["esh"] > 0:
        ab = min(s["esh"], dmg)
        s["esh"] -= ab
        dmg -= ab
    s["eh"] = max(0, s["eh"] - dmg)
    s["dealt"] += dmg
    s["hits"] += 1
    tag = "🔥 ضربه‌ی بحرانی! " if crit else ""
    rs = " (ضعف دشمن ✨)" if res >= 1.2 else " (مقاوم 🛡)" if res <= 0.8 else ""
    lines.append(f"{tag}💥 {dmg:,} آسیب{rs}" + (f"\n   {note}" if note else ""))
    if s["bkey"] == 50 and s["ph"] == 2 and dmg > 0:
        back = max(1, int(dmg * 0.07))
        s["hp"] = max(0, s["hp"] - back)
        lines.append(f"   🪞 تاج {back} آسیب به خودت برگرداند.")
    return dmg


def ab_enemy_hit(s, mult, rng, lines, guard_pen=0.0):
    """یک ضربه‌ی دشمن به بازیکن؛ آسیب را برمی‌گرداند."""
    if s["dg"]:
        lines.append("🌑 جاخالی دادی و ضربه به هیچ برخورد کرد!")
        return -1
    if rng.random() < s["pd"]:
        lines.append("💨 به‌موقع جاخالی دادی!")
        return 0
    raw = s["ea"] * mult * rng.uniform(0.9, 1.1) * (1.25 if s["enr"] > 0 else 1.0)
    if s["bkey"] == 40 and s["ph"] == 3:
        raw *= 1.2
    g = (0.35 + guard_pen) if s["grd"] else 1.0
    dmg = max(1, int(raw * (1 - s["pr"]) * min(1.0, g) * s.get("tk", 1.0)))
    s["hp"] = max(0, s["hp"] - dmg)
    s["taken"] += dmg
    return dmg


def ab_class_skill(s, rng, lines):
    sk = ab_skill_of(s)
    cls = s["cls"]
    tag = f"{sk[0]} <b>{sk[1]}</b>!"
    if cls == "mage":
        lines.append(tag)
        ab_player_hit(s, 2.3, rng, "arcane", True, lines)
    elif cls == "hunter":
        lines.append(tag)
        ab_player_hit(s, 1.3, rng, None, False, lines)
        s["emk"] = 4
    elif cls == "ninja":
        lines.append(tag + " سایه‌وار محو می‌شوی...")
        s["dg"] = True
    elif cls == "alchemist":
        lines.append(tag)
        ab_player_hit(s, 1.1, rng, "acid", False, lines)
        s["epo"] = [4, max(1, int(s["pa"] * 0.45))]
    elif cls == "warrior":
        lines.append(tag)
        ab_player_hit(s, 1.6, rng, None, False, lines)
        s["est"] = 1
    else:
        lines.append(tag)
        ab_player_hit(s, 1.5, rng, None, False, lines)
    s["cd"] = sk[2]


def ab_enemy_turn(s, rng, lines):
    st = ab_enemy_static(s)
    name = f"{st['emoji']} {st['name']}"
    if s["est"] > 0:
        s["est"] -= 1
        lines.append(f"💫 {name} گیج است و فرصت حمله ندارد.")
        s["last"] = ""
        return
    mv = s["en"]
    label, mult, fx = AB_MOVES[mv]
    s["last"] = mv
    if "shield" in fx:
        s["esh"] = int(s["em"] * fx["shield"])
        lines.append(f"🛡 {name} «{label}» کرد و سپری به قدرت {s['esh']:,} ساخت.")
        return
    if "enrage" in fx:
        s["enr"] = fx["enrage"] + 1
        lines.append(f"💢 {name} «{label}» کرد؛ ۳ نوبت خشمگین‌تر است!")
        return
    dmg = ab_enemy_hit(s, mult, rng, lines, fx.get("guard_pen", 0.0))
    if dmg == -1:
        s["pcounter"] = True
        return
    if dmg == 0:
        return
    gtag = " 🛡(سپر)" if s["grd"] else ""
    lines.append(f"🩸 {name} «{label}» زد: -{dmg:,} جان{gtag}")
    if "dot" in fx and dmg > 0:
        t, k, nm = fx["dot"]
        s["pdot"] = [t, max(1, int(s["ea"] * k * (1 - s["pr"])))]
        lines.append(f"   {nm} شدی ({t} نوبت)")
    if "blind" in fx:
        s["bl"] = fx["blind"] + 1
        lines.append("   🌫 دیدت تار شد! (۱ نوبت: احتمال خطا)")
    if "silence" in fx:
        s["sil"] = fx["silence"] + 1
        lines.append("   🔇 مهارتت قفل شد! (۱ نوبت)")
    if "drain" in fx:
        heal = int(dmg * fx["drain"])
        s["eh"] = min(s["em"], s["eh"] + heal)
        lines.append(f"   🩸 {name} {heal:,} جان از تو مکید.")


def ab_phase_update(s, lines):
    new = ab_phase_of(s)
    if new > s["ph"]:
        s["ph"] = new
        txt = AB_BOSS_DEF[s["bkey"]]["p_text"].get(new)
        if txt:
            lines.append(f"\n{txt}\n")
        return True
    return False


def ab_round(s, action, rng=random):
    """یک دور کامل (حرکت بازیکن + پاسخ دشمن + پایان نوبت). خروجی: (نتیجه، خطوط) که نتیجه یکی از
    None | win | lose | flee | invalid است. در حالت invalid هیچ چیز از state تغییر نمی‌کند."""
    lines = []
    if action not in ("a", "k", "g", "p1", "p2", "f"):
        return "invalid", ["این حرکت معتبر نیست."]
    if action == "k" and (s["cd"] > 0 or s["sil"] > 0):
        return "invalid", ["مهارتت هنوز آماده نیست." if s["cd"] > 0 else "مهارتت قفل شده است."]
    if action in ("p1", "p2"):
        if s["pots"].get(action, 0) <= 0:
            return "invalid", ["این معجون را نداری."]
        if s["pu"] >= AB_POTS_PER_FIGHT:
            return "invalid", [f"در هر نبرد فقط {AB_POTS_PER_FIGHT} معجون می‌توانی بنوشی."]
        if s["hp"] >= s["pm"]:
            return "invalid", ["جانت پر است."]
    s["grd"], s["pcounter"], s["potion_used"] = False, False, ""
    # شروع نوبت: سوزش‌ها
    if s["pdot"][0] > 0:
        s["hp"] = max(0, s["hp"] - s["pdot"][1])
        s["taken"] += s["pdot"][1]
        s["pdot"][0] -= 1
        lines.append(f"☠️ زهر/سوختگی: -{s['pdot'][1]} جان")
    if s.get("epo") and s["epo"][0] > 0:
        d = s["epo"][1]
        s["eh"] = max(0, s["eh"] - d)
        s["dealt"] += d
        s["epo"][0] -= 1
        lines.append(f"☣️ سوزش اسید: {d:,} آسیب به دشمن")
    if s["hp"] <= 0:
        return "lose", lines
    if s["eh"] <= 0:
        return "win", lines
    # حرکت بازیکن
    if action == "a":
        ab_player_hit(s, 1.0, rng, None, False, lines)
    elif action == "k":
        ab_class_skill(s, rng, lines)
    elif action == "g":
        s["grd"] = True
        heal = int(s["pm"] * 0.04)
        s["hp"] = min(s["pm"], s["hp"] + heal)
        s["cd"] = max(0, s["cd"] - 1)
        lines.append(f"🛡 سپر گرفتی (−۶۵٪ آسیب این نوبت) و {heal} جان نفس تازه کردی.")
    elif action in ("p1", "p2"):
        base = 0.35 if action == "p1" else 0.60
        heal = int(s["pm"] * base * (1.35 if s["cls"] == "alchemist" else 1.0))
        heal = min(heal, s["pm"] - s["hp"])
        s["hp"] += heal
        s["pots"][action] -= 1
        s["pu"] += 1
        s["potion_used"] = action
        lines.append(f"🧪 معجون نوشیدی: +{heal} جان")
    elif action == "f":
        ch = (0.55 if not s["bkey"] else 0.30) + (0.2 if s["cls"] == "ninja" else 0.0)
        if rng.random() < ch:
            return "flee", ["🏃 از تاریکی گریختی و جان سالم به در بردی."]
        lines.append("🏃 فرار ناموفق بود!")
    if s["eh"] <= 0:
        ab_phase_update(s, lines)
        return "win", lines
    ab_phase_update(s, lines)
    # پاسخ دشمن
    ab_enemy_turn(s, rng, lines)
    if s.get("pcounter"):
        ab_player_hit(s, 1.5, rng, None, False, lines)
        s["dg"] = False
        if s["eh"] <= 0:
            return "win", lines
    s["dg"] = False                      # جاخالیِ گام سایه فقط برای همین نوبت است
    if s["hp"] <= 0:
        return "lose", lines
    # قوانین پایان نوبت
    b = s["bkey"]
    if b == 30 and s["ph"] >= 1 and s["turn"] % 4 == 0:
        heal = max(1, int(s["em"] * 0.04))
        s["eh"] = min(s["em"], s["eh"] + heal)
        lines.append(f"🌑 سایه‌بلع از تاریکی نیرو گرفت: +{heal:,} جان")
    if b == 50 and s["ph"] >= 3:
        heal = max(1, int(s["em"] * 0.008))
        s["eh"] = min(s["em"], s["eh"] + heal)
    for k in ("bl", "sil", "enr", "emk"):
        if s[k] > 0:
            s[k] -= 1
    if s["cd"] > 0 and action != "g":
        s["cd"] -= 1
    s["turn"] += 1
    s["en"] = ab_pick_move(s, rng)
    if s["turn"] > AB_MAX_TURNS:
        lines.append("⌛ نیرویت تمام شد و خستگی غلبه کرد...")
        return "lose", lines
    return None, lines


# ============================== v14: پرتگاه Extreme — لایه‌ی بازی (دیتابیس، پاداش، دکمه‌ها، دستورها) ==============================
def ab_profile(uid, u):
    """ویژگی‌های مبارزه‌ی واقعی بازیکن: لول، کلاس، سلاح/زره‌ی فعال (با تقویت)، نژاد و همراه."""
    return ab_profile_from(level_of(u["xp"]), u["cls"], best_power(uid, "weapon"), best_power(uid, "armor"),
                           race_mod(uid, "def"), race_mod(uid, "dmg"), pet_bonus(uid, "defense") / 100)


def ab_pots(uid):
    return {"p1": min(AB_POTS_PER_FIGHT, qty(uid, "potion")), "p2": min(AB_POTS_PER_FIGHT, qty(uid, "potion2"))}


def ab_fight_row(uid):
    r = db.execute("SELECT * FROM v14_abyss_fight WHERE user_id=?", (uid,)).fetchone()
    return (r, json.loads(r["state"])) if r else None


def ab_save_boss_hp(uid, s, regen=0.0):
    """جان باس بین تلاش‌ها حفظ می‌شود؛ بعد از شکست بازیکن، نیمی از آسیب واردشده ترمیم می‌شود (Extreme)."""
    hp = min(s["em"], s["eh"] + int(s["dealt"] * regen))
    db.execute("INSERT INTO abyss_boss_state(user_id,floor,hp,max_hp,phase,hits,created) VALUES(?,?,?,?,?,?,?) "
               "ON CONFLICT(user_id,floor) DO UPDATE SET hp=excluded.hp,max_hp=excluded.max_hp,phase=excluded.phase,hits=excluded.hits",
               (uid, s["floor"], max(1, hp), s["em"], ab_phase_of(dict(s, eh=hp)), s["hits"], time.time()))


def ab_close(uid, s, outcome):
    """بستن نبرد بدون پاداش (فرار/رهاشدن). فقط داخل tx()."""
    db.execute("DELETE FROM v14_abyss_fight WHERE user_id=?", (uid,))
    if s["kind"] == "boss":
        ab_save_boss_hp(uid, s, 0.0)
    if outcome == "flee":
        db.execute("UPDATE abyss_players SET ab_flee=ab_flee+1 WHERE user_id=?", (uid,))


def ab_active(uid):
    """نبرد فعال بازیکن (و پاک‌کردن نبردِ رهاشده‌ی منقضی). فقط داخل tx() صدا بزن."""
    got = ab_fight_row(uid)
    if not got:
        return None
    r, s = got
    if time.time() - r["updated"] > AB_FIGHT_TTL:
        ab_close(uid, s, "flee")
        return None
    return s


def ab_enemy_name(s):
    st = ab_enemy_static(s)
    return f"{st['emoji']} {st['name']}" + (" ⭐نخبه" if s["elite"] else "")


def ab_view(s, uid):
    turn = s["turn"]
    st = ab_enemy_static(s)
    head = (f"🌌 <b>پرتگاه — طبقه {s['floor']}</b> • {abyss_floor_name(s['floor'])}\n"
            f"👹 <b>{ab_enemy_name(s)}</b>" + (f" • فاز {s['ph']}" if s["bkey"] else "") + "\n")
    head += f"❤️ دشمن: {s['eh']:,}/{s['em']:,} {bar(s['eh'], s['em'], 10)}" + (f" 🛡{s['esh']:,}" if s["esh"] else "") + "\n"
    head += f"💙 تو: {s['hp']:,}/{s['pm']:,} {bar(s['hp'], s['pm'], 10)}\n"
    weak = [AB_TYPES[k] for k, v in st["res"].items() if v >= 1.15]
    strong = [AB_TYPES[k] for k, v in st["res"].items() if v <= 0.85]
    if weak or strong:
        head += "🔍 " + (f"ضعف: {' '.join(weak)} " if weak else "") + (f"• مقاوم: {' '.join(strong)}" if strong else "") + "\n"
    stat = []
    if s["pdot"][0] > 0: stat.append("☠️ آسیب مداوم")
    if s["bl"] > 0: stat.append("🌫 تاریک‌دید")
    if s["sil"] > 0: stat.append("🔇 مهارت قفل")
    if s["est"] > 0: stat.append("💫 دشمن گیج")
    if s["emk"] > 0: stat.append("🎯 نشان‌دار")
    if s["enr"] > 0: stat.append("💢 دشمن خشمگین")
    if s.get("epo") and s["epo"][0] > 0: stat.append("☣️ دشمن در سوزش")
    if stat:
        head += "⚡ " + " • ".join(stat) + "\n"
    mv = AB_MOVES[s["en"]]
    warn = " ⚠️ <b>(سنگین! سپر بگیر)</b>" if mv[2].get("tele") else ""
    body = ""
    if s["log"]:
        body = "━━━━━━━━━━━━━━\n" + "\n".join(s["log"][-9:]) + "\n"
    body += f"━━━━━━━━━━━━━━\n🎯 حرکت بعدی دشمن: «{mv[0]}»{warn}"
    if s["bkey"] == 20 and turn % 3 == 0:
        body += "\n🛡 این نوبت سپر آهنین فعال است؛ حمله نصف اثر دارد."
    sk = ab_skill_of(s)
    k_ready = s["cd"] <= 0 and s["sil"] <= 0
    ksl = f"{sk[0]} {sk[1]}" if k_ready else (f"🔇 {sk[1]}" if s["sil"] > 0 else f"⏳ {sk[1]} ({s['cd']})")
    pn = (qty(uid, "potion") > 0) + (qty(uid, "potion2") > 0)
    left = AB_POTS_PER_FIGHT - s["pu"]
    rows = [[Btn("⚔️ حمله", f"ab:{uid}:{turn}:a"), Btn(ksl, f"ab:{uid}:{turn}:k")],
            [Btn("🛡 سپر", f"ab:{uid}:{turn}:g"), Btn(f"🧪 معجون ({left})" if pn else "🧪 بدون معجون", f"ab:{uid}:{turn}:p")],
            [Btn("🏃 فرار", f"ab:{uid}:{turn}:f")]]
    return head + body, Markup(rows)


def ab_new_fight(uid, u, floor, kind, ekey=None, elite=False):
    """ساخت و ذخیره‌ی نبرد جدید (داخل tx). برای باس، جان قبلیِ ذخیره‌شده ادامه پیدا می‌کند."""
    prof = ab_profile(uid, u)
    s = ab_new_state(prof, floor, kind, ekey, elite, pots=ab_pots(uid))
    if kind == "boss":
        old = db.execute("SELECT hp,max_hp FROM abyss_boss_state WHERE user_id=? AND floor=?", (uid, floor)).fetchone()
        if old and old["max_hp"] > 0:
            s["eh"] = max(1, min(s["em"], int(round(old["hp"] / old["max_hp"] * s["em"]))))
            s["ph"] = ab_phase_of(s)
            s["en"] = ab_pick_move(s, random)
    now = time.time()
    db.execute("INSERT OR REPLACE INTO v14_abyss_fight(user_id,floor,kind,turn,state,created,updated) VALUES(?,?,?,?,?,?,?)",
               (uid, floor, kind, s["turn"], json.dumps(s, ensure_ascii=False), now, now))
    return s


def ab_maybe_encounter(uid, u, floor):
    """بعد از هر استخراج موفق، دشمن اختصاصی طبقه ممکن است سر راه ظاهر شود (داخل tx)."""
    if floor < 2 or floor in ABYSS_BOSSES or random.random() >= min(0.42, 0.20 + floor * 0.004):
        return None
    key = random.choice(list(AB_BANDS[ab_band_index(floor)][2]))
    s = ab_new_fight(uid, u, floor, "enemy", key, random.random() < 0.14)
    s["log"] = [random.choice(AB_APPEAR) + f" {ab_enemy_name(s)}"]
    return s


def ab_mult(uid):
    return reward_mult(uid) * event_mult()[0]


def ab_reward_win(uid, u, s):
    """پاداش پیروزی؛ فقط داخل tx و فقط یک‌بار (ردیف نبرد در همان تراکنش حذف می‌شود). متن گزارش را برمی‌گرداند."""
    floor, kind, lines = s["floor"], s["kind"], []
    m = ab_mult(uid)
    luck = race_mod(uid, "rare") + 0.1
    ultra_notes = []
    if kind == "enemy":
        coins = int((10 + floor * 3.5) * (1.8 if s["elite"] else 1.0) * m * random.uniform(0.85, 1.15))
        xp_raw = 2 + floor // 5 + (4 if s["elite"] else 0)
        stone, iron = random.randint(1, 2 + floor // 12), random.randint(0, 1 + floor // 18)
        crystal = 1 if (s["elite"] or random.random() < 0.08) and floor >= 12 else 0
        db.execute("UPDATE abyss_bag SET stone=stone+?,iron=iron+?,crystal=crystal+? WHERE user_id=?", (stone, iron, crystal, uid))
        lines.append(f"🪨 +{stone}  ⚙️ +{iron}" + (f"  💎 +{crystal}" if crystal else ""))
        if random.random() < (0.45 if s["elite"] else 0.05):
            key = roll_item(u, LOOT_W[min(6, ab_band_index(floor) + 2)], luck)
            if key:
                text, t = grant_loot_item(uid, key)
                lines.append(f"🎁 {text}")
        if s["elite"]:
            hit = ultra_roll(uid, u, "abyss_elite", luck)
            if hit:
                ultra_notes.append(grant_ultra(uid, hit[0], "abyss_elite", hit[1]))
        db.execute("UPDATE abyss_players SET ab_kills=ab_kills+1 WHERE user_id=?", (uid,))
        add_fame(uid, 1 + (2 if s["elite"] else 0))
    elif kind == "boss":
        coins = int(floor * 210 * m)
        xp_raw = floor * 4
        core = (1 if floor >= 30 else 0) + (1 if floor == 50 else 0)
        shard = 2 if floor >= 30 else 0
        db.execute("UPDATE abyss_bag SET ancient_core=ancient_core+?,void_shard=void_shard+? WHERE user_id=?", (core, shard, uid))
        if core or shard:
            lines.append(f"🔮 هسته‌ی باستانی +{core}  🌑 تکه‌ی سایه +{shard}")
        sig = ABYSS_SIGNATURE[floor]
        if reward_once(uid, f"abyss_sig_{floor}"):
            text, _t = grant_loot_item(uid, sig)
            lines.append(f"🏆 غنیمت امضای نگهبان: {text}")
        key = roll_item(u, LOOT_W[6], luck)
        if key:
            lines.append(f"🎁 {grant_loot_item(uid, key)[0]}")
        hit = ultra_roll(uid, u, "abyss_boss", luck, floor=floor)
        if hit:
            ultra_notes.append(grant_ultra(uid, hit[0], "abyss_boss", hit[1]))
        db.execute("DELETE FROM abyss_boss_state WHERE user_id=? AND floor=?", (uid, floor))
        db.execute("UPDATE abyss_players SET floor=MIN(50,floor+1),deepest=MAX(deepest,MIN(50,floor+1)),progress=0,"
                   "bosses_defeated=bosses_defeated+1,ab_kills=ab_kills+1 WHERE user_id=? AND floor=?", (uid, floor))
        add_fame(uid, floor * 2)
        war_add(uid, floor // 5 + 2)
    else:   # rematch
        coins = int(floor * 70 * m)
        xp_raw = floor
        key = roll_item(u, LOOT_W[6], luck)
        if key:
            lines.append(f"🎁 {grant_loot_item(uid, key)[0]}")
        hit = ultra_roll(uid, u, "abyss_rematch", luck, floor=floor)
        if hit:
            ultra_notes.append(grant_ultra(uid, hit[0], "abyss_rematch", hit[1]))
        db.execute("UPDATE abyss_players SET ab_rematch=ab_rematch+1 WHERE user_id=?", (uid,))
        add_fame(uid, max(1, floor // 5))
    add_coins(uid, coins)
    xp, note = grant_xp(uid, xp_raw)
    head = [f"💰 +{coins:,} سکه   ✨ +{xp} XP{note}"]
    return head + lines, ultra_notes


def ab_finish(uid, u, s, outcome, round_lines):
    """پایان نبرد. outcome: win | lose | flee. ردیف نبرد همین‌جا (داخل همان تراکنش) حذف می‌شود."""
    db.execute("DELETE FROM v14_abyss_fight WHERE user_id=?", (uid,))
    name = ab_enemy_name(s)
    tail = "\n".join(round_lines[-6:])
    if outcome == "win":
        gain, ultras = ab_reward_win(uid, u, s)
        if s["bkey"] and s["kind"] == "boss":
            story = AB_BOSS_DEF[s["bkey"]]["win"]
            title = f"🏆 <b>{name} شکست خورد!</b>"
            nxt = f"\n🌌 راه طبقه‌ی {min(50, s['floor'] + 1)} باز شد." if s["floor"] < 50 else "\n👑 تو پرتگاه را فتح کردی!"
        elif s["bkey"]:
            story, title, nxt = AB_BOSS_DEF[s["bkey"]]["win"], f"⚔️ <b>نبرد مجدد: {name} دوباره شکست خورد!</b>", ""
        else:
            story, title, nxt = random.choice(AB_FLAVOR_KILL).format(n=name), f"✅ <b>پیروزی!</b>", ""
        text = "\n".join([title, "━━━━━━━━━━━━━━", tail, "━━━━━━━━━━━━━━", story + nxt, ""] + gain)
        if ultras:
            text += "\n\n" + "\n\n".join(ultras)
        return {"kind": "end", "text": text, "outcome": "win", "ultra": bool(ultras), "boss": bool(s["bkey"])}
    if outcome == "flee":
        if s["kind"] == "boss":
            ab_save_boss_hp(uid, s, 0.0)
        db.execute("UPDATE abyss_players SET ab_flee=ab_flee+1 WHERE user_id=?", (uid,))
        return {"kind": "end", "text": f"🏃 <b>عقب‌نشینی</b>\n{tail}\nاز {name} گریختی.", "outcome": "flee"}
    # شکست
    pen = min(u["coins"], (10 + s["floor"] * 4) if s["kind"] == "enemy" else s["floor"] * 30)
    add_coins(uid, -pen)
    dur = 3 if s["kind"] == "enemy" else 5
    db.execute("UPDATE abyss_players SET durability=MAX(0,durability-?),ab_deaths=ab_deaths+1,last_hit=? WHERE user_id=?",
               (dur, time.time() + 120, uid))
    if s["kind"] == "boss":
        ab_save_boss_hp(uid, s, 0.5)
    story = AB_BOSS_DEF[s["bkey"]]["lose"] if s["bkey"] else random.choice(AB_FLAVOR_LOSE)
    return {"kind": "end", "text": f"💀 <b>شکست از {name}</b>\n━━━━━━━━━━━━━━\n{tail}\n━━━━━━━━━━━━━━\n{story}\n"
            f"💸 -{pen:,} سکه   ⛏ -{dur} دوام کلنگ" + ("\n🩸 نگهبان نیمی از زخم‌هایش را ترمیم کرد؛ ولی هنوز زخمی است." if s["kind"] == "boss" else "")
            + "\n💡 زره/سلاح بهتر، مهارت به‌موقع و سپر در برابر حرکت‌های سنگین، نتیجه را عوض می‌کنند.", "outcome": "lose"}


def ab_action(uid, turn, act):
    with tx():
        u = user_by_id(uid)
        s = ab_active(uid)
        if not s:
            return {"kind": "alert", "text": "نبرد فعالی نداری."}
        if str(s["turn"]) != str(turn):
            return {"kind": "alert", "text": "این دکمه کهنه است؛ پیام آخر نبرد را ببین."}
        key = act
        if act == "p":
            missing = s["pm"] - s["hp"]
            order = ["p2", "p1"] if missing >= s["pm"] * 0.5 else ["p1", "p2"]
            key = next((k for k in order if s["pots"].get(k, 0) > 0 and qty(uid, "potion2" if k == "p2" else "potion") > 0), "p1")
        if key in ("p1", "p2") and qty(uid, "potion2" if key == "p2" else "potion") <= 0:
            return {"kind": "alert", "text": "معجون نداری."}
        work = json.loads(json.dumps(s))
        res, lines = ab_round(work, key, random)
        if res == "invalid":
            return {"kind": "alert", "text": lines[0]}
        if work.get("potion_used"):
            use_one(uid, "potion2" if work["potion_used"] == "p2" else "potion")
        if res is None:
            work["log"] = lines
            db.execute("UPDATE v14_abyss_fight SET turn=?,state=?,updated=? WHERE user_id=?",
                       (work["turn"], json.dumps(work, ensure_ascii=False), time.time(), uid))
            text, kb = ab_view(work, uid)
            return {"kind": "view", "text": text, "kb": kb}
        return ab_finish(uid, u, work, res, lines)


# ---------- دستورها ----------
def ab_start_boss(uid, u, floor, rematch=False):
    """شروع نبرد با نگهبان؛ همه‌ی محدودیت‌ها (انرژی، کول‌داون، لول، سقف روزانه) داخل تراکنش بررسی می‌شوند."""
    now = time.time()
    with tx():
        a = abyss_player(uid)
        if ab_active(uid):
            return {"err": "⚔️ نبرد دیگری در جریان است؛ اول آن را تمام کن (فرمان: حمله پرتگاه)."}
        if level_of(u["xp"]) < abyss_required_level(floor):
            return {"err": "قدرت کافی برای این نبرد را نداری."}
        done = a["floor"] == 50 and a["bosses_defeated"] >= 5
        if not rematch:
            if floor not in ABYSS_BOSSES or a["floor"] != floor:
                return {"err": "اینجا نگهبان طبقه‌ای وجود ندارد. به استخراج ادامه بده."}
            if done:
                return {"err": "👑 تو امپراتور پرتگاه را شکست داده‌ای؛ برای شکار غنیمت از «نبرد نگهبان ۵۰» استفاده کن."}
        else:
            if floor not in ABYSS_BOSSES or not (a["deepest"] > floor or (floor == 50 and done)):
                return {"err": "فقط با نگهبانانی که قبلاً شکست داده‌ای می‌توانی دوباره بجنگی."}
        left = max(0, ABYSS_HIT_COOLDOWN - (now - a["last_hit"]))
        if a["last_hit"] > now:
            left = a["last_hit"] - now + ABYSS_HIT_COOLDOWN
        if left > 0:
            return {"err": f"⏳ برای جمع‌کردن نیرو {fmt_time(left)} صبر کن."}
        cost = AB_REMATCH_ENERGY if rematch else AB_BOSS_ENERGY
        if a["energy"] < cost:
            return {"err": f"⚡ برای این نبرد {cost} انرژی لازم است (داری: {a['energy']})."}
        if rematch:
            day = today()
            row = db.execute("SELECT rematches FROM v14_abyss_daily WHERE user_id=? AND day=?", (uid, day)).fetchone()
            if row and row["rematches"] >= AB_REMATCH_DAILY:
                return {"err": f"امروز {AB_REMATCH_DAILY} نبرد مجدد انجام داده‌ای؛ فردا دوباره بیا."}
            db.execute("INSERT INTO v14_abyss_daily(user_id,day,rematches) VALUES(?,?,1) "
                       "ON CONFLICT(user_id,day) DO UPDATE SET rematches=rematches+1", (uid, day))
        db.execute("UPDATE abyss_players SET energy=energy-?,last_hit=? WHERE user_id=?", (cost, now, uid))
        s = ab_new_fight(uid, u, floor, "rematch" if rematch else "boss")
        s["log"] = [f"⚔️ نبرد آغاز شد! (⚡ -{cost} انرژی)"]
        db.execute("UPDATE v14_abyss_fight SET state=? WHERE user_id=?", (json.dumps(s, ensure_ascii=False), uid))
        text, kb = ab_view(s, uid)
        b = AB_BOSS_DEF[floor]
        return {"text": text, "kb": kb, "intro": f"👁 <b>نگهبان طبقه‌ی {floor}</b>\n{b['emoji']} <b>{b['name']}</b>\n<i>{b['intro']}</i>",
                "name": b["name"]}


@command("حمله پرتگاه", "abyss attack", level=5)
async def cmd_abyss_attack(update, ctx, args):
    uid = update.effective_user.id
    u = get_user(update.effective_user)
    with tx():
        cur = ab_active(uid)
        cur_view = ab_view(cur, uid) if cur else None
    if cur_view:
        return await update.message.reply_text("⚔️ نبرد در جریان:\n\n" + cur_view[0], reply_markup=cur_view[1], parse_mode="HTML")
    a = abyss_player(uid)
    res = ab_start_boss(uid, u, a["floor"])
    if "err" in res:
        return await update.message.reply_text(res["err"])
    await send_creature_photo(ctx, update.effective_chat.id, res["name"], res["intro"], parse_mode="HTML")
    await update.message.reply_text(res["text"], reply_markup=res["kb"], parse_mode="HTML")


@command("نبرد نگهبان", "abyss rematch", args=True, level=5)
async def cmd_abyss_rematch(update, ctx, args):
    uid = update.effective_user.id
    u = get_user(update.effective_user)
    a = abyss_player(uid)
    cands = [f for f in ABYSS_BOSSES if a["deepest"] > f or (f == 50 and a["floor"] == 50 and a["bosses_defeated"] >= 5)]
    floor = parse_int(args[0]) if args else (max(cands) if cands else None)
    if floor is None or floor not in cands:
        names = "، ".join(f"{f} ({ABYSS_BOSSES[f][0]})" for f in cands) or "هنوز نگهبانی را شکست نداده‌ای"
        return await update.message.reply_text(f"🔁 نبرد مجدد با نگهبان شکست‌خورده برای شکار غنیمت کمیاب\nمثال: نبرد نگهبان ۲۰\nقابل‌انتخاب: {names}\n"
                                               f"هزینه: {AB_REMATCH_ENERGY} انرژی • حداکثر {AB_REMATCH_DAILY} بار در روز")
    res = ab_start_boss(uid, u, floor, rematch=True)
    if "err" in res:
        return await update.message.reply_text(res["err"])
    await send_creature_photo(ctx, update.effective_chat.id, res["name"], res["intro"], parse_mode="HTML")
    await update.message.reply_text(res["text"], reply_markup=res["kb"], parse_mode="HTML")


async def cb_abyss(update, ctx):
    q = update.callback_query
    parts = (q.data or "").split(":")
    if len(parts) < 4 or not parts[1].isdigit():
        return await q.answer()
    uid = int(parts[1])
    if q.from_user.id != uid:
        return await q.answer("این نبرد مال تو نیست 😅", show_alert=True)
    res = ab_action(uid, parts[2], parts[3])
    if res["kind"] == "alert":
        return await q.answer(res["text"], show_alert=True)
    await q.answer()
    await safe_edit(q, res["text"], res.get("kb"), parse_mode="HTML")
    if res["kind"] == "end":
        if res.get("ultra") or (res["outcome"] == "win" and res.get("boss")):
            await send_event_sticker(ctx, q.message.chat_id, "bosswin", 1.0)
        elif res["outcome"] == "lose":
            await send_event_sticker(ctx, q.message.chat_id, "bossfail", 0.6)


def ab_score_sql():
    return "(a.deepest*100 + a.bosses_defeated*400 + a.ab_kills*4 + a.ab_rematch*60)"


@command("رتبه پرتگاه", "abyss rank")
async def cmd_abyss_rank(update, ctx, args):
    uid = update.effective_user.id
    sc = ab_score_sql()
    rows = db.execute(f"SELECT u.id, u.name, a.deepest, a.bosses_defeated, a.ab_kills, {sc} AS score FROM abyss_players a "
                      f"JOIN users u ON u.id=a.user_id WHERE u.cls<>'' AND u.gender<>'' AND u.id NOT IN (SELECT user_id FROM banned) "
                      f"AND (a.deepest>1 OR a.ab_kills>0) ORDER BY score DESC, a.deepest DESC, u.id LIMIT 10").fetchall()
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>رتبه‌بندی پرتگاه</b>", "<i>امتیاز = عمق + نگهبانان + دشمنان شکست‌خورده + نبردهای مجدد</i>", "━━━━━━━━━━━━━━"]
    for i, r in enumerate(rows, 1):
        lines.append(f"{medals[i - 1] if i <= 3 else str(i) + '.'} {html.escape(r['name'])} — {r['score']:,} امتیاز "
                     f"(طبقه {r['deepest']} • 👹 {r['bosses_defeated']}/5 • ⚔️ {r['ab_kills']})")
    me = db.execute(f"SELECT {sc} AS score FROM abyss_players a WHERE a.user_id=?", (uid,)).fetchone()
    if me:
        better = db.execute(f"SELECT COUNT(*) FROM abyss_players a JOIN users u ON u.id=a.user_id WHERE u.cls<>'' AND {sc} > ?", (me["score"],)).fetchone()[0]
        lines += ["━━━━━━━━━━━━━━", f"📍 رتبه‌ی تو: {better + 1} • امتیاز: {me['score']:,}"]
    await update.message.reply_text("\n".join(lines) if rows else "هنوز کسی در رتبه‌بندی پرتگاه نیست.", parse_mode="HTML")


@command("راهنمای پرتگاه", "abyss guide")
async def cmd_abyss_guide(update, ctx, args):
    u = get_user(update.effective_user)
    sk = AB_SKILLS.get(u["cls"], AB_SKILL_DEFAULT)
    await update.message.reply_text(
        "⚔️ <b>راهنمای نبرد پرتگاه (درجه‌ی Extreme)</b>\n━━━━━━━━━━━━━━\n"
        "• هر نبرد نوبتی است؛ دشمن حرکت بعدی‌اش را از قبل نشان می‌دهد.\n"
        "• 🛡 سپر در برابر حرکت‌های ⚠️ سنگین جان‌نجات است.\n"
        "• 🔍 ضعف و مقاومت دشمن به نوع آسیب کلاس تو بستگی دارد (فیزیکی/نفوذی/آرکان/اسید).\n"
        f"• مهارت کلاس تو: {sk[0]} <b>{sk[1]}</b> — {sk[3]} (کول‌داون {sk[2]} نوبت)\n"
        f"• معجون (حداکثر {AB_POTS_PER_FIGHT} در هر نبرد) از کیف خودت مصرف می‌شود.\n"
        f"• نگهبان طبقه‌های ۱۰/۲۰/۳۰/۴۰/۵۰ چند فاز دارد؛ جانش بین تلاش‌ها می‌ماند ولی بعد از شکست تو نیمی از زخم‌هایش ترمیم می‌شود.\n"
        f"• شکست = جریمه‌ی سکه و دوام کلنگ. نبرد مجدد با نگهبان‌های شکست‌خورده: «نبرد نگهبان».\n"
        "• رتبه‌بندی: «رتبه پرتگاه»", parse_mode="HTML")


@command("کیسه پرتگاه", "abyss bag")
async def cmd_abyss_bag(update, ctx, args):
    uid = update.effective_user.id
    abyss_player(uid)
    b = db.execute("SELECT * FROM abyss_bag WHERE user_id=?", (uid,)).fetchone()
    await update.message.reply_text("🎒 <b>کیسه‌ی اکتشافات پرتگاه</b>\n━━━━━━━━━━━━━━\n"
        f"🪨 سنگ: {b['stone']:,}\n⚙️ آهن: {b['iron']:,}\n💎 کریستال کهن: {b['crystal']:,}\n"
        f"🌑 تکه‌ی سایه: {b['void_shard']:,}\n🔮 هسته‌ی باستانی: {b['ancient_core']:,}", parse_mode="HTML")


@command("اهدای پرتگاه", "abyss donate", args=True, level=5)
async def cmd_abyss_donate(update, ctx, args):
    uid, chat_id = update.effective_user.id, update.effective_chat.id
    if city_level(chat_id) <= 0:
        return await update.message.reply_text("🏰 این گروه هنوز شهری نساخته است؛ ابتدا شهر گروه را فعال کنید.")
    if len(args) < 2 or args[0] not in ("سنگ", "آهن"):
        return await update.message.reply_text("📦 روش استفاده: اهدای پرتگاه سنگ ۲۰\nیا: اهدای پرتگاه آهن همه")
    resource = "stone" if args[0] == "سنگ" else "iron"
    bag = db.execute("SELECT * FROM abyss_bag WHERE user_id=?", (uid,)).fetchone()
    if not bag:
        return await update.message.reply_text("🎒 هنوز چیزی از پرتگاه جمع نکرده‌ای؛ اول استخراج کن.")
    amount = parse_amount(args[1], bag[resource])
    if amount is None or amount <= 0:
        return await update.message.reply_text("❌ مقدار باید یک عدد مثبت یا «همه» باشد.")
    if amount > bag[resource]:
        return await update.message.reply_text(f"🎒 فقط {bag[resource]:,} واحد {args[0]} در کیسه‌ات داری.")
    capacity_error = None
    with tx():
        treasury = city_resources(chat_id)
        cap = city_capacity(chat_id, resource)
        if treasury[resource] + amount > cap:
            capacity_error = f"گنجایش خزانه پر شده؛ ظرفیت فعلی {cap:,} واحد است. با ارتقای خزانه ظرفیت را افزایش بده."
        else:
            db.execute(f"UPDATE abyss_bag SET {resource}={resource}-? WHERE user_id=?", (amount,uid))
            db.execute(f"UPDATE city_resources SET {resource}={resource}+? WHERE chat_id=?", (amount,chat_id))
            db.execute(f"INSERT INTO city_contributions(chat_id,user_id,{resource},updated) VALUES(?,?,?,?) "
                       f"ON CONFLICT(chat_id,user_id) DO UPDATE SET {resource}={resource}+excluded.{resource},updated=excluded.updated",
                       (chat_id,uid,amount,time.time()))
            db.execute("INSERT INTO city_log(chat_id,user_id,action,detail,ts) VALUES(?,?,?,?,?)",
                       (chat_id,uid,"اهدای پرتگاه",f"{amount} واحد {args[0]}",time.time()))
            project_result = city_project_progress(chat_id, resource, amount)
    if capacity_error:
        return await update.message.reply_text("📦 " + capacity_error)
    project_note = ""
    if project_result and project_result.get("completed"):
        project_note = f"\n🎉 پروژه‌ی {html.escape(project_result['title'])} تکمیل شد! +{project_result['renown']} آوازه"
    await update.message.reply_text(f"🏰 <b>هدیه‌ای از دل پرتگاه به شهر رسید!</b>\n{args[0]}: +{amount:,}\nاین منابع به خزانه‌ی شهر گروه اضافه شد.\n🌟 سپاس از سهم تو در آبادانی شهر.{project_note}", parse_mode="HTML")


@command("ابزار پرتگاه", "abyss tool")
async def cmd_abyss_tool(update, ctx, args):
    a = abyss_player(update.effective_user.id)
    await update.message.reply_text(f"⛏ <b>کلنگ اکتشاف</b>\n━━━━━━━━━━━━━━\nدرجه: {a['pickaxe_tier']}\nدوام: {a['durability']}/30\n\nبا هر استخراج یک واحد از دوام کم می‌شود. تعمیر: «تعمیر کلنگ»", parse_mode="HTML")


@command("تعمیر کلنگ", "repair pickaxe")
async def cmd_abyss_repair(update, ctx, args):
    uid = update.effective_user.id
    a = abyss_player(uid)
    if a["durability"] >= 30:
        return await update.message.reply_text("⛏ کلنگت کاملاً سالم است؛ فعلاً نیازی به تعمیر ندارد.")
    cost = (30-a["durability"]) * 35 + a["floor"] * 20
    repaired = False
    with tx():
        if spend(uid, cost):
            db.execute("UPDATE abyss_players SET durability=30 WHERE user_id=?", (uid,))
            repaired = True
    if not repaired:
        return await update.message.reply_text(f"💰 برای تعمیر کامل کلنگ به {cost:,} سکه نیاز داری.")
    await update.message.reply_text(f"🔧 آهنگر پرتگاه کلنگت را تعمیر کرد.\n⛏ دوام: 30/30\n💰 هزینه: {cost:,} سکه")


@command("آثار جاودان", "global artifacts")
async def cmd_artifacts(update, ctx, args):
    rows = db.execute("SELECT g.*, (SELECT COUNT(*) FROM artifact_owners o WHERE o.artifact_key=g.artifact_key) AS held FROM global_artifacts g ORDER BY min_floor").fetchall()
    lines = ["🏛 <b>تالار آثار جاودان الدوریا</b>", "<i>این آثار در سراسر جهان بازی تعداد محدودی دارند.</i>", "━━━━━━━━━━━━━━━━━━"]
    for r in rows:
        remaining = max(0, r["world_limit"]-r["minted"])
        status = "تمام نسخه‌ها کشف شده" if remaining == 0 else f"{remaining} نسخه از {r['world_limit']} باقی مانده"
        lines.append(f"✨ <b>{r['name']}</b>\n   🏆 {status} | از طبقه‌ی {r['min_floor']} به بعد")
    lines += ["", "🔒 نسخه‌های کشف‌شده با معامله یا انتقال دوباره تولید نمی‌شوند."]
    await update.message.reply_text("\n".join(lines), parse_mode="HTML")


@command("تاریخچه آثار", "artifact history")
async def cmd_artifact_history(update, ctx, args):
    rows = db.execute("SELECT h.*,g.name,u.name AS player FROM artifact_history h JOIN global_artifacts g ON g.artifact_key=h.artifact_key JOIN users u ON u.id=h.user_id ORDER BY h.id DESC LIMIT 10").fetchall()
    lines = ["📜 <b>دفتر کشفیات جاودان</b>", "━━━━━━━━━━━━━━━━━━"]
    lines += [f"{i}. ✨ {r['name']} — {html.escape(r['player'])}\n   طبقه {r['detail'].replace('کشف در طبقه ','')}" for i,r in enumerate(rows,1)]
    await update.message.reply_text("\n".join(lines) if rows else "هنوز هیچ اثر جاودانی کشف نشده است.", parse_mode="HTML")


# ============================== اجرا ==============================
CALLBACKS = {
    "shop": cb_shop, "buy": cb_buy, "equip": cb_inventory, "sell": cb_inventory,
    "inv": cb_inventory, "city_up": cb_city_up, "ct": cb_city, "duel": cb_duel, "dg": cb_dungeon,
    "friend_accept": cb_friend, "friend_reject": cb_friend,
    "marry_yes": cb_marry, "marry_no": cb_marry,
    "divorce_yes": cb_divorce, "divorce_no": cb_divorce,
    "boss_hit": cb_boss, "wheel_pay": cb_wheel,
    "mk_page": cb_market, "mk_buy": cb_market, "mk_offer": cb_market, "mk_mine": cb_market,
    "mk_pick": cb_market, "mk_list": cb_market, "mk_cancel": cb_market,
    "forge": cb_forge, "road_claim": cb_road,
    "pet_menu": cb_pet, "pet_feed": cb_pet, "pet_play": cb_pet, "pet_go": cb_pet, "pet_claim": cb_pet,
    "pet_list": cb_pet, "pet_set": cb_pet, "pet_rel": cb_pet, "pet_relyes": cb_pet, "pet_eggs": cb_pet,
    "egg_start": cb_pet, "egg_hatch": cb_pet, "world_hit": cb_world,
    "tut_claim": cb_tut, "chest_open": cb_chest,
    "rb": cb_rebirth, "ar": cb_arena, "cs": cb_cosmetics, "pl": cb_players,
    "st": cb_status, "gd": cb_guide, "race_view": cb_race, "race_ok": cb_race, "ad": cb_adventure,
    "gr": cb_guild_request, "ab": cb_abyss,
}


def main():
    if not TOKEN:
        raise RuntimeError("متغیر محیطی BOT_TOKEN تنظیم نشده است؛ توکن را داخل کد ننویسید.")
    cleanup_old()
    backup_db()
    builder = (Application.builder().token(TOKEN).connect_timeout(30).read_timeout(30)
               .write_timeout(30).pool_timeout(30).get_updates_connect_timeout(30)
               .get_updates_read_timeout(30).get_updates_write_timeout(30)
               .get_updates_pool_timeout(30))
    if PROXY_URL:
        builder = builder.proxy(PROXY_URL).get_updates_proxy(PROXY_URL)
    builder = builder.post_init(_post_init)
    if hasattr(builder, "post_stop"):
        builder = builder.post_stop(_post_stop)
    app = builder.build()
    app.add_handler(MessageHandler(filters.Document.ALL, restore_handler))
    app.add_handler(MessageHandler(filters.TEXT, router))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_handler(ChatMemberHandler(on_bot_added, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_error_handler(on_error)
    app.run_polling(bootstrap_retries=-1, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
