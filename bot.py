"""
TELEGRAM SMM BOT - TEK DOSYA
=============================
KURULUM:
 1) Aşağıdaki BOT_TOKEN ve ADMIN_IDS satırlarını doldur.
      - Token: Telegram'da @BotFather -> /newbot
      - ID:    Telegram'da @userinfobot -> /start
 2) Python 3.10+ kurulu olmalı. Bu dosyaya çift tıkla (veya: python bot.py).
    Gerekli kütüphaneler ilk açılışta OTOMATİK kurulur.
 3) Botta /admin yaz -> Ayarlar -> API URL / API Key gir -> Servisleri Çek.
 4) Zorunlu kanal için: Admin -> Kanallar (botu kanala yönetici yap).
Veriler bot.db dosyasında tutulur (yedek için kopyala).
"""

# ============ AYARLAR (SADECE BURAYI DOLDUR) ============
BOT_TOKEN = "9104393171:AAGTzd8cDaHO1yCgc3ITEbAOR3wYJ_9CXLA"
ADMIN_IDS = [9023491465]          # birden fazla: [111, 222]
AI_API_KEY = ""                   # İsteğe bağlı yapay zeka API anahtarı (Admin -> Ayarlar'dan da girilebilir)
# ========================================================

import sys, subprocess, importlib

def _ensure(pkgs):
    for mod, pip_name in pkgs:
        try:
            importlib.import_module(mod)
        except ImportError:
            print(f"{pip_name} kuruluyor...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", pip_name])

_ensure([("aiogram", "aiogram>=3.7,<4"), ("aiosqlite", "aiosqlite"), ("aiohttp", "aiohttp")])
try:
    _ensure([("PIL", "Pillow")])   # dekont görseli için (kurulamazsa dekont yazı olarak gider)
except Exception:
    print("Pillow kurulamadı: dekont görsel yerine yazı olarak gönderilecek.")

import asyncio, os, random, time, logging, html, traceback, io, base64, hashlib, zlib, re
from datetime import datetime, timezone, timedelta
import aiosqlite, aiohttp
from aiogram import Bot, Dispatcher, F, Router, BaseMiddleware
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
                           LabeledPrice, PreCheckoutQuery, ErrorEvent, BufferedInputFile)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("smm")

TOKEN = BOT_TOKEN
ADMINS = set(ADMIN_IDS)
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")
PER = 8
TZ_HOURS = 3         # saat dilimi (Türkiye = 3)
CAP = {}
AI_HISTORY: dict[int, list[dict]] = {}
bot = Bot(TOKEN if ":" in TOKEN else "0:placeholder", default=DefaultBotProperties(parse_mode=ParseMode.HTML))

DEFAULTS = {
    "api_url": "", "api_key": "", "markup": "30", "usd_rate": "1", "ref_percent": "5",
    "min_deposit": "10", "bonus": "0", "currency": "₺", "maintenance": "0",
    "pay_info": "Ödeme bilgilerini admin panelden ayarlayın.",
    "welcome": "👋 Hoş geldin! Bir seçenek seç:",
    "stars_rate": "1.5", "manual_on": "1", "don_channel": "", "proof_channel": "",
    "founder": "", "iban": "", "iban_name": "", "iban_bank": "", "iban_min": "20", "iban_max": "230", "iban_bonus": "6",
    "ai_api_key": AI_API_KEY,
    "ai_model": "gemini-2.5-flash",
}
LABELS = {
    "api_url": "API URL", "api_key": "API Key", "markup": "Kâr marjı %", "usd_rate": "Kur çarpanı",
    "ref_percent": "Referans %", "min_deposit": "Min. yükleme", "bonus": "Yükleme bonusu %",
    "pay_info": "Ödeme bilgisi", "welcome": "Karşılama mesajı", "currency": "Para birimi simgesi",
    "stars_rate": "1 ⭐ kaç bakiye",
    "don_channel": "Bağış kanalı (@kanal veya -100...)",
    "proof_channel": "Kanıt kanalı (@kanal veya -100...)",
    "founder": "Kurucu kullanıcı adı (@...)", "iban": "IBAN", "iban_name": "Alıcı ad soyad", "iban_bank": "Banka adı",
    "iban_min": "IBAN min tutar", "iban_max": "IBAN max tutar", "iban_bonus": "IBAN bonusu %",
    "ai_api_key": "Yapay Zeka API Key", "ai_model": "Yapay Zeka Model",
}
NUMERIC = {"markup", "usd_rate", "ref_percent", "min_deposit", "bonus", "stars_rate", "iban_min", "iban_max", "iban_bonus"}

# ---------------- DB ----------------
async def q(sql, args=(), one=False, all=False, rc=False):
    async with aiosqlite.connect(DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(sql, args)
        await db.commit()
        if one: return await cur.fetchone()
        if all: return await cur.fetchall()
        return cur.rowcount if rc else cur.lastrowid

async def init_db():
    stm = [
        "create table if not exists users(id integer primary key, username text, name text, balance real default 0, spent real default 0, verified integer default 0, banned integer default 0, ref_by integer, joined integer)",
        "create table if not exists services(id integer primary key, name text, category text, rate real, min integer, max integer, active integer default 1)",
        "create table if not exists orders(id integer primary key autoincrement, user_id integer, service_id integer, provider_order integer, link text, qty integer, price real, status text, created integer)",
        "create table if not exists payments(id integer primary key autoincrement, user_id integer, amount real, file_id text, status text, created integer)",
        "create table if not exists channels(id integer primary key autoincrement, chat text, url text)",
        "create table if not exists promos(code text primary key, amount real, uses_left integer)",
        "create table if not exists promo_used(code text, user_id integer)",
        "create table if not exists settings(k text primary key, v text)",
        "create table if not exists donations(id integer primary key autoincrement, user_id integer, stars integer, charge text, created integer)",
        "create table if not exists refunds(id integer primary key autoincrement, user_id integer, order_id integer, amount real, reason text, status text default 'pending', created integer)",
        "create table if not exists bugs(id integer primary key autoincrement, user_id integer, detail text, status text default 'open', created integer)",
        "create table if not exists clones(id integer primary key autoincrement, user_id integer, user_name text, token text, bot_name text, bot_user text, price real default 150, status text default 'pending', created integer, expires_at integer, reminder_sent integer default 0)",
    ]
    for s in stm: await q(s)
    for col in ("ref text", "method text", "stars integer"):
        try: await q(f"alter table payments add column {col}")
        except Exception: pass
    for k, v in DEFAULTS.items():
        await q("insert or ignore into settings(k,v) values(?,?)", (k, v))
    if AI_API_KEY and not await gets("ai_api_key"):
        await sets("ai_api_key", AI_API_KEY)
    if not await q("select 1 from settings where k='mig_dekont'", one=True):   # dekont yöntemini bir kez aç
        await sets("manual_on", "1"); await sets("mig_dekont", "1")

async def gets(k):
    r = await q("select v from settings where k=?", (k,), one=True)
    return r["v"] if r else ""
async def sets(k, v):
    await q("insert into settings(k,v) values(?,?) on conflict(k) do update set v=excluded.v", (k, str(v)))
async def getf(k):
    try: return float(await gets(k))
    except Exception: return 0.0

async def calc(rate, qty):
    return round(rate / 1000 * qty * await getf("usd_rate") * (1 + await getf("markup") / 100), 4)

async def api(**params):
    url, key = await gets("api_url"), await gets("api_key")
    async with aiohttp.ClientSession() as s:
        async with s.post(url, data={"key": key, **params}, timeout=aiohttp.ClientTimeout(total=30)) as r:
            return await r.json(content_type=None)

async def ask_ai(uid: int, prompt: str) -> str:
    key = (await gets("ai_api_key")).strip() or AI_API_KEY.strip()
    if not key:
        return "⚠️ Yapay zeka API anahtarı henüz girilmemiş. Yetkili ile iletişime geçebilir veya ayarlardan anahtar ekleyebilirsin."
    model = (await gets("ai_model")).strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    svcs = await q("select name, category, rate, min, max from services where active=1 limit 25", all=True)
    cur = await gets("currency")
    mk = 1 + await getf("markup") / 100
    kur = await getf("usd_rate")
    svc_txt = "\n".join(f"- [{s['category']}] {s['name']} ({s['rate']*kur*mk:.2f}{cur}/1K)" for s in svcs) or "Aktif servis listesi boş."
    sys_txt = (
        "Sen bu Telegram SMM botunun yapay zeka asistanısın. "
        "Kullanıcılara sosyal medya büyüme önerileri, servis seçimi, sipariş ve iade süreçleri hakkında net ve kısa Türkçe yanıt ver.\n"
        f"Mevcut servisler:\n{svc_txt}"
    )
    hist = AI_HISTORY.setdefault(uid, [])
    hist.append({"role": "user", "parts": [{"text": prompt}]})
    if len(hist) > 10:
        AI_HISTORY[uid] = hist[-10:]
        hist = AI_HISTORY[uid]
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                url,
                headers={"Content-Type": "application/json", "x-goog-api-key": key},
                json={
                    "system_instruction": {"parts": [{"text": sys_txt}]},
                    "contents": hist,
                    "generationConfig": {"temperature": 0.7, "maxOutputTokens": 900},
                },
                timeout=aiohttp.ClientTimeout(total=30),
            ) as r:
                data = await r.json(content_type=None)
                if r.status != 200:
                    return f"⚠️ Yapay zeka yanıt hatası: {data.get('error', {}).get('message', r.status)}"
                cands = data.get("candidates", [])
                if not cands:
                    return "⚠️ Şu an yanıt oluşturulamadı."
                reply = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []) if "text" in p).strip()
                if reply:
                    hist.append({"role": "model", "parts": [{"text": reply}]})
                return reply or "⚠️ Boş yanıt döndü."
    except Exception as e:
        log.warning("ai error: %s", e)
        return f"⚠️ Bağlantı hatası: {e}"

# ---------------- helpers ----------------
def kb(rows): return InlineKeyboardMarkup(inline_keyboard=rows)
def style_for(t, d):
    """Buton rengi: success=yeşil, danger=kırmızı, primary=mavi, None=gri"""
    if t.startswith("❌") or d.startswith(("pay:no", "chd:", "rf:no", "bg:close", "aiclear")) or (d.startswith("ub:") and d.endswith(":1")):
        return "danger"
    if d in ("menu", "adm") or t.startswith(("⬅️", "➡️", "🏠")): return None
    if d in ("dons", "ai", "refund", "bug"): return "primary"
    if d == "don" or d.startswith(("ook", "pay:ok", "bcok", "buy:", "dep", "cha", "sync", "ub:", "ipaid", "rf:ok")):
        return "success"
    return "primary"

def btn(t, d):
    st = style_for(t, d)
    try:
        return InlineKeyboardButton(text=t, callback_data=d, **({"style": st} if st else {}))
    except Exception:
        return InlineKeyboardButton(text=t, callback_data=d)

def st_emoji(st):
    return {"Completed": "✅", "Pending": "⏳", "In progress": "🔄", "Processing": "🔄", "Partial": "🟡",
            "Canceled": "❌", "Cancelled": "❌", "Refunded": "💸", "Fail": "❌", "Failed": "❌",
            "Error": "⚠️"}.get(st, "📦")
HOME = [btn("🏠 Ana Menü", "menu")]
esc = html.escape

async def show(ev, text, markup=None):
    if isinstance(ev, CallbackQuery):
        try:
            await ev.message.edit_text(text, reply_markup=markup)
        except Exception:
            await ev.message.answer(text, reply_markup=markup)
        try: await ev.answer()
        except Exception: pass
    else:
        await ev.answer(text, reply_markup=markup)

async def say(ev, text):
    if isinstance(ev, CallbackQuery): await ev.answer(text, show_alert=True)
    else: await ev.answer(text)

async def menu(ev, uid):
    u = await q("select balance from users where id=?", (uid,), one=True)
    bal = u["balance"] if u else 0
    head = (f"{await gets('welcome')}\n\n━━━━━━━━━━━━━━\n👤 <b>{esc(ev.from_user.full_name)}</b>\n"
            f"💰 Bakiye: <b>{bal:.2f}{await gets('currency')}</b>\n━━━━━━━━━━━━━━")
    rows = [[btn("🛒 Sipariş Ver", "cats:0"), btn("💰 Bakiye Yükle", "dep")],
            [btn("📦 Siparişlerim", "myord"), btn("👤 Hesabım", "acc")],
            [btn("🏆 İlk 10", "utop10"), btn("🎁 Promo Kod", "promo")],
            [btn("💸 İade Desteği", "refund"), btn("🐞 Sorun Bildirme", "bug")],
            [btn("🤖 Yapay Zeka", "ai"), btn("🆘 Destek", "sup")],
            [btn("👥 Referans", "ref"), btn("💝 Bağış Yap ⭐", "don")],
            [btn("🤖 Klon Al (150₺)", "clone_menu")]]
    if uid in ADMINS: rows.append([btn("🛠 Admin Panel", "adm")])
    await show(ev, head, kb(rows))

async def not_joined(uid):
    miss = []
    for c in await q("select * from channels", all=True):
        chat = int(c["chat"]) if c["chat"].lstrip("-").isdigit() else c["chat"]
        try:
            m = await bot.get_chat_member(chat, uid)
            if m.status in ("left", "kicked"): miss.append(c)
        except Exception:
            pass  # bot kanalda admin değilse atla
    return miss

async def show_join(ev, miss):
    rows = [[InlineKeyboardButton(text=f"📢 Kanal {i+1}", url=c["url"])] for i, c in enumerate(miss)]
    rows.append([btn("✅ Kontrol Et", "chk")])
    await show(ev, "⚠️ Botu kullanmak için aşağıdaki kanallara katılmalısın:", kb(rows))

async def entry(ev, uid):
    miss = await not_joined(uid)
    if miss: await show_join(ev, miss)
    else: await menu(ev, uid)

async def send_captcha(ev, uid):
    a, b = random.randint(2, 15), random.randint(2, 15)
    op = random.choice(["+", "-", "×"])
    if op == "-" and a < b: a, b = b, a
    ans = a + b if op == "+" else a - b if op == "-" else a * b
    opts = {ans}
    while len(opts) < 4: opts.add(max(0, ans + random.randint(-10, 10)))
    opts = random.sample(list(opts), 4)
    CAP[uid] = ans
    rows = [[btn(str(opts[0]), f"cap:{opts[0]}"), btn(str(opts[1]), f"cap:{opts[1]}")],
            [btn(str(opts[2]), f"cap:{opts[2]}"), btn(str(opts[3]), f"cap:{opts[3]}")]]
    await show(ev, f"🤖🔐 <b>ROBOT DOĞRULAMASI</b>\n━━━━━━━━━━━━━━\n🧮 İşlemin sonucu nedir?\n\n<b>{a} {op} {b} = ?</b>", kb(rows))

# ---------------- gate ----------------
class Gate(BaseMiddleware):
    async def __call__(self, handler, event, data):
        u = event.from_user
        if u.id in ADMINS: return await handler(event, data)
        if isinstance(event, Message) and (event.text or "").startswith("/start"):
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and (event.data == "chk" or event.data.startswith("cap:")):
            return await handler(event, data)
        row = await q("select * from users where id=?", (u.id,), one=True)
        if not row: return await say(event, "Başlamak için /start yaz.")
        if row["banned"]:
            if isinstance(event, CallbackQuery) and event.data.startswith("dep"):
                try: await event.answer()
                except Exception: pass
                return await send_receipt(u.id, "—", "ban")
            return await say(event, "🚫 Hesabınız yasaklandı.")
        if await gets("maintenance") == "1": return await say(event, "🛠 Bot bakımda, daha sonra tekrar deneyin.")
        if not row["verified"]: return await send_captcha(event, u.id)
        miss = await not_joined(u.id)
        if miss: return await show_join(event, miss)
        return await handler(event, data)

# ---------------- states ----------------
class Ord(StatesGroup): link = State(); qty = State()
class Dep(StatesGroup): gift = State(); amount = State(); proof = State()
class Promo(StatesGroup): code = State()
class Don(StatesGroup): amount = State()
class Sup(StatesGroup): msg = State()
class AIAsk(StatesGroup): chat = State()
class RefundReq(StatesGroup): oid = State(); reason = State()
class BugReq(StatesGroup): detail = State()
class Adm(StatesGroup):
    setval = State(); uid = State(); bal = State(); bc = State(); chan = State(); promo = State(); reply = State(); addcat = State(); addsrv = State(); delsrv_id = State();

admin = Router()
admin.message.filter(F.from_user.id.in_(ADMINS))
admin.callback_query.filter(F.from_user.id.in_(ADMINS))
user = Router()
user.message.middleware(Gate())
user.callback_query.middleware(Gate())

# ---------------- user: start / captcha / menu ----------------
@user.message(CommandStart())
async def start(m: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    u = m.from_user
    row = await q("select * from users where id=?", (u.id,), one=True)
    if row and row["banned"]: return await m.answer("🚫 Hesabınız yasaklandı.")
    if await gets("maintenance") == "1" and u.id not in ADMINS:
        return await m.answer("🛠 Bot bakımda, daha sonra tekrar deneyin.")
    if not row:
        ref = None
        a = command.args or ""
        if a.startswith("ref_") and a[4:].isdigit() and int(a[4:]) != u.id:
            if await q("select 1 from users where id=?", (int(a[4:]),), one=True): ref = int(a[4:])
        await q("insert into users(id,username,name,ref_by,joined) values(?,?,?,?,?)",
                (u.id, u.username, u.full_name, ref, int(time.time())))
        row = await q("select * from users where id=?", (u.id,), one=True)
    if not row["verified"] and u.id not in ADMINS: return await send_captcha(m, u.id)
    await entry(m, u.id)

@user.callback_query(F.data.startswith("cap:"))
async def cap(c: CallbackQuery):
    uid = c.from_user.id
    if CAP.get(uid) is None: return await send_captcha(c, uid)
    if int(c.data[4:]) == CAP[uid]:
        CAP.pop(uid)
        await q("update users set verified=1 where id=?", (uid,))
        await entry(c, uid)
    else:
        await c.answer("❌ Yanlış cevap, tekrar dene.", show_alert=True)
        await send_captcha(c, uid)

@user.callback_query(F.data == "chk")
async def chk(c: CallbackQuery):
    miss = await not_joined(c.from_user.id)
    if miss: return await c.answer("Henüz tüm kanallara katılmadın.", show_alert=True)
    await menu(c, c.from_user.id)

@user.callback_query(F.data == "menu")
async def menu_cb(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await menu(c, c.from_user.id)

# ---------------- user: order ----------------
async def categories():
    return [r["category"] for r in await q("select distinct category from services where active=1 order by category", all=True)]

@user.callback_query(F.data.startswith("cats:"))
async def cats(c: CallbackQuery):
    page = int(c.data.split(":")[1])
    cs = await categories()
    if not cs: return await show(c, "Şu an aktif servis yok.", kb([HOME]))
    chunk = cs[page * PER:(page + 1) * PER]
    rows = [[btn("📂 " + n[:38], f"cat:{page*PER+i}:0")] for i, n in enumerate(chunk)]
    nav = []
    if page > 0: nav.append(btn("⬅️", f"cats:{page-1}"))
    if (page + 1) * PER < len(cs): nav.append(btn("➡️", f"cats:{page+1}"))
    if nav: rows.append(nav)
    rows.append(HOME)
    await show(c, "🛒 <b>SİPARİŞ VER</b>\n━━━━━━━━━━━━━━\n📂 Bir kategori seç 👇", kb(rows))

@user.callback_query(F.data.startswith("cat:"))
async def cat(c: CallbackQuery):
    _, i, p = c.data.split(":"); i, p = int(i), int(p)
    cs = await categories()
    if i >= len(cs): return await show(c, "Kategori bulunamadı.", kb([[btn("⬅️", "cats:0")]]))
    ss = await q("select * from services where category=? and active=1 order by id", (cs[i],), all=True)
    chunk = ss[p * PER:(p + 1) * PER]
    mk = 1 + await getf("markup") / 100; kur = await getf("usd_rate"); cur = await gets("currency")
    rows = [[btn(f"🔥 {s['name'][:30]} • {s['rate']*kur*mk:.2f}{cur}/1K", f"svc:{s['id']}")] for s in chunk]
    nav = []
    if p > 0: nav.append(btn("⬅️", f"cat:{i}:{p-1}"))
    if (p + 1) * PER < len(ss): nav.append(btn("➡️", f"cat:{i}:{p+1}"))
    if nav: rows.append(nav)
    rows.append([btn("⬅️ Kate
