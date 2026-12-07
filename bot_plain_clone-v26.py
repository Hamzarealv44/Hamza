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
    rows.append([btn("⬅️ Kategoriler", "cats:0")])
    await show(c, f"📂 <b>{esc(cs[i])}</b>\n━━━━━━━━━━━━━━\n🔥 Bir servis seç 👇", kb(rows))

@user.callback_query(F.data.startswith("svc:"))
async def svc(c: CallbackQuery):
    s = await q("select * from services where id=?", (int(c.data[4:]),), one=True)
    if not s: return await show(c, "Servis bulunamadı.", kb([HOME]))
    p = await calc(s["rate"], 1000); cur = await gets("currency")
    t = (f"🛍 <b>{esc(s['name'])}</b>\n━━━━━━━━━━━━━━\n💵 1000 adet: <b>{p:.2f}{cur}</b>\n"
         f"📉 Min: <b>{s['min']}</b>   📈 Max: <b>{s['max']}</b>\n━━━━━━━━━━━━━━")
    await show(c, t, kb([[btn("🛒 Sipariş Ver", f"buy:{s['id']}")], [btn("⬅️ Kategoriler", "cats:0")]]))

@user.callback_query(F.data.startswith("buy:"))
async def buy(c: CallbackQuery, state: FSMContext):
    await state.set_state(Ord.link)
    await state.update_data(sid=int(c.data[4:]))
    await show(c, "🔗 Linki gönder:", kb([[btn("❌ İptal", "menu")]]))

@user.message(Ord.link)
async def o_link(m: Message, state: FSMContext):
    link = (m.text or "").strip()
    if not link.startswith("http"): return await m.answer("⚠️ Geçerli bir link gönder (http ile başlamalı).")
    d = await state.get_data()
    s = await q("select * from services where id=?", (d["sid"],), one=True)
    await state.update_data(link=link)
    await state.set_state(Ord.qty)
    await m.answer(f"🔢 Miktar gönder ({s['min']} - {s['max']}):", reply_markup=kb([[btn("❌ İptal", "menu")]]))

@user.message(Ord.qty)
async def o_qty(m: Message, state: FSMContext):
    d = await state.get_data()
    s = await q("select * from services where id=?", (d["sid"],), one=True)
    t = (m.text or "").strip()
    if not t.isdigit() or not (s["min"] <= int(t) <= s["max"]):
        return await m.answer(f"⚠️ {s['min']} ile {s['max']} arasında bir sayı gönder.")
    qty = int(t); price = await calc(s["rate"], qty); cur = await gets("currency")
    await state.update_data(qty=qty, price=price)
    await m.answer(f"🧾 <b>Sipariş özeti</b>\n\n🛍 {esc(s['name'])}\n🔗 {esc(d['link'])}\n🔢 {qty}\n💵 <b>{price:.2f}{cur}</b>",
                   reply_markup=kb([[btn("✅ Onayla", "ook"), btn("❌ İptal", "menu")]]))

@user.callback_query(F.data == "ook")
async def o_ok(c: CallbackQuery, state: FSMContext):
    d = await state.get_data(); await state.clear()
    if not d or "qty" not in d: return await menu(c, c.from_user.id)
    uid = c.from_user.id
    s = await q("select * from services where id=?", (d["sid"],), one=True)
    price = await calc(s["rate"], d["qty"])
    ok = await q("update users set balance=balance-?, spent=spent+? where id=? and balance>=?",
                 (price, price, uid, price), rc=True)
    if not ok: return await show(c, "❌ Yetersiz bakiye.", kb([[btn("💰 Bakiye Yükle", "dep")], HOME]))
    oid = await q("insert into orders(user_id,service_id,link,qty,price,status,created) values(?,?,?,?,?,?,?)",
                  (uid, s["id"], d["link"], d["qty"], price, "Pending", int(time.time())))
    try:
        r = await api(action="add", service=s["id"], link=d["link"], quantity=d["qty"])
        if isinstance(r, dict) and "order" in r:
            await q("update orders set provider_order=? where id=?", (int(r["order"]), oid))
            return await show(c, f"✅ Sipariş alındı! No: <b>#{oid}</b>", kb([[btn("📦 Siparişlerim", "myord")], HOME]))
        err = r.get("error") if isinstance(r, dict) else "bilinmeyen hata"
    except Exception as e:
        err = str(e)
    await q("update users set balance=balance+?, spent=spent-? where id=?", (price, price, uid))
    await q("update orders set status='Error' where id=?", (oid,))
    log.warning("order error: %s", err)
    await show(c, "❌ Sipariş verilemedi, bakiyen iade edildi. Daha sonra tekrar dene.", kb([HOME]))

@user.callback_query(F.data == "myord")
async def myord(c: CallbackQuery):
    rows = await q("select o.id,o.qty,o.status,s.name from orders o left join services s on s.id=o.service_id where o.user_id=? order by o.id desc limit 10",
                   (c.from_user.id,), all=True)
    if not rows: return await show(c, "Henüz siparişin yok.", kb([HOME]))
    t = "📦 <b>SON SİPARİŞLERİN</b>\n━━━━━━━━━━━━━━\n" + "\n".join(
        f"{st_emoji(r['status'])} <b>#{r['id']}</b> • {esc((r['name'] or '')[:28])}\n      🔢 {r['qty']} • <b>{r['status']}</b>" for r in rows)
    await show(c, t, kb([HOME]))

# ---------------- user: account / ref / promo / ai / refund / bug / support ----------------
@user.callback_query(F.data == "acc")
async def acc(c: CallbackQuery):
    u = await q("select * from users where id=?", (c.from_user.id,), one=True)
    n = (await q("select count(*) from orders where user_id=?", (u["id"],), one=True))[0]
    cur = await gets("currency")
    await show(c, f"👤 <b>HESABIM</b>\n━━━━━━━━━━━━━━\n🆔 <code>{u['id']}</code>\n💰 Bakiye: <b>{u['balance']:.2f}{cur}</b>\n"
                  f"🧾 Harcanan: <b>{u['spent']:.2f}{cur}</b>\n📦 Sipariş: <b>{n}</b>\n━━━━━━━━━━━━━━", kb([HOME]))

@user.callback_query(F.data == "ref")
async def ref(c: CallbackQuery):
    me = await bot.get_me()
    n = (await q("select count(*) from users where ref_by=?", (c.from_user.id,), one=True))[0]
    p = await gets("ref_percent")
    await show(c, f"👥 <b>REFERANS SİSTEMİ</b>\n━━━━━━━━━━━━━━\n💸 Davet ettiğin kişilerin her bakiye yüklemesinden <b>%{p}</b> komisyon kazanırsın.\n\n"
                  f"🔗 Linkin:\nhttps://t.me/{me.username}?start=ref_{c.from_user.id}\n\n👥 Davet ettiklerin: <b>{n}</b>\n━━━━━━━━━━━━━━", kb([HOME]))

@user.callback_query(F.data == "promo")
async def promo(c: CallbackQuery, state: FSMContext):
    await state.set_state(Promo.code)
    await show(c, "🎁 Promo kodunu gönder:", kb([[btn("❌ İptal", "menu")]]))

@user.message(Promo.code)
async def promo_code(m: Message, state: FSMContext):
    await state.clear()
    code = (m.text or "").strip().upper()
    p = await q("select * from promos where code=?", (code,), one=True)
    if not p or p["uses_left"] <= 0: return await m.answer("❌ Geçersiz veya tükenmiş kod.", reply_markup=kb([HOME]))
    if await q("select 1 from promo_used where code=? and user_id=?", (code, m.from_user.id), one=True):
        return await m.answer("⚠️ Bu kodu zaten kullandın.", reply_markup=kb([HOME]))
    await q("insert into promo_used values(?,?)", (code, m.from_user.id))
    await q("update promos set uses_left=uses_left-1 where code=?", (code,))
    await q("update users set balance=balance+? where id=?", (p["amount"], m.from_user.id))
    await m.answer(f"✅ {p['amount']:.2f}{await gets('currency')} bakiye eklendi!", reply_markup=kb([HOME]))

@user.callback_query(F.data == "ai")
async def ai_open(c: CallbackQuery, state: FSMContext):
    await state.set_state(AIAsk.chat)
    await show(c, "🤖 <b>YAPAY ZEKA ASİSTANI</b>\n━━━━━━━━━━━━━━\nServis seçimi, büyüme önerileri veya bot hakkında soracağın her şeyi yazabilirsin 👇",
               kb([[btn("🗑 Sohbeti Temizle", "aiclear")], HOME]))

@user.callback_query(F.data == "aiclear")
async def ai_clear(c: CallbackQuery):
    AI_HISTORY.pop(c.from_user.id, None)
    await c.answer("Sohbet geçmişi temizlendi.", show_alert=True)

@user.message(AIAsk.chat)
async def ai_reply(m: Message):
    txt = (m.text or "").strip()
    if not txt: return
    wait = await m.answer("🤖 <i>Yanıt hazırlanıyor...</i>")
    ans = await ask_ai(m.from_user.id, txt)
    try:
        await wait.edit_text(esc(ans), reply_markup=kb([[btn("🗑 Sohbeti Temizle", "aiclear")], HOME]))
    except Exception:
        await m.answer(esc(ans), reply_markup=kb([[btn("🗑 Sohbeti Temizle", "aiclear")], HOME]))

@user.callback_query(F.data == "refund")
async def refund_open(c: CallbackQuery, state: FSMContext):
    await state.set_state(RefundReq.oid)
    await show(c, "💸 <b>İADE DESTEĞİ</b>\n━━━━━━━━━━━━━━\nİade talep ettiğin <b>Sipariş No</b>'yu yaz (örn: 15):", kb([[btn("❌ İptal", "menu")]]))

@user.message(RefundReq.oid)
async def refund_oid(m: Message, state: FSMContext):
    raw = (m.text or "").replace("#", "").strip()
    if not raw.isdigit():
        return await m.answer("⚠️ Geçerli bir sipariş numarası yaz.")
    o = await q("select * from orders where id=? and user_id=?", (int(raw), m.from_user.id), one=True)
    if not o:
        return await m.answer("❌ Bu numaraya ait siparişin bulunamadı.")
    await state.update_data(oid=o["id"], amt=o["price"])
    await state.set_state(RefundReq.reason)
    await m.answer("📝 İade sebebini kısaca yaz:")

@user.message(RefundReq.reason)
async def refund_reason(m: Message, state: FSMContext):
    d = await state.get_data(); await state.clear()
    reason = (m.text or "").strip() or "Belirtilmedi"
    cur = await gets("currency")
    rid = await q("insert into refunds(user_id,order_id,amount,reason,created) values(?,?,?,?,?)",
                  (m.from_user.id, d["oid"], d["amt"], reason, int(time.time())))
    await m.answer(f"✅ İade talebin alındı! Talep No: <b>#{rid}</b>", reply_markup=kb([HOME]))
    for a in ADMINS:
        try:
            await bot.send_message(
                a,
                f"💸 <b>İade Talebi #{rid}</b>\n👤 {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n"
                f"📦 Sipariş: <b>#{d['oid']}</b> • 💵 <b>{d['amt']:.2f}{cur}</b>\n📝 Sebep: {esc(reason)}",
                reply_markup=kb([[btn("✅ İade Et", f"rf:ok:{rid}"), btn("❌ Reddet", f"rf:no:{rid}")]])
            )
        except Exception: pass

@user.callback_query(F.data == "bug")
async def bug_open(c: CallbackQuery, state: FSMContext):
    await state.set_state(BugReq.detail)
    await show(c, "🐞 <b>SORUN BİLDİRME</b>\n━━━━━━━━━━━━━━\nKarşılaştığın hatayı veya sorunu detaylıca yaz:", kb([[btn("❌ İptal", "menu")]]))

@user.message(BugReq.detail)
async def bug_detail(m: Message, state: FSMContext):
    await state.clear()
    detail = (m.text or m.caption or "").strip() or "Detay yazılmadı"
    bid = await q("insert into bugs(user_id,detail,created) values(?,?,?)",
                  (m.from_user.id, detail, int(time.time())))
    await m.answer(f"✅ Sorun bildirimin kaydedildi! Kayıt No: <b>#{bid}</b>", reply_markup=kb([HOME]))
    for a in ADMINS:
        try:
            await bot.send_message(
                a,
                f"🐞 <b>Sorun Bildirimi #{bid}</b>\n👤 {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n\n{esc(detail)}",
                reply_markup=kb([[btn("✉️ Cevapla", f"rep:{m.from_user.id}")]])
            )
        except Exception: pass

@user.callback_query(F.data == "don")
async def don(c: CallbackQuery, state: FSMContext):
    await state.set_state(Don.amount)
    await show(c, "💝 <b>BAĞIŞ YAP</b>\n━━━━━━━━━━━━━━\n🙏 Botu desteklemek için istediğin kadar ⭐ bağışlayabilirsin\n🌟 (1 - 10000)\n\n✍️ Miktarı yaz:",
               kb([[btn("❌ İptal", "menu")]]))

@user.message(Don.amount)
async def don_amount(m: Message, state: FSMContext):
    t = (m.text or "").strip()
    if not t.isdigit() or not (1 <= int(t) <= 10000):
        return await m.answer("⚠️ 1 ile 10000 arasında bir sayı gönder.")
    n = int(t); await state.clear()
    await m.answer_invoice(title="Bağış", description=f"{n} ⭐ bağış. Desteğin için teşekkürler! 💝",
                           payload=f"don:{m.from_user.id}:{n}", currency="XTR",
                           prices=[LabeledPrice(label="Bağış", amount=n)], provider_token="")

@user.callback_query(F.data == "sup")
async def sup(c: CallbackQuery, state: FSMContext):
    await state.set_state(Sup.msg)
    await show(c, "🆘 Mesajını yaz, yetkililere iletilecek:", kb([[btn("❌ İptal", "menu")]]))

@user.message(Sup.msg)
async def sup_msg(m: Message, state: FSMContext):
    await state.clear()
    for a in ADMINS:
        try:
            await bot.send_message(a, f"🆘 <b>Destek</b> • {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n\n{esc(m.text or '[metin değil]')}",
                                   reply_markup=kb([[btn("✉️ Cevapla", f"rep:{m.from_user.id}")]]))
        except Exception: pass
    await m.answer("✅ Mesajın iletildi.", reply_markup=kb([HOME]))

# ---------------- user: deposit ----------------
@user.callback_query(F.data == "dep")
async def dep(c: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = []
    rate = await getf("stars_rate"); cur = await gets("currency")
    t = "💰 <b>BAKİYE YÜKLE</b>\n━━━━━━━━━━━━━━\n"
    if (await gets("founder")).strip():
        rows.append([btn("⭐ Yıldız ile Yükle (kuruculara gönder)", "depgift")])
        t += f"⭐ Yıldız: 1 ⭐ = <b>{rate:g}{cur}</b> bakiye\n"
    if await gets("manual_on") == "1" and (await gets("iban")).strip():
        rows.append([btn("🏦 IBAN ile Yükle (havale/EFT)", "depiban")])
        t += f"🏦 IBAN: <b>+%{await getf('iban_bonus'):g} bonus</b> kazanırsın 🎁\n"
    if not rows: t += "⚠️ Şu an aktif bir yükleme yöntemi yok, destekle iletişime geç.\n"
    rows.append(HOME)
    await show(c, t + "━━━━━━━━━━━━━━", kb(rows))

@user.callback_query(F.data == "depiban")
async def depiban(c: CallbackQuery, state: FSMContext):
    if not (await gets("iban")).strip():
        return await show(c, "⚠️ IBAN şu an ayarlanmamış. Lütfen yıldız ile yükle veya destekle iletişime geç.",
                          kb([[btn("⭐ Yıldız ile yükle", "depgift")], HOME]))
    await state.set_state(Dep.amount)
    mn, mx, cur = await getf("iban_min"), await getf("iban_max"), await gets("currency")
    await show(c, f"🏦 <b>IBAN İLE YÜKLE</b>\n━━━━━━━━━━━━━━\n💵 Tutar aralığı: <b>{mn:g}{cur} - {mx:g}{cur}</b>\n"
                  f"🎁 Bonus: <b>+%{await getf('iban_bonus'):g}</b>\n━━━━━━━━━━━━━━\n✍️ Yüklemek istediğin tutarı yaz:",
               kb([[btn("❌ İptal", "menu")]]))

@user.callback_query(F.data == "depgift")
async def depgift(c: CallbackQuery, state: FSMContext):
    await state.clear()
    fo = (await gets("founder")).strip().lstrip("@")
    if not fo:
        return await show(c, "⚠️ Yıldız ile yükleme şu an ayarlanmamış. IBAN ile yükleyebilir veya destekle iletişime geçebilirsin.", kb([HOME]))
    rate = await getf("stars_rate"); cur = await gets("currency")
    t = (f"⭐ <b>YILDIZ İLE YÜKLE</b>\n━━━━━━━━━━━━━━\n💱 1 ⭐ = <b>{rate:g}{cur}</b> bakiye\n\n"
         f"1️⃣ Aşağıdaki butondan <b>@{esc(fo)}</b> profiline git\n2️⃣ İstediğin kadar ⭐ gönder\n"
         "3️⃣ Geri dön, <b>Gönderdim</b> butonuna bas ve kaç ⭐ gönderdiğini yaz\n\n"
         "✅ Kurucu onaylayınca bakiyen yüklenir.\n━━━━━━━━━━━━━━")
    await show(c, t, kb([[InlineKeyboardButton(text=f"👤 @{fo} profiline git", url=f"https://t.me/{fo}")],
                         [btn("✅ Gönderdim", "giftsent")], HOME]))

@user.callback_query(F.data == "giftsent")
async def giftsent(c: CallbackQuery, state: FSMContext):
    await state.set_state(Dep.gift)
    await c.answer()
    await c.message.answer("✍️ Kaç ⭐ gönderdin? Sayıyı yaz:", reply_markup=kb([[btn("❌ İptal", "menu")]]))

async def new_ref():
    while True:
        ref = "REF" + "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=6))
        if not await q("select 1 from payments where ref=?", (ref,), one=True): return ref

@user.message(Dep.gift)
async def dep_gift(m: Message, state: FSMContext):
    t = (m.text or "").strip().replace(".", "").replace(",", "")
    if not t.isdigit() or int(t) < 1: return await m.answer("⚠️ Geçerli bir sayı gönder (örn: 50).")
    n = int(t); await state.clear()
    rate = await getf("stars_rate"); cur = await gets("currency"); ref = await new_ref()
    amount = round(n * rate, 2)
    pid = await q("insert into payments(user_id,amount,status,created,ref,method,stars) values(?,?,?,?,?,?,?)",
                  (m.from_user.id, amount, "pending", int(time.time()), ref, "star", n))
    await m.answer(f"⭐ <b>YILDIZ BİLDİRİMİ ALINDI</b>\n━━━━━━━━━━━━━━\n⭐ {n} yıldız → <b>{amount:g}{cur}</b>\n"
                   f"🔖 Referans: <code>{ref}</code>\n━━━━━━━━━━━━━━\n"
                   "Kurucu yıldızı gördüğünde bakiyen yüklenir ⏳\n"
                   "İstersen gönderdiğine dair ekran görüntüsü de ekleyebilirsin 👇",
                   reply_markup=kb([[btn("📸 Ekran Görüntüsü Gönder", f"iproof:{pid}")], [btn("❌ İptal", f"icancel:{pid}")]]))
    await notify_payment(pid)

PAID_PING = set()

@user.message(Dep.amount)
async def dep_amount(m: Message, state: FSMContext):
    try: a = round(float((m.text or "").replace(",", ".")), 2)
    except ValueError: return await m.answer("⚠️ Sayı gönder (örn: 100).")
    mn, mx, cur = await getf("iban_min"), await getf("iban_max"), await gets("currency")
    if not (mn <= a <= mx): return await m.answer(f"⚠️ Tutar {mn:g}{cur} ile {mx:g}{cur} arasında olmalı.")
    await state.clear()
    while True:
        ref = "REF" + "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=6))
        if not await q("select 1 from payments where ref=?", (ref,), one=True): break
    pid = await q("insert into payments(user_id,amount,status,created,ref,method) values(?,?,?,?,?,?)",
                  (m.from_user.id, a, "pending", int(time.time()), ref, "iban"))
    ib = await getf("iban_bonus"); credit = a * (1 + ib / 100)
    bank = (await gets("iban_bank")).strip(); name = (await gets("iban_name")).strip()
    t = ("🏦 <b>IBAN İLE YÜKLEME</b>\n━━━━━━━━━━━━━━\n"
         + (f"🏛 Banka: <b>{esc(bank)}</b>\n" if bank else "")
         + (f"👤 Alıcı: <b>{esc(name)}</b>\n" if name else "")
         + f"💳 IBAN: <code>{esc((await gets('iban')).strip())}</code>\n"
         f"💵 Tutar: <b>{a:g}{cur}</b>\n"
         f"🔖 Açıklama (zorunlu): <code>{ref}</code>\n━━━━━━━━━━━━━━\n"
         f"🎁 Bonus %{ib:g} → bakiyene <b>{credit:.2f}{cur}</b> eklenecek\n\n"
         "⚠️ Havale/EFT <b>açıklama</b> kısmına sadece yukarıdaki referans kodunu yaz!\n"
         "Ödemeyi yaptıktan sonra aşağıdan bildir 👇")
    await m.answer(t, reply_markup=kb([[btn("✅ Ödemeyi Yaptım", f"ipaid:{pid}")],
                                       [btn("📸 Dekont Gönder", f"iproof:{pid}")],
                                       [btn("❌ İptal", f"icancel:{pid}")]]))
    await notify_payment(pid)

async def own_pending(uid, pid):
    return await q("select * from payments where id=? and user_id=? and status='pending'", (pid, uid), one=True)

@user.callback_query(F.data.startswith("ipaid:"))
async def ipaid(c: CallbackQuery):
    pid = int(c.data[6:]); p = await own_pending(c.from_user.id, pid)
    if not p: return await c.answer("Bu işlem artık geçerli değil.", show_alert=True)
    if pid in PAID_PING: return await c.answer("Zaten bildirildi, kontrol ediliyor ⏳", show_alert=True)
    PAID_PING.add(pid)
    await c.answer("Bildirildi ✅")
    await notify_payment(pid, "💬 Kullanıcı <b>ödemeyi yaptığını</b> bildirdi.")
    await send_receipt(c.from_user.id, pay_text(p, await gets('currency')), "wait",
                       note=f"📨 Ödemen kontrol ediliyor.\n🔖 Referans: <code>{p['ref']}</code>", markup=kb([HOME]))

@user.callback_query(F.data.startswith("iproof:"))
async def iproof(c: CallbackQuery, state: FSMContext):
    pid = int(c.data[7:])
    if not await own_pending(c.from_user.id, pid): return await c.answer("Bu işlem artık geçerli değil.", show_alert=True)
    await state.set_state(Dep.proof); await state.update_data(pid=pid)
    await c.answer()
    await c.message.answer("📸 Dekont ekran görüntüsünü <b>fotoğraf</b> olarak gönder:", reply_markup=kb([[btn("❌ İptal", "menu")]]))

@user.callback_query(F.data.startswith("icancel:"))
async def icancel(c: CallbackQuery, state: FSMContext):
    await q("update payments set status='cancel' where id=? and user_id=? and status='pending'", (int(c.data[8:]), c.from_user.id))
    await state.clear()
    await menu(c, c.from_user.id)

@user.message(Dep.proof)
async def dep_proof(m: Message, state: FSMContext):
    if not m.photo: return await m.answer("⚠️ Lütfen dekontu fotoğraf olarak gönder.")
    d = await state.get_data(); await state.clear()
    p = await own_pending(m.from_user.id, d.get("pid"))
    if not p: return await m.answer("Bu işlem artık geçerli değil.", reply_markup=kb([HOME]))
    await q("update payments set file_id=? where id=?", (m.photo[-1].file_id, p["id"]))
    await notify_payment(p["id"], "📸 Kullanıcı <b>dekont gönderdi</b>.")
    await send_receipt(m.from_user.id, pay_text(p, await gets('currency')), "wait",
                       note=f"📨 Dekontun iletildi, onay bekleniyor.\n🔖 Referans: <code>{p['ref']}</code>", markup=kb([HOME]))

STATUS = {"done": ("✅", "TAMAMLANDI"), "wait": ("🔄", "DEVAM EDİYOR"),
          "cancel": ("❌", "İPTAL EDİLDİ"), "ban": ("🚫", "YASAKLANDI")}

def make_receipt(uname, amount, when, status):
    """Dekont görselini üretir (PNG bayt). Pillow yoksa None döner."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        def font(size, bold=False):
            names = (["DejaVuSans-Bold.ttf", "/system/fonts/Roboto-Bold.ttf", "/system/fonts/DroidSans-Bold.ttf",
                      "arialbd.ttf", "LiberationSans-Bold.ttf"] if bold else
                     ["DejaVuSans.ttf", "/system/fonts/Roboto-Regular.ttf", "/system/fonts/DroidSans.ttf",
                      "arial.ttf", "LiberationSans-Regular.ttf"])
            for n in names:
                try: return ImageFont.truetype(n, size), True
                except Exception: pass
            try: return ImageFont.load_default(size), False
            except Exception: return ImageFont.load_default(), False
        f_title, ok = font(54, True); f_sub, _ = font(24); f_lab, _ = font(24); f_val, _ = font(38, True); f_st, _ = font(44, True)
        fix = (lambda t: t) if ok else (lambda t: t.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")))
        uname = "".join(ch for ch in uname if ord(ch) < 0x250) or "Kullanici"
        amount = amount.replace("⭐", "Yıldız")
        col = {"done": (34, 170, 90), "wait": (240, 150, 20), "cancel": (220, 50, 50), "ban": (150, 20, 20)}[status]
        W, H = 720, 700
        img = Image.new("RGB", (W, H), (24, 28, 40)); d = ImageDraw.Draw(img)
        d.rounded_rectangle((30, 30, W - 30, H - 30), 30, fill=(255, 255, 255))
        d.rounded_rectangle((30, 30, W - 30, 160), 30, fill=col); d.rectangle((30, 100, W - 30, 160), fill=col)
        d.text((70, 48), fix("DEKONT"), font=f_title, fill=(255, 255, 255))
        d.text((72, 112), fix("Bakiye Yükleme Makbuzu"), font=f_sub, fill=(255, 255, 255))
        y = 195
        for lab, val in [("Kullanıcı adı", uname), ("Tutar", amount), ("Yükleme zamanı (saat:dk:sn)", when)]:
            d.text((70, y), fix(lab), font=f_lab, fill=(120, 125, 140))
            d.text((70, y + 32), fix(val), font=f_val, fill=(25, 30, 45))
            d.line((70, y + 92, W - 70, y + 92), fill=(225, 228, 235), width=2)
            y += 110
        d.rounded_rectangle((70, H - 150, W - 70, H - 70), 40, fill=col)
        txt = fix("DURUM: " + STATUS[status][1])
        for size in (44, 40, 36, 32, 28):
            f_st, _ = font(size, True); bb = d.textbbox((0, 0), txt, font=f_st)
            if bb[2] - bb[0] <= W - 170: break
        d.text(((W - (bb[2] - bb[0])) / 2, H - 110 - (bb[3] - bb[1]) / 2 - bb[1] + 0), txt, font=f_st, fill=(255, 255, 255))
        buf = io.BytesIO(); img.save(buf, "PNG"); return buf.getvalue()
    except Exception as e:
        log.warning("dekont görseli üretilemedi: %s", e)
        return None

async def send_receipt(uid, amount, status, note="", markup=None, channel=False):
    """Kullanıcıya (ve istenirse kanıt kanalına) dekont gönderir."""
    try:
        u = await q("select username,name from users where id=?", (uid,), one=True)
        uname = f"@{u['username']}" if u and u["username"] else (u["name"] if u and u["name"] else f"ID {uid}")
        when = (datetime.now(timezone.utc) + timedelta(hours=TZ_HOURS)).strftime("%d.%m.%Y  %H:%M:%S")
        em, lab = STATUS[status]
        cap = (f"🧾 <b>DEKONT</b>\n━━━━━━━━━━━━━━\n👤 Kullanıcı: <b>{esc(uname)}</b>\n💵 Tutar: <b>{esc(amount)}</b>\n"
               f"🕒 Yükleme zamanı: <b>{when}</b>\n━━━━━━━━━━━━━━\n{em} Durum: <b>{lab}</b>")
        img = await asyncio.to_thread(make_receipt, uname, amount, when, status)
        async def out(chat, caption, mk=None):
            if img: await bot.send_photo(chat, BufferedInputFile(img, "dekont.png"), caption=caption, reply_markup=mk)
            else: await bot.send_message(chat, caption, reply_markup=mk)
        try: await out(uid, cap + (f"\n\n{note}" if note else ""), markup)
        except Exception as e: log.warning("dekont kullanıcıya gitmedi: %s", e)
        ch = (await gets("proof_channel")).strip()
        if channel and ch:
            try: await out(int(ch) if ch.lstrip("-").isdigit() else ch, cap)
            except Exception as e: log.warning("kanıt kanalına gitmedi: %s", e)
    except Exception as e:
        log.warning("dekont hatası: %s", e)

async def credit_deposit(uid, amount, pct=None):
    bonus = amount * (await getf("bonus") if pct is None else pct) / 100
    await q("update users set balance=balance+? where id=?", (amount + bonus, uid))
    u = await q("select ref_by from users where id=?", (uid,), one=True)
    if u and u["ref_by"]:
        com = round(amount * await getf("ref_percent") / 100, 4)
        if com > 0:
            await q("update users set balance=balance+? where id=?", (com, u["ref_by"]))
            try: await bot.send_message(u["ref_by"], f"🎉 Referans komisyonu: <b>{com:.2f}{await gets('currency')}</b>")
            except Exception: pass
    return bonus

# Telegram Stars ödeme (Gate'siz, ödeme asla kaybolmasın)
pay_router = Router()

@pay_router.pre_checkout_query()
async def pre_checkout(pq: PreCheckoutQuery):
    await pq.answer(ok=True)

@pay_router.message(F.successful_payment)
async def paid(m: Message):
    sp = m.successful_payment
    if sp.currency != "XTR": return
    cid = sp.telegram_payment_charge_id
    if sp.invoice_payload.startswith("don:"):
        if await q("select 1 from donations where charge=?", (cid,), one=True): return
        await q("insert into donations(user_id,stars,charge,created) values(?,?,?,?)",
                (m.from_user.id, sp.total_amount, cid, int(time.time())))
        await m.answer(f"💝 {sp.total_amount} ⭐ bağışın için çok teşekkürler!", reply_markup=kb([HOME]))
        for a in ADMINS:
            try: await bot.send_message(a, f"💝 <b>Bağış</b>\n👤 {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n{sp.total_amount} ⭐")
            except Exception: pass
        ch = (await gets("don_channel")).strip()
        if ch:
            try:
                await bot.send_message(int(ch) if ch.lstrip("-").isdigit() else ch,
                                       f"💝 <b>{esc(m.from_user.full_name)}</b> {sp.total_amount} ⭐ bağış yaptı.\nDesteğiniz için çok teşekkürler! 🙏")
            except Exception as e:
                log.warning("bağış kanalına gönderilemedi: %s", e)
        return
    if await q("select 1 from payments where file_id=?", (cid,), one=True): return
    uid, stars = m.from_user.id, sp.total_amount
    credit = round(stars * await getf("stars_rate"), 4); cur = await gets("currency")
    await q("insert into payments(user_id,amount,file_id,status,created) values(?,?,?,?,?)",
            (uid, credit, cid, "ok", int(time.time())))
    bonus = await credit_deposit(uid, credit)
    note = f"✅ {stars} ⭐ alındı! <b>{credit:.2f}{cur}</b> bakiyen yüklendi." + (f" (+{bonus:.2f}{cur} bonus)" if bonus else "")
    await send_receipt(uid, f"{stars} ⭐ → {credit:.2f}{cur}", "done", note=note, markup=kb([HOME]), channel=True)
    for a in ADMINS:
        try: await bot.send_message(a, f"⭐ <b>Yıldız ödemesi</b>\n👤 {esc(m.from_user.full_name)} (<code>{uid}</code>)\n{stars} ⭐ → {credit:.2f}{cur}")
        except Exception: pass

def pay_text(p, cur):
    return f"{p['stars']} ⭐ → {p['amount']:g}{cur}" if p["method"] == "star" else f"{p['amount']:g}{cur}"

async def notify_payment(pid, extra=""):
    p = await q("select * from payments where id=?", (pid,), one=True)
    u = await q("select username,name from users where id=?", (p["user_id"],), one=True)
    who = esc((u["name"] if u else None) or "?") + (f" (@{u['username']})" if u and u["username"] else "")
    when = (datetime.now(timezone.utc) + timedelta(hours=TZ_HOURS)).strftime("%d.%m.%Y %H:%M:%S")
    cur = await gets("currency")
    star = p["method"] == "star"
    amt = f"{p['stars']} ⭐ (= {p['amount']:g}{cur})" if star else f"{p['amount']:g}{cur}"
    default = "⏳ Kullanıcı yıldız gönderdiğini söylüyor." if star else "⏳ Kullanıcı bu tutarı yüklemeyi deniyor."
    ask = ("❓ <b>Size yıldız geldi mi?</b>\n<i>(Gönderen adını ve varsa hediye mesajındaki referans kodunu kontrol edin)</i>" if star else
           "❓ <b>Size bakiye geldi mi?</b>\n<i>(Banka açıklamasındaki referans kodunu kontrol edin)</i>")
    cap = (f"{'⭐ YILDIZ' if star else '💳 IBAN'} YÜKLEME #{pid}\n━━━━━━━━━━━━━━\n👤 {who}\n🆔 <code>{p['user_id']}</code>\n"
           f"💵 Tutar: <b>{amt}</b>\n🔖 Referans: <code>{p['ref'] or '-'}</code>\n🕒 {when}\n━━━━━━━━━━━━━━\n"
           f"{extra or default}\n\n{ask}")
    cap = "<b>" + cap.split("\n", 1)[0] + "</b>\n" + cap.split("\n", 1)[1]
    mk = kb([[btn("✅ Geldi", f"pay:ok:{pid}"), btn("❌ Gelmedi", f"pay:no:{pid}")]])
    for a in ADMINS:
        try:
            if p["file_id"]: await bot.send_photo(a, p["file_id"], caption=cap, reply_markup=mk)
            else: await bot.send_message(a, cap, reply_markup=mk)
        except Exception: pass

# ---------------- background: order status ----------------
async def on_status(r, st, d):
    refund = 0
    if st in ("Canceled", "Cancelled", "Refunded", "Fail", "Failed"): refund = r["price"]
    elif st == "Partial":
        rem = int(float(d.get("remains") or 0))
        refund = round(r["price"] * rem / max(r["qty"], 1), 4)
    if refund > 0:
        await q("update users set balance=balance+?, spent=spent-? where id=?", (refund, refund, r["user_id"]))
    msg = f"{st_emoji(st)} <b>Sipariş #{r['id']}</b> durumu: <b>{st}</b>"
    if refund > 0: msg += f"\n💸 İade: {refund:.2f}{await gets('currency')}"
    try: await bot.send_message(r["user_id"], msg)
    except Exception: pass

async def status_loop():
    while True:
        try:
            rows = await q("select * from orders where provider_order is not null and status in ('Pending','In progress','Processing')", all=True)
            for i in range(0, len(rows), 50):
                part = rows[i:i + 50]
                res = await api(action="status", orders=",".join(str(r["provider_order"]) for r in part))
                if not isinstance(res, dict): continue
                for r in part:
                    d = res.get(str(r["provider_order"]))
                    if not isinstance(d, dict) or "status" not in d or d["status"] == r["status"]: continue
                    await q("update orders set status=? where id=?", (d["status"], r["id"]))
                    await on_status(r, d["status"], d)
        except Exception as e:
            log.warning("status loop: %s", e)
        await asyncio.sleep(90)

# ---------------- admin (dokunulmadan aynı düzen) ----------------
@admin.message(Command("admin"))
async def adm_cmd(m: Message, state: FSMContext):
    await state.clear(); await adm_panel(m)

@admin.callback_query(F.data == "adm")
async def adm_cb(c: CallbackQuery, state: FSMContext):
    await state.clear(); await adm_panel(c)

async def adm_panel(ev):
    users = (await q("select count(*) from users", one=True))[0]
    orders = (await q("select count(*) from orders", one=True))[0]
    pend = (await q("select count(*) from payments where status='pending'", one=True))[0]
    api_ok = "🟢 bağlı" if await gets("api_url") and await gets("api_key") else "🔴 API girilmedi (Ayarlar)"
    txt = (f"🛠 <b>ADMİN PANELİ</b>\n━━━━━━━━━━━━━━\n👥 {users} kullanıcı  •  📦 {orders} sipariş\n"
           f"⏳ {pend} bekleyen ödeme\n🔌 Sağlayıcı: {api_ok}\n━━━━━━━━━━━━━━\nBir işlem seç 👇")
    await show(ev, txt, kb([
        [btn("🔌 API Bağla (Site + Anahtar)", "apim")],
        [btn("📊 İstatistik", "stats"), btn("👥 Kullanıcı", "usr")],
        [btn("📢 Duyuru", "bc"), btn("📡 Kanallar", "chs")],
        [btn("🔄 Servisleri Çek", "sync"), btn("🗂 Kategoriler", "acat:0")],
        [btn("➕ Kategori Ekle", "aaddcat"), btn("➕ Servis Ekle", "aaddsrv")],
        [btn("🗑 Kategori Sil", "adelcat:0"), btn("🗑 Servis Sil", "adelsrv:0")],
        [btn("💳 Bekleyen Ödemeler", "pend"), btn("🎟 Promo Oluştur", "pro")],
        [btn("💝 Bağışlar", "dons"), btn("🤖 Klonlar", "clones_adm")],
        [btn("⚙️ Ayarlar", "sets")], HOME]))

BACK = [btn("⬅️ Admin", "adm")]

@admin.callback_query(F.data == "stats")
async def stats(c: CallbackQuery):
    day = int(time.time()) - 86400
    g = lambda s, a=(): q(s, a, one=True)
    users = (await g("select count(*) from users"))[0]
    new = (await g("select count(*) from users where joined>?", (day,)))[0]
    orders = (await g("select count(*) from orders"))[0]
    rev = (await g("select coalesce(sum(price),0) from orders where status!='Error'"))[0]
    dep = (await g("select coalesce(sum(amount),0) from payments where status='ok'"))[0]
    pend = (await g("select count(*) from payments where status='pending'"))[0]
    don = (await g("select coalesce(sum(stars),0) from donations"))[0]
    cur = await gets("currency")
    await show(c, f"📊 <b>İSTATİSTİK</b>\n━━━━━━━━━━━━━━\n👥 Kullanıcı: {users} (24s: +{new})\n📦 Sipariş: {orders}\n"
                  f"💵 Satış: {rev:.2f}{cur}\n💳 Toplam yükleme: {dep:.2f}{cur}\n⏳ Bekleyen ödeme: {pend}\n💝 Toplam bağış: {don} ⭐", kb([BACK]))

@admin.callback_query(F.data == "apim")
async def apim(c: CallbackQuery, state: FSMContext):
    await state.clear()
    url, key = await gets("api_url"), await gets("api_key")
    n = (await q("select count(*) from services", one=True))[0]
    t = ("🔌 <b>API BAĞLANTISI</b>\n━━━━━━━━━━━━━━\n"
         f"🔗 Site: <code>{short(url, 40)}</code>\n🔑 Anahtar: <code>{(key[:4] + '••••') if key else '—'}</code>\n"
         f"📦 Çekilmiş servis: <b>{n}</b>\n━━━━━━━━━━━━━━\n"
         "ℹ️ Sağlayıcının API adresi genelde şöyledir:\n<code>https://site.com/api/v2</code>")
    await show(c, t, kb([[btn("🔗 Site Adresi (URL)", "set:api_url"), btn("🔑 Anahtar (Key)", "set:api_key")],
                         [btn("🧪 Bağlantıyı Test Et", "apitest"), btn("🔄 Servisleri Çek", "sync")], BACK]))

@admin.callback_query(F.data == "apitest")
async def apitest(c: CallbackQuery):
    await c.answer("Test ediliyor...")
    try:
        r = await api(action="balance")
        if isinstance(r, dict) and "balance" in r:
            t = f"✅ <b>Bağlantı başarılı!</b>\n💰 Sağlayıcı bakiyesi: <b>{r['balance']} {r.get('currency', '')}</b>"
        else:
            t = f"❌ Sağlayıcı hata verdi:\n<code>{esc(str(r)[:300])}</code>\nAnahtarı kontrol et."
    except Exception as e:
        t = f"❌ Bağlanılamadı:\n<code>{esc(str(e)[:300])}</code>\nSite adresini kontrol et."
    await show(c, t, kb([[btn("🔌 API Menüsü", "apim")], BACK]))

@admin.callback_query(F.data == "dons")
async def dons(c: CallbackQuery):
    rows = await q("select d.stars, d.created, u.name from donations d left join users u on u.id=d.user_id order by d.id desc limit 15", all=True)
    tot = await q("select coalesce(sum(stars),0), count(*) from donations", one=True)
    t = f"💝 <b>BAĞIŞLAR</b>\n━━━━━━━━━━━━━━\n🌟 Toplam: <b>{tot[0]} ⭐</b>  •  🎁 {tot[1]} bağış\n━━━━━━━━━━━━━━\n"
    if not rows: t += "\nHenüz bağış yok 🌱"
    for r in rows:
        d = time.strftime("%d.%m %H:%M", time.localtime(r["created"]))
        t += f"💖 <b>{esc(r['name'] or '?')}</b> — {r['stars']} ⭐  <i>{d}</i>\n"
    await show(c, t, kb([BACK]))

# --- settings
SHORT = {"api_url": "🔗 API URL", "api_key": "🔑 API Key", "markup": "📈 Kâr %", "usd_rate": "💱 Kur",
         "currency": "💲 Simge", "stars_rate": "⭐ Yıldız kuru",
         "bonus": "🎁 Bonus %", "min_deposit": "📉 Min yükleme", "ref_percent": "👥 Referans %",
         "don_channel": "💝 Bağış kanalı", "proof_channel": "🧾 Kanıt kanalı",
         "founder": "👑 Kurucu", "iban": "💳 IBAN", "iban_name": "👤 Alıcı adı", "iban_bank": "🏛 Banka", "iban_min": "📉 Min tutar",
         "iban_max": "📈 Max tutar", "iban_bonus": "🎁 IBAN bonusu %", "pay_info": "🏦 Ödeme bilgisi", "welcome": "👋 Karşılama",
         "ai_api_key": "🤖 Yapay Zeka Key", "ai_model": "🧠 Yapay Zeka Model"}
SECTIONS = [
    ("🔌 Sağlayıcı API", ["api_url", "api_key"]),
    ("💹 Fiyatlandırma", ["markup", "usd_rate", "currency"]),
    ("⭐ Yıldız / Bakiye", ["founder", "stars_rate", "bonus"]),
    ("🏦 IBAN", ["iban", "iban_name", "iban_bank", "iban_min", "iban_max", "iban_bonus"]),
    ("🤖 Yapay Zeka", ["ai_api_key", "ai_model"]),
    ("🧩 Diğer", ["ref_percent", "don_channel", "proof_channel", "welcome"]),
]

def short(v, n=28):
    return (esc(v[:n]) + ("…" if len(v) > n else "")) if v else "—"

@admin.callback_query(F.data == "sets")
async def sets_menu(c: CallbackQuery):
    g = {k: await gets(k) for k in LABELS}
    if g["api_key"]: g["api_key"] = g["api_key"][:4] + "••••"
    if g["ai_api_key"]: g["ai_api_key"] = g["ai_api_key"][:4] + "••••"
    t = "⚙️ <b>AYARLAR</b>\n━━━━━━━━━━━━━━\n"
    rows = []
    for title, keys in SECTIONS:
        t += f"\n<b>{title}</b>\n"
        for k in keys:
            t += f"  {SHORT[k]}: <code>{short(g[k])}</code>\n"
        btns = [btn(SHORT[k], f"set:{k}") for k in keys]
        rows += [btns[i:i + 2] for i in range(0, len(btns), 2)]
    mt = await gets("maintenance") == "1"; mo = await gets("manual_on") == "1"
    t += "\n━━━━━━━━━━━━━━\nDeğiştirmek istediğine dokun 👇"
    rows.append([btn(f"🛠 Bakım: {'🔴 AÇIK' if mt else '🟢 kapalı'}", "tog:maintenance"),
                 btn(f"🏦 IBAN: {'🟢 AÇIK' if mo else '⚪ kapalı'}", "tog:manual_on")])
    rows.append(BACK)
    await show(c, t, kb(rows))

@admin.callback_query(F.data.startswith("tog:"))
async def tog(c: CallbackQuery):
    k = c.data[4:]
    if k in ("maintenance", "manual_on"):
        await sets(k, "0" if await gets(k) == "1" else "1")
    await sets_menu(c)

@admin.callback_query(F.data.startswith("set:"))
async def set_ask(c: CallbackQuery, state: FSMContext):
    k = c.data[4:]
    await state.set_state(Adm.setval); await state.update_data(k=k)
    back = "apim" if k in ("api_url", "api_key") else "sets"
    await show(c, f"✏️ <b>{LABELS[k]}</b> için yeni değeri gönder:", kb([[btn("❌ İptal", back)]]))

@admin.message(Adm.setval)
async def set_val(m: Message, state: FSMContext):
    d = await state.get_data(); k = d["k"]; v = (m.text or "").strip()
    if k in NUMERIC:
        try: float(v.replace(",", "."))
        except ValueError: return await m.answer("⚠️ Sayı gönder.")
        v = v.replace(",", ".")
    await sets(k, v); await state.clear()
    if k in ("api_key", "ai_api_key"):
        try: await m.delete()   # anahtarı sohbette bırakma
        except Exception: pass
    is_api = k in ("api_url", "api_key")
    await m.answer("✅ Kaydedildi." + ("\n🧪 Şimdi bağlantıyı test edebilirsin." if is_api else ""),
                   reply_markup=kb([[btn("🔌 API Menüsü", "apim")] if is_api else [btn("⚙️ Ayarlar", "sets")], BACK]))

# --- services
@admin.callback_query(F.data == "sync")
async def sync(c: CallbackQuery):
    await c.answer("Çekiliyor...")
    try:
        r = await api(action="services")
        if not isinstance(r, list): raise Exception(str(r)[:200])
        for s in r:
            await q("insert into services(id,name,category,rate,min,max) values(?,?,?,?,?,?) "
                    "on conflict(id) do update set name=excluded.name,category=excluded.category,rate=excluded.rate,min=excluded.min,max=excluded.max",
                    (int(s["service"]), s["name"], s.get("category", "Diğer"), float(s["rate"]), int(s["min"]), int(s["max"])))
        await show(c, f"✅ {len(r)} servis güncellendi.", kb([BACK]))
    except Exception as e:
        await show(c, f"❌ Hata: {esc(str(e))}\n\nAPI URL ve Key ayarlarını kontrol et.", kb([BACK]))

@admin.callback_query(F.data.startswith("acat:"))
async def acat(c: CallbackQuery):
    page = int(c.data[5:])
    cs = [r for r in await q("select category, max(active) a from services group by category order by category", all=True)]
    chunk = cs[page * PER:(page + 1) * PER]
    rows = [[btn(f"{'✅' if r['a'] else '❌'} {r['category'][:36]}", f"atg:{page*PER+i}:{page}")] for i, r in enumerate(chunk)]
    nav = []
    if page > 0: nav.append(btn("⬅️", f"acat:{page-1}"))
    if (page + 1) * PER < len(cs): nav.append(btn("➡️", f"acat:{page+1}"))
    if nav: rows.append(nav)
    rows.append(BACK)
    await show(c, "🗂 Kategoriyi aç/kapat (dokununca değişir):", kb(rows))

@admin.callback_query(F.data.startswith("atg:"))
async def atg(c: CallbackQuery):
    _, i, page = c.data.split(":")
    cs = await q("select category, max(active) a from services group by category order by category", all=True)
    r = cs[int(i)]
    await q("update services set active=? where category=?", (0 if r["a"] else 1, r["category"]))
    c.data = f"acat:{page}"
    await acat(c)



@admin.callback_query(F.data.startswith("adelcat:"))
async def adelcat(c: CallbackQuery):
    page = int(c.data[8:])
    cs = await q("select category, count(*) cnt from services group by category order by category", all=True)
    if not cs:
        return await show(c, "📭 Silinecek kategori bulunamadı.", kb([BACK]))
    chunk = cs[page * PER:(page + 1) * PER]
    rows = [[btn(f"🗑 {r['category'][:32]} ({r['cnt']})", f"adelcat_do:{page*PER+i}:{page}")] for i, r in enumerate(chunk)]
    nav = []
    if page > 0: nav.append(btn("⬅️", f"adelcat:{page-1}"))
    if (page + 1) * PER < len(cs): nav.append(btn("➡️", f"adelcat:{page+1}"))
    if nav: rows.append(nav)
    rows.append(BACK)
    await show(c, "🗑 <b>Kategori Sil</b>\n━━━━━━━━━━━━━━\nSilmek istediğin kategoriyi seç (içindeki servisler de silinir):", kb(rows))

@admin.callback_query(F.data.startswith("adelcat_do:"))
async def adelcat_do(c: CallbackQuery):
    _, i, page = c.data.split(":")
    cs = await q("select category, count(*) cnt from services group by category order by category", all=True)
    idx = int(i)
    if idx >= len(cs):
        return await show(c, "❌ Kategori bulunamadı.", kb([BACK]))
    cat_name = cs[idx]["category"]
    cnt = cs[idx]["cnt"]
    await q("delete from services where category=?", (cat_name,))
    await c.answer(f"Silindi: {cat_name}", show_alert=False)
    total_after = len(await q("select distinct category from services", all=True))
    max_page = max(0, (total_after - 1) // PER)
    c.data = f"adelcat:{min(int(page), max_page)}"
    await adelcat(c)

@admin.callback_query(F.data.startswith("adelsrv:"))
async def adelsrv(c: CallbackQuery, state: FSMContext):
    await state.clear()
    page = int(c.data[8:])
    ss = await q("select id, name, category, rate from services order by id desc", all=True)
    rows = [[btn("🔢 ID ile Servis Sil", "adelsrv_by_id")]]
    if ss:
        chunk = ss[page * PER:(page + 1) * PER]
        for s in chunk:
            rows.append([btn(f"🗑 #{s['id']} {s['name'][:30]}", f"adelsrv_do:{s['id']}:{page}")])
        nav = []
        if page > 0: nav.append(btn("⬅️", f"adelsrv:{page-1}"))
        if (page + 1) * PER < len(ss): nav.append(btn("➡️", f"adelsrv:{page+1}"))
        if nav: rows.append(nav)
    rows.append(BACK)
    msg = "🗑 <b>Servis Sil</b>\n━━━━━━━━━━━━━━\nListeden servis seçebilir veya ID ile silebilirsin:" if ss else "📭 Kayıtlı servis yok. ID ile silmeyi deneyebilirsin:"
    await show(c, msg, kb(rows))

@admin.callback_query(F.data == "adelsrv_by_id")
async def adelsrv_by_id(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.delsrv_id)
    await show(c, "🔢 Silmek istediğin servisin <b>ID</b> numarasını yazıp gönder:", kb([[btn("❌ İptal", "adelsrv:0")]]))

@admin.message(Adm.delsrv_id)
async def adelsrv_by_id_save(m: Message, state: FSMContext):
    txt_id = (m.text or "").strip()
    try:
        sid = int(txt_id)
    except Exception:
        return await m.answer("❌ Geçerli bir sayısal servis ID gir.", reply_markup=kb([[btn("❌ İptal", "adelsrv:0")]]))
    await state.clear()
    ex = await q("select id, name, category from services where id=?", (sid,), one=True)
    if not ex:
        return await m.answer(f"❌ <code>{sid}</code> ID'li servis bulunamadı.", reply_markup=kb([BACK]))
    await q("delete from services where id=?", (sid,))
    await m.answer(f"🗑 Servis silindi:\n<b>#{ex['id']}</b> — {esc(ex['name'])} (<i>{esc(ex['category'])}</i>)", reply_markup=kb([BACK]))

@admin.callback_query(F.data.startswith("adelsrv_do:"))
async def adelsrv_do(c: CallbackQuery, state: FSMContext):
    _, sid_s, page_s = c.data.split(":")
    sid, page = int(sid_s), int(page_s)
    ex = await q("select id, name from services where id=?", (sid,), one=True)
    await q("delete from services where id=?", (sid,))
    await c.answer(f"Silindi: #{sid}" if ex else "Tamam", show_alert=False)
    total_after = (await q("select count(*) from services", one=True))[0]
    max_page = max(0, (total_after - 1) // PER)
    c.data = f"adelsrv:{min(page, max_page)}"
    await adelsrv(c, state)

@admin.callback_query(F.data == "aaddcat")
async def aaddcat(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.addcat)
    await show(c, "➕ <b>Yeni Kategori Ekle</b>\n━━━━━━━━━━━━━━\nKategori adını yazıp gönder (ör: <code>Instagram Takipçi</code>):", kb([BACK]))

@admin.message(Adm.addcat)
async def aaddcat_save(m: Message, state: FSMContext):
    cat_name = (m.text or "").strip()
    if not cat_name:
        return await m.answer("❌ Boş kategori adı olamaz.", reply_markup=kb([BACK]))
    await state.clear()
    # Kategori menüsünde görünmesi için aktif kayıt ekle (zaten varsa aktif yap)
    ex = await q("select id from services where category=?", (cat_name,), one=True)
    if ex:
        await q("update services set active=1 where category=?", (cat_name,))
    else:
        # Otomatik benzersiz negatif ID ile kategori yer tutucu servis kaydı oluştur
        row_min = await q("select coalesce(min(id), 0) from services", one=True)
        new_id = (row_min[0] if row_min and row_min[0] < 0 else 0) - 1
        await q("insert into services(id,name,category,rate,min,max,active) values(?,?,?,?,?,?,1)",
                (new_id, f"{cat_name} — Varsayılan Servis", cat_name, 10.0, 10, 10000))
    await m.answer(f"✅ <b>{esc(cat_name)}</b> kategorisi eklendi ve aktif edildi.", reply_markup=kb([BACK]))

@admin.callback_query(F.data == "aaddsrv")
async def aaddsrv(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.addsrv)
    t = ("➕ <b>Yeni Servis Ekle</b>\n━━━━━━━━━━━━━━\n"
         "Şu formatta tek mesaj gönder:\n"
         "<code>Kategori | Servis Adı | 1K Fiyat | Min | Max</code>\n\n"
         "Örnek:\n<code>TikTok İzlenme | Hızlı İzlenme | 5.5 | 50 | 100000</code>")
    await show(c, t, kb([BACK]))

@admin.message(Adm.addsrv)
async def aaddsrv_save(m: Message, state: FSMContext):
    raw = (m.text or "").strip()
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) < 3:
        return await m.answer("❌ Format hatalı. En az: <code>Kategori | Servis Adı | 1K Fiyat</code>", reply_markup=kb([BACK]))
    cat_name = parts[0]
    srv_name = parts[1]
    try:
        rate = float(parts[2].replace(",", "."))
        s_min = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 10
        s_max = int(parts[4]) if len(parts) >= 5 and parts[4].isdigit() else 10000
    except Exception:
        return await m.answer("❌ Fiyat, Min ve Max sayısal olmalıdır.", reply_markup=kb([BACK]))
    if not cat_name or not srv_name or rate < 0:
        return await m.answer("❌ Kategori, servis adı ve geçerli fiyat girin.", reply_markup=kb([BACK]))
    await state.clear()
    row_min = await q("select coalesce(min(id), 0) from services", one=True)
    new_id = (row_min[0] if row_min and row_min[0] < 0 else 0) - 1
    await q("insert into services(id,name,category,rate,min,max,active) values(?,?,?,?,?,?,1)",
            (new_id, srv_name, cat_name, rate, s_min, s_max))
    await m.answer(
        f"✅ <b>Servis eklendi</b>\n━━━━━━━━━━━━━━\n"
        f"📂 Kategori: <b>{esc(cat_name)}</b>\n"
        f"🛎 Servis: <b>{esc(srv_name)}</b>\n"
        f"💵 1K Fiyat: <b>{rate}</b>  •  Min/Max: <b>{s_min}/{s_max}</b>",
        reply_markup=kb([BACK])
    )

# --- users
@admin.callback_query(F.data == "usr")
async def usr(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.uid)
    await show(c, "👥 Kullanıcı ID'sini gönder:", kb([BACK]))

async def user_card(uid):
    u = await q("select * from users where id=?", (uid,), one=True)
    if not u: return "Kullanıcı bulunamadı.", kb([BACK])
    n = (await q("select count(*) from orders where user_id=?", (uid,), one=True))[0]
    t = (f"👤 <b>{esc(u['name'] or '')}</b> @{u['username'] or '-'}\n🆔 <code>{uid}</code>\n💰 {u['balance']:.2f}\n"
         f"🧾 Harcanan: {u['spent']:.2f}\n📦 Sipariş: {n}\n🚫 Ban: {'evet' if u['banned'] else 'hayır'}")
    return t, kb([[btn("✅ Banı Kaldır" if u["banned"] else "🚫 Banla", f"ub:{uid}:{0 if u['banned'] else 1}"),
                   btn("💰 Bakiye", f"ubal:{uid}")], [btn("✉️ Mesaj", f"rep:{uid}")], BACK])

@admin.message(Adm.uid)
async def usr_id(m: Message, state: FSMContext):
    await state.clear()
    if not (m.text or "").strip().isdigit(): return await m.answer("⚠️ Sayısal ID gönder.", reply_markup=kb([BACK]))
    t, k = await user_card(int(m.text)); await m.answer(t, reply_markup=k)

@admin.callback_query(F.data.startswith("ub:"))
async def ub(c: CallbackQuery):
    _, uid, v = c.data.split(":")
    await q("update users set banned=? where id=?", (int(v), int(uid)))
    t, k = await user_card(int(uid)); await show(c, t, k)

@admin.callback_query(F.data.startswith("ubal:"))
async def ubal(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.bal); await state.update_data(uid=int(c.data[5:]))
    await show(c, "💰 Eklenecek tutarı yaz (çıkarmak için - ile, örn: -50):", kb([BACK]))

@admin.message(Adm.bal)
async def bal_val(m: Message, state: FSMContext):
    d = await state.get_data()
    try: a = float((m.text or "").replace(",", "."))
    except ValueError: return await m.answer("⚠️ Sayı gönder.")
    await state.clear()
    await q("update users set balance=balance+? where id=?", (a, d["uid"]))
    t, k = await user_card(d["uid"]); await m.answer("✅ Güncellendi.\n\n" + t, reply_markup=k)

@admin.callback_query(F.data.startswith("rep:"))
async def rep(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.reply); await state.update_data(uid=int(c.data[4:]))
    await show(c, "✉️ Kullanıcıya gönderilecek mesajı yaz:", kb([BACK]))

@admin.message(Adm.reply)
async def rep_send(m: Message, state: FSMContext):
    d = await state.get_data(); await state.clear()
    try:
        await bot.send_message(d["uid"], f"📩 <b>Yetkili mesajı:</b>\n\n{esc(m.text or '')}")
        await m.answer("✅ Gönderildi.", reply_markup=kb([BACK]))
    except Exception:
        await m.answer("❌ Gönderilemedi (kullanıcı botu engellemiş olabilir).", reply_markup=kb([BACK]))

# --- broadcast
@admin.callback_query(F.data == "bc")
async def bc(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.bc)
    await show(c, "📢 Duyuru metnini gönder (HTML kullanabilirsin):", kb([BACK]))

@admin.message(Adm.bc)
async def bc_text(m: Message, state: FSMContext):
    await state.update_data(text=m.html_text or m.text or "")
    await m.answer(f"Önizleme:\n\n{m.html_text or m.text}\n\nGönderilsin mi?",
                   reply_markup=kb([[btn("✅ Gönder", "bcok"), btn("❌ İptal", "adm")]]))

@admin.callback_query(F.data == "bcok")
async def bc_ok(c: CallbackQuery, state: FSMContext):
    d = await state.get_data(); await state.clear()
    if not d.get("text"): return await adm_panel(c)
    await show(c, "⏳ Gönderiliyor...")
    ok = fail = 0
    for u in await q("select id from users where banned=0", all=True):
        try: await bot.send_message(u["id"], d["text"]); ok += 1
        except Exception: fail += 1
        await asyncio.sleep(0.05)
    await c.message.answer(f"✅ Tamamlandı. Başarılı: {ok} • Başarısız: {fail}", reply_markup=kb([BACK]))

# --- channels
@admin.callback_query(F.data == "chs")
async def chs(c: CallbackQuery):
    rows = [[btn(f"🗑 {r['chat']}", f"chd:{r['id']}")] for r in await q("select * from channels", all=True)]
    rows += [[btn("➕ Kanal Ekle", "cha")], BACK]
    await show(c, "📡 <b>Zorunlu kanallar</b>\n(Bot, kanalda yönetici olmalı)", kb(rows))

@admin.callback_query(F.data.startswith("chd:"))
async def chd(c: CallbackQuery):
    await q("delete from channels where id=?", (int(c.data[4:]),)); await chs(c)

@admin.callback_query(F.data == "cha")
async def cha(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.chan)
    await show(c, "Herkese açık kanal: <code>@kanaladi</code>\nÖzel kanal: <code>-100123456789 https://t.me/+davetlinki</code>", kb([BACK]))

@admin.message(Adm.chan)
async def chan_add(m: Message, state: FSMContext):
    parts = (m.text or "").split()
    if not parts: return await m.answer("⚠️ Geçersiz.")
    chat = parts[0]
    url = parts[1] if len(parts) > 1 else f"https://t.me/{chat.lstrip('@')}"
    try:
        await bot.get_chat(int(chat) if chat.lstrip("-").isdigit() else chat)
    except Exception:
        return await m.answer("❌ Kanal bulunamadı. Botu kanala yönetici olarak eklediğinden emin ol.")
    await q("insert into channels(chat,url) values(?,?)", (chat, url)); await state.clear()
    await m.answer("✅ Kanal eklendi.", reply_markup=kb([[btn("📡 Kanallar", "chs")], BACK]))

# --- promo
@admin.callback_query(F.data == "pro")
async def pro(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.promo)
    await show(c, "🎟 Format: <code>KOD TUTAR KULLANIM</code>\nÖrnek: <code>YAZ25 10 100</code>", kb([BACK]))

@admin.message(Adm.promo)
async def pro_make(m: Message, state: FSMContext):
    try:
        code, amt, uses = (m.text or "").split()
        await q("insert or replace into promos values(?,?,?)", (code.upper(), float(amt), int(uses)))
    except Exception:
        return await m.answer("⚠️ Format hatalı. Örnek: YAZ25 10 100")
    await state.clear()
    await m.answer(f"✅ Kod oluşturuldu: <code>{code.upper()}</code>", reply_markup=kb([BACK]))

# --- payments & refunds
@admin.callback_query(F.data == "pend")
async def pend(c: CallbackQuery):
    rows = await q("select id from payments where status='pending' order by id limit 10", all=True)
    if not rows: return await show(c, "Bekleyen ödeme yok.", kb([BACK]))
    await c.answer()
    for r in rows: await notify_payment(r["id"])

@admin.callback_query(F.data.startswith("pay:"))
async def pay(c: CallbackQuery):
    _, act, pid = c.data.split(":"); pid = int(pid)
    st = "ok" if act == "ok" else "no"
    if not await q("update payments set status=? where id=? and status in ('pending','cancel')", (st, pid), rc=True):
        return await c.answer("Bu ödeme zaten işlenmiş.", show_alert=True)
    p = await q("select * from payments where id=?", (pid,), one=True)
    cur = await gets("currency")
    if st == "ok":
        bonus = await credit_deposit(p["user_id"], p["amount"], await getf("iban_bonus") if p["method"] == "iban" else None)
        msg = (f"✅ {p['stars']} ⭐ onaylandı! " if p["method"] == "star" else "✅ ") + f"{p['amount']:g}{cur} bakiyeniz yüklendi!" + (f" (+{bonus:.2f}{cur} bonus 🎁)" if bonus else "")
    else:
        msg = "❌ Ödemeniz reddedildi. Sorun varsa destek ile iletişime geçin."
    await send_receipt(p["user_id"], pay_text(p, cur), "done" if st == "ok" else "cancel",
                       note=msg, channel=(st == "ok"))
    tag = "✅ BAKİYE GELDİ - YÜKLENDİ" if st == "ok" else "❌ GELMEDİ - REDDEDİLDİ"
    try:
        if c.message.photo: await c.message.edit_caption(caption=(c.message.html_text or "") + f"\n\n{tag}")
        else: await c.message.edit_text((c.message.html_text or "") + f"\n\n{tag}")
    except Exception: pass
    await c.answer("Tamam")

@admin.callback_query(F.data.startswith("rf:"))
async def rf_act(c: CallbackQuery):
    _, act, rid = c.data.split(":"); rid = int(rid)
    r = await q("select * from refunds where id=?", (rid,), one=True)
    if not r or r["status"] != "pending":
        return await c.answer("Bu iade talebi zaten işlenmiş.", show_alert=True)
    cur = await gets("currency")
    if act == "ok":
        await q("update refunds set status='approved' where id=?", (rid,))
        await q("update users set balance=balance+? where id=?", (r["amount"], r["user_id"]))
        await show(c, f"✅ İade #{rid} onaylandı ({r['amount']:.2f}{cur}).")
        try:
            await bot.send_message(r["user_id"], f"✅ <b>#{r['order_id']}</b> numaralı sipariş için <b>{r['amount']:.2f}{cur}</b> iade bakiyene eklendi.")
        except Exception: pass
    else:
        await q("update refunds set status='rejected' where id=?", (rid,))
        await show(c, f"❌ İade #{rid} reddedildi.")
        try:
            await bot.send_message(r["user_id"], f"❌ <b>#{r['order_id']}</b> numaralı sipariş için iade talebin reddedildi.")
        except Exception: pass

# ---------------- hata bildirimi ----------------

_CLONE_TEMPLATE = '"""\nTELEGRAM SMM BOT - TEK DOSYA\n=============================\nKURULUM:\n 1) Aşağıdaki BOT_TOKEN ve ADMIN_IDS satırlarını doldur.\n      - Token: Telegram\'da @BotFather -> /newbot\n      - ID:    Telegram\'da @userinfobot -> /start\n 2) Python 3.10+ kurulu olmalı. Bu dosyaya çift tıkla (veya: python bot.py).\n    Gerekli kütüphaneler ilk açılışta OTOMATİK kurulur.\n 3) Botta /admin yaz -> Ayarlar -> API URL / API Key gir -> Servisleri Çek.\n 4) Zorunlu kanal için: Admin -> Kanallar (botu kanala yönetici yap).\nVeriler bot.db dosyasında tutulur (yedek için kopyala).\n"""\n\n# ============ AYARLAR (SADECE BURAYI DOLDUR) ============\nBOT_TOKEN = "9104393171:AAGTzd8cDaHO1yCgc3ITEbAOR3wYJ_9CXLA"\nADMIN_IDS = [9023491465]          # birden fazla: [111, 222]\nAI_API_KEY = ""                   # İsteğe bağlı yapay zeka API anahtarı (Admin -> Ayarlar\'dan da girilebilir)\n# ========================================================\n\nimport sys, subprocess, importlib\n\ndef _ensure(pkgs):\n    for mod, pip_name in pkgs:\n        try:\n            importlib.import_module(mod)\n        except ImportError:\n            print(f"{pip_name} kuruluyor...")\n            subprocess.check_call([sys.executable, "-m", "pip", "install", pip_name])\n\n_ensure([("aiogram", "aiogram>=3.7,<4"), ("aiosqlite", "aiosqlite"), ("aiohttp", "aiohttp")])\ntry:\n    _ensure([("PIL", "Pillow")])   # dekont görseli için (kurulamazsa dekont yazı olarak gider)\nexcept Exception:\n    print("Pillow kurulamadı: dekont görsel yerine yazı olarak gönderilecek.")\n\nimport asyncio, os, random, time, logging, html, traceback, io\nfrom datetime import datetime, timezone, timedelta\nimport aiosqlite, aiohttp\nfrom aiogram import Bot, Dispatcher, F, Router, BaseMiddleware\nfrom aiogram.filters import CommandStart, Command, CommandObject\nfrom aiogram.fsm.context import FSMContext\nfrom aiogram.fsm.state import State, StatesGroup\nfrom aiogram.fsm.storage.memory import MemoryStorage\nfrom aiogram.types import (Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,\n                           LabeledPrice, PreCheckoutQuery, ErrorEvent, BufferedInputFile)\nfrom aiogram.client.default import DefaultBotProperties\nfrom aiogram.enums import ParseMode\n\nlogging.basicConfig(level=logging.INFO)\nlog = logging.getLogger("smm")\n\nTOKEN = BOT_TOKEN\nADMINS = set(ADMIN_IDS)\nDB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")\nPER = 8\nTZ_HOURS = 3         # saat dilimi (Türkiye = 3)\nCAP = {}\nbot = Bot(TOKEN if ":" in TOKEN else "0:placeholder", default=DefaultBotProperties(parse_mode=ParseMode.HTML))\n\nDEFAULTS = {\n    "api_url": "", "api_key": "", "markup": "30", "usd_rate": "1",\n    "min_deposit": "10", "bonus": "0", "currency": "₺", "maintenance": "0",\n    "pay_info": "Ödeme bilgilerini admin panelden ayarlayın.",\n    "stars_rate": "1.5",\n    "founder": "",\n}\nLABELS = {\n    "api_url": "API URL", "api_key": "API Key", "markup": "Kâr marjı %", "usd_rate": "Kur çarpanı",\n    "min_deposit": "Min. yükleme", "bonus": "Yükleme bonusu %",\n    "pay_info": "Ödeme bilgisi", "currency": "Para birimi simgesi",\n    "stars_rate": "1 ⭐ kaç bakiye",\n    "founder": "Kurucu kullanıcı adı (@...)",\n}\nNUMERIC = {"markup", "usd_rate", "min_deposit", "bonus", "stars_rate"}\n\nSHORT = {"api_url": "🔗 API URL", "api_key": "🔑 API Key", "markup": "📈 Kâr %", "usd_rate": "💱 Kur",\n         "currency": "💲 Simge", "stars_rate": "⭐ Yıldız kuru",\n         "bonus": "🎁 Bonus %", "min_deposit": "📉 Min yükleme",\n         "founder": "👑 Kurucu", "pay_info": "🏦 Ödeme bilgisi"}\nSECTIONS = [\n    ("🔌 Sağlayıcı API", ["api_url", "api_key"]),\n    ("💹 Fiyatlandırma", ["markup", "usd_rate", "currency"]),\n    ("⭐ Yıldız / Bakiye", ["founder", "stars_rate", "bonus"]),\n]\n\n\n# ---------------- DB ----------------\nasync def q(sql, args=(), one=False, all=False, rc=False):\n    async with aiosqlite.connect(DB) as db:\n        db.row_factory = aiosqlite.Row\n        cur = await db.execute(sql, args)\n        await db.commit()\n        if one: return await cur.fetchone()\n        if all: return await cur.fetchall()\n        return cur.rowcount if rc else cur.lastrowid\n\nasync def init_db():\n    stm = [\n        "create table if not exists users(id integer primary key, username text, name text, balance real default 0, spent real default 0, verified integer default 0, banned integer default 0, ref_by integer, joined integer)",\n        "create table if not exists services(id integer primary key, name text, category text, rate real, min integer, max integer, active integer default 1)",\n        "create table if not exists orders(id integer primary key autoincrement, user_id integer, service_id integer, provider_order integer, link text, qty integer, price real, status text, created integer)",\n        "create table if not exists payments(id integer primary key autoincrement, user_id integer, amount real, file_id text, status text, created integer)",\n        "create table if not exists channels(id integer primary key autoincrement, chat text, url text)",\n        "create table if not exists promos(code text primary key, amount real, uses_left integer)",\n        "create table if not exists promo_used(code text, user_id integer)",\n        "create table if not exists settings(k text primary key, v text)",\n        "create table if not exists donations(id integer primary key autoincrement, user_id integer, stars integer, charge text, created integer)",\n        "create table if not exists refunds(id integer primary key autoincrement, user_id integer, order_id integer, amount real, reason text, status text default \'pending\', created integer)",\n        "create table if not exists bugs(id integer primary key autoincrement, user_id integer, detail text, status text default \'open\', created integer)",\n    ]\n    for s in stm: await q(s)\n    for col in ("ref text", "method text", "stars integer"):\n        try: await q(f"alter table payments add column {col}")\n        except Exception: pass\n    for k, v in DEFAULTS.items():\n        await q("insert or ignore into settings(k,v) values(?,?)", (k, v))\n\n\nasync def gets(k):\n    r = await q("select v from settings where k=?", (k,), one=True)\n    return r["v"] if r else ""\nasync def sets(k, v):\n    await q("insert into settings(k,v) values(?,?) on conflict(k) do update set v=excluded.v", (k, str(v)))\nasync def getf(k):\n    try: return float(await gets(k))\n    except Exception: return 0.0\n\nasync def calc(rate, qty):\n    return round(rate / 1000 * qty * await getf("usd_rate") * (1 + await getf("markup") / 100), 4)\n\nasync def api(**params):\n    url, key = await gets("api_url"), await gets("api_key")\n    async with aiohttp.ClientSession() as s:\n        async with s.post(url, data={"key": key, **params}, timeout=aiohttp.ClientTimeout(total=30)) as r:\n            return await r.json(content_type=None)\n\n\n# ---------------- helpers ----------------\ndef kb(rows): return InlineKeyboardMarkup(inline_keyboard=rows)\ndef style_for(t, d):\n    """Buton rengi: success=yeşil, danger=kırmızı, primary=mavi, None=gri"""\n    if t.startswith("❌") or d.startswith(("pay:no", "chd:", "rf:no", "bg:close", "aiclear")) or (d.startswith("ub:") and d.endswith(":1")):\n        return "danger"\n    if d in ("menu", "adm") or t.startswith(("⬅️", "➡️", "🏠")): return None\n    if d in ("dons", "ai", "refund", "bug"): return "primary"\n    if d == "don" or d.startswith(("ook", "pay:ok", "bcok", "buy:", "dep", "cha", "sync", "ub:", "ipaid", "rf:ok")):\n        return "success"\n    return "primary"\n\ndef btn(t, d):\n    st = style_for(t, d)\n    try:\n        return InlineKeyboardButton(text=t, callback_data=d, **({"style": st} if st else {}))\n    except Exception:\n        return InlineKeyboardButton(text=t, callback_data=d)\n\ndef st_emoji(st):\n    return {"Completed": "✅", "Pending": "⏳", "In progress": "🔄", "Processing": "🔄", "Partial": "🟡",\n            "Canceled": "❌", "Cancelled": "❌", "Refunded": "💸", "Fail": "❌", "Failed": "❌",\n            "Error": "⚠️"}.get(st, "📦")\nHOME = [btn("🏠 Ana Menü", "menu")]\nesc = html.escape\n\nasync def show(ev, text, markup=None):\n    if isinstance(ev, CallbackQuery):\n        try:\n            await ev.message.edit_text(text, reply_markup=markup)\n        except Exception:\n            await ev.message.answer(text, reply_markup=markup)\n        try: await ev.answer()\n        except Exception: pass\n    else:\n        await ev.answer(text, reply_markup=markup)\n\nasync def say(ev, text):\n    if isinstance(ev, CallbackQuery): await ev.answer(text, show_alert=True)\n    else: await ev.answer(text)\n\nasync def menu(ev, uid):\n    u = await q("select balance from users where id=?", (uid,), one=True)\n    bal = u["balance"] if u else 0\n    head = (f"👋 Hoş geldin! Bir seçenek seç:\\n\\n━━━━━━━━━━━━━━\\n👤 <b>{esc(ev.from_user.full_name)}</b>\\n"\n            f"💰 Bakiye: <b>{bal:.2f}{await gets(\'currency\')}</b>\\n━━━━━━━━━━━━━━")\n    rows = [[btn("🛒 Sipariş Ver", "cats:0"), btn("💰 Bakiye Yükle", "dep")],\n            [btn("📦 Siparişlerim", "myord"), btn("👤 Hesabım", "acc")],\n            [btn("🏆 İlk 10", "utop10"), btn("🆘 Destek", "sup")]]\n    if uid in ADMINS: rows.append([btn("🛠 Admin Panel", "adm")])\n    await show(ev, head, kb(rows))\n\nasync def not_joined(uid):\n    miss = []\n    for c in await q("select * from channels", all=True):\n        chat = int(c["chat"]) if c["chat"].lstrip("-").isdigit() else c["chat"]\n        try:\n            m = await bot.get_chat_member(chat, uid)\n            if m.status in ("left", "kicked"): miss.append(c)\n        except Exception:\n            pass  # bot kanalda admin değilse atla\n    return miss\n\nasync def show_join(ev, miss):\n    rows = [[InlineKeyboardButton(text=f"📢 Kanal {i+1}", url=c["url"])] for i, c in enumerate(miss)]\n    rows.append([btn("✅ Kontrol Et", "chk")])\n    await show(ev, "⚠️ Botu kullanmak için aşağıdaki kanallara katılmalısın:", kb(rows))\n\nasync def entry(ev, uid):\n    miss = await not_joined(uid)\n    if miss: await show_join(ev, miss)\n    else: await menu(ev, uid)\n\nasync def send_captcha(ev, uid):\n    a, b = random.randint(2, 15), random.randint(2, 15)\n    op = random.choice(["+", "-", "×"])\n    if op == "-" and a < b: a, b = b, a\n    ans = a + b if op == "+" else a - b if op == "-" else a * b\n    opts = {ans}\n    while len(opts) < 4: opts.add(max(0, ans + random.randint(-10, 10)))\n    opts = random.sample(list(opts), 4)\n    CAP[uid] = ans\n    rows = [[btn(str(opts[0]), f"cap:{opts[0]}"), btn(str(opts[1]), f"cap:{opts[1]}")],\n            [btn(str(opts[2]), f"cap:{opts[2]}"), btn(str(opts[3]), f"cap:{opts[3]}")]]\n    await show(ev, f"🤖🔐 <b>ROBOT DOĞRULAMASI</b>\\n━━━━━━━━━━━━━━\\n🧮 İşlemin sonucu nedir?\\n\\n<b>{a} {op} {b} = ?</b>", kb(rows))\n\n# ---------------- gate ----------------\nclass Gate(BaseMiddleware):\n    async def __call__(self, handler, event, data):\n        u = event.from_user\n        if u.id in ADMINS: return await handler(event, data)\n        if isinstance(event, Message) and (event.text or "").startswith("/start"):\n            return await handler(event, data)\n        if isinstance(event, CallbackQuery) and (event.data == "chk" or event.data.startswith("cap:")):\n            return await handler(event, data)\n        row = await q("select * from users where id=?", (u.id,), one=True)\n        if not row: return await say(event, "Başlamak için /start yaz.")\n        if row["banned"]:\n            if isinstance(event, CallbackQuery) and event.data.startswith("dep"):\n                try: await event.answer()\n                except Exception: pass\n                return await send_receipt(u.id, "—", "ban")\n            return await say(event, "🚫 Hesabınız yasaklandı.")\n        if await gets("maintenance") == "1": return await say(event, "🛠 Bot bakımda, daha sonra tekrar deneyin.")\n        if not row["verified"]: return await send_captcha(event, u.id)\n        miss = await not_joined(u.id)\n        if miss: return await show_join(event, miss)\n        return await handler(event, data)\n\n# ---------------- states ----------------\nclass Ord(StatesGroup): link = State(); qty = State()\nclass Dep(StatesGroup): gift = State(); proof = State()\nclass Promo(StatesGroup): code = State()\nclass Don(StatesGroup): amount = State()\nclass Sup(StatesGroup): msg = State()\nclass Adm(StatesGroup):\n    setval = State(); uid = State(); bal = State(); bc = State(); chan = State(); promo = State(); reply = State()\n\nadmin = Router()\nadmin.message.filter(F.from_user.id.in_(ADMINS))\nadmin.callback_query.filter(F.from_user.id.in_(ADMINS))\nuser = Router()\nuser.message.middleware(Gate())\nuser.callback_query.middleware(Gate())\n\n# ---------------- user: start / captcha / menu ----------------\n@user.message(CommandStart())\nasync def start(m: Message, command: CommandObject, state: FSMContext):\n    await state.clear()\n    u = m.from_user\n    row = await q("select * from users where id=?", (u.id,), one=True)\n    if row and row["banned"]: return await m.answer("🚫 Hesabınız yasaklandı.")\n    if await gets("maintenance") == "1" and u.id not in ADMINS:\n        return await m.answer("🛠 Bot bakımda, daha sonra tekrar deneyin.")\n    if not row:\n        ref = None\n        a = command.args or ""\n        if a.startswith("ref_") and a[4:].isdigit() and int(a[4:]) != u.id:\n            if await q("select 1 from users where id=?", (int(a[4:]),), one=True): ref = int(a[4:])\n        await q("insert into users(id,username,name,ref_by,joined) values(?,?,?,?,?)",\n                (u.id, u.username, u.full_name, ref, int(time.time())))\n        row = await q("select * from users where id=?", (u.id,), one=True)\n    if not row["verified"] and u.id not in ADMINS: return await send_captcha(m, u.id)\n    await entry(m, u.id)\n\n@user.callback_query(F.data.startswith("cap:"))\nasync def cap(c: CallbackQuery):\n    uid = c.from_user.id\n    if CAP.get(uid) is None: return await send_captcha(c, uid)\n    if int(c.data[4:]) == CAP[uid]:\n        CAP.pop(uid)\n        await q("update users set verified=1 where id=?", (uid,))\n        await entry(c, uid)\n    else:\n        await c.answer("❌ Yanlış cevap, tekrar dene.", show_alert=True)\n        await send_captcha(c, uid)\n\n@user.callback_query(F.data == "chk")\nasync def chk(c: CallbackQuery):\n    miss = await not_joined(c.from_user.id)\n    if miss: return await c.answer("Henüz tüm kanallara katılmadın.", show_alert=True)\n    await menu(c, c.from_user.id)\n\n@user.callback_query(F.data == "menu")\nasync def menu_cb(c: CallbackQuery, state: FSMContext):\n    await state.clear()\n    await menu(c, c.from_user.id)\n\n# ---------------- user: order ----------------\nasync def categories():\n    return [r["category"] for r in await q("select distinct category from services where active=1 order by category", all=True)]\n\n@user.callback_query(F.data.startswith("cats:"))\nasync def cats(c: CallbackQuery):\n    page = int(c.data.split(":")[1])\n    cs = await categories()\n    if not cs: return await show(c, "Şu an aktif servis yok.", kb([HOME]))\n    chunk = cs[page * PER:(page + 1) * PER]\n    rows = [[btn("📂 " + n[:38], f"cat:{page*PER+i}:0")] for i, n in enumerate(chunk)]\n    nav = []\n    if page > 0: nav.append(btn("⬅️", f"cats:{page-1}"))\n    if (page + 1) * PER < len(cs): nav.append(btn("➡️", f"cats:{page+1}"))\n    if nav: rows.append(nav)\n    rows.append(HOME)\n    await show(c, "🛒 <b>SİPARİŞ VER</b>\\n━━━━━━━━━━━━━━\\n📂 Bir kategori seç 👇", kb(rows))\n\n@user.callback_query(F.data.startswith("cat:"))\nasync def cat(c: CallbackQuery):\n    _, i, p = c.data.split(":"); i, p = int(i), int(p)\n    cs = await categories()\n    if i >= len(cs): return await show(c, "Kategori bulunamadı.", kb([[btn("⬅️", "cats:0")]]))\n    ss = await q("select * from services where category=? and active=1 order by id", (cs[i],), all=True)\n    chunk = ss[p * PER:(p + 1) * PER]\n    mk = 1 + await getf("markup") / 100; kur = await getf("usd_rate"); cur = await gets("currency")\n    rows = [[btn(f"🔥 {s[\'name\'][:30]} • {s[\'rate\']*kur*mk:.2f}{cur}/1K", f"svc:{s[\'id\']}")] for s in chunk]\n    nav = []\n    if p > 0: nav.append(btn("⬅️", f"cat:{i}:{p-1}"))\n    if (p + 1) * PER < len(ss): nav.append(btn("➡️", f"cat:{i}:{p+1}"))\n    if nav: rows.append(nav)\n    rows.append([btn("⬅️ Kategoriler", "cats:0")])\n    await show(c, f"📂 <b>{esc(cs[i])}</b>\\n━━━━━━━━━━━━━━\\n🔥 Bir servis seç 👇", kb(rows))\n\n@user.callback_query(F.data.startswith("svc:"))\nasync def svc(c: CallbackQuery):\n    s = await q("select * from services where id=?", (int(c.data[4:]),), one=True)\n    if not s: return await show(c, "Servis bulunamadı.", kb([HOME]))\n    p = await calc(s["rate"], 1000); cur = await gets("currency")\n    t = (f"🛍 <b>{esc(s[\'name\'])}</b>\\n━━━━━━━━━━━━━━\\n💵 1000 adet: <b>{p:.2f}{cur}</b>\\n"\n         f"📉 Min: <b>{s[\'min\']}</b>   📈 Max: <b>{s[\'max\']}</b>\\n━━━━━━━━━━━━━━")\n    await show(c, t, kb([[btn("🛒 Sipariş Ver", f"buy:{s[\'id\']}")], [btn("⬅️ Kategoriler", "cats:0")]]))\n\n@user.callback_query(F.data.startswith("buy:"))\nasync def buy(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Ord.link)\n    await state.update_data(sid=int(c.data[4:]))\n    await show(c, "🔗 Linki gönder:", kb([[btn("❌ İptal", "menu")]]))\n\n@user.message(Ord.link)\nasync def o_link(m: Message, state: FSMContext):\n    link = (m.text or "").strip()\n    if not link.startswith("http"): return await m.answer("⚠️ Geçerli bir link gönder (http ile başlamalı).")\n    d = await state.get_data()\n    s = await q("select * from services where id=?", (d["sid"],), one=True)\n    await state.update_data(link=link)\n    await state.set_state(Ord.qty)\n    await m.answer(f"🔢 Miktar gönder ({s[\'min\']} - {s[\'max\']}):", reply_markup=kb([[btn("❌ İptal", "menu")]]))\n\n@user.message(Ord.qty)\nasync def o_qty(m: Message, state: FSMContext):\n    d = await state.get_data()\n    s = await q("select * from services where id=?", (d["sid"],), one=True)\n    t = (m.text or "").strip()\n    if not t.isdigit() or not (s["min"] <= int(t) <= s["max"]):\n        return await m.answer(f"⚠️ {s[\'min\']} ile {s[\'max\']} arasında bir sayı gönder.")\n    qty = int(t); price = await calc(s["rate"], qty); cur = await gets("currency")\n    await state.update_data(qty=qty, price=price)\n    await m.answer(f"🧾 <b>Sipariş özeti</b>\\n\\n🛍 {esc(s[\'name\'])}\\n🔗 {esc(d[\'link\'])}\\n🔢 {qty}\\n💵 <b>{price:.2f}{cur}</b>",\n                   reply_markup=kb([[btn("✅ Onayla", "ook"), btn("❌ İptal", "menu")]]))\n\n@user.callback_query(F.data == "ook")\nasync def o_ok(c: CallbackQuery, state: FSMContext):\n    d = await state.get_data(); await state.clear()\n    if not d or "qty" not in d: return await menu(c, c.from_user.id)\n    uid = c.from_user.id\n    s = await q("select * from services where id=?", (d["sid"],), one=True)\n    price = await calc(s["rate"], d["qty"])\n    ok = await q("update users set balance=balance-?, spent=spent+? where id=? and balance>=?",\n                 (price, price, uid, price), rc=True)\n    if not ok: return await show(c, "❌ Yetersiz bakiye.", kb([[btn("💰 Bakiye Yükle", "dep")], HOME]))\n    oid = await q("insert into orders(user_id,service_id,link,qty,price,status,created) values(?,?,?,?,?,?,?)",\n                  (uid, s["id"], d["link"], d["qty"], price, "Pending", int(time.time())))\n    try:\n        r = await api(action="add", service=s["id"], link=d["link"], quantity=d["qty"])\n        if isinstance(r, dict) and "order" in r:\n            await q("update orders set provider_order=? where id=?", (int(r["order"]), oid))\n            return await show(c, f"✅ Sipariş alındı! No: <b>#{oid}</b>", kb([[btn("📦 Siparişlerim", "myord")], HOME]))\n        err = r.get("error") if isinstance(r, dict) else "bilinmeyen hata"\n    except Exception as e:\n        err = str(e)\n    await q("update users set balance=balance+?, spent=spent-? where id=?", (price, price, uid))\n    await q("update orders set status=\'Error\' where id=?", (oid,))\n    log.warning("order error: %s", err)\n    await show(c, "❌ Sipariş verilemedi, bakiyen iade edildi. Daha sonra tekrar dene.", kb([HOME]))\n\n@user.callback_query(F.data == "myord")\nasync def myord(c: CallbackQuery):\n    rows = await q("select o.id,o.qty,o.status,s.name from orders o left join services s on s.id=o.service_id where o.user_id=? order by o.id desc limit 10",\n                   (c.from_user.id,), all=True)\n    if not rows: return await show(c, "Henüz siparişin yok.", kb([HOME]))\n    t = "📦 <b>SON SİPARİŞLERİN</b>\\n━━━━━━━━━━━━━━\\n" + "\\n".join(\n        f"{st_emoji(r[\'status\'])} <b>#{r[\'id\']}</b> • {esc((r[\'name\'] or \'\')[:28])}\\n      🔢 {r[\'qty\']} • <b>{r[\'status\']}</b>" for r in rows)\n    await show(c, t, kb([HOME]))\n\n# ---------------- user: account / ref / promo / ai / refund / bug / support ----------------\n@user.callback_query(F.data == "acc")\nasync def acc(c: CallbackQuery):\n    u = await q("select * from users where id=?", (c.from_user.id,), one=True)\n    n = (await q("select count(*) from orders where user_id=?", (u["id"],), one=True))[0]\n    cur = await gets("currency")\n    await show(c, f"👤 <b>HESABIM</b>\\n━━━━━━━━━━━━━━\\n🆔 <code>{u[\'id\']}</code>\\n💰 Bakiye: <b>{u[\'balance\']:.2f}{cur}</b>\\n"\n                  f"🧾 Harcanan: <b>{u[\'spent\']:.2f}{cur}</b>\\n📦 Sipariş: <b>{n}</b>\\n━━━━━━━━━━━━━━", kb([HOME]))\n\n\n\n\n\n\n@user.callback_query(F.data == "sup")\nasync def sup(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Sup.msg)\n    await show(c, "🆘 Mesajını yaz, yetkililere iletilecek:", kb([[btn("❌ İptal", "menu")]]))\n\n@user.message(Sup.msg)\nasync def sup_msg(m: Message, state: FSMContext):\n    await state.clear()\n    for a in ADMINS:\n        try:\n            await bot.send_message(a, f"🆘 <b>Destek</b> • {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\\n\\n{esc(m.text or \'[metin değil]\')}",\n                                   reply_markup=kb([[btn("✉️ Cevapla", f"rep:{m.from_user.id}")]]))\n        except Exception: pass\n    await m.answer("✅ Mesajın iletildi.", reply_markup=kb([HOME]))\n\n# ---------------- user: deposit ----------------\n@user.callback_query(F.data == "dep")\nasync def dep(c: CallbackQuery, state: FSMContext):\n    await state.clear()\n    rows = []\n    rate = await getf("stars_rate"); cur = await gets("currency")\n    t = "💰 <b>BAKİYE YÜKLE</b>\\n━━━━━━━━━━━━━━\\n"\n    if (await gets("founder")).strip():\n        rows.append([btn("⭐ Yıldız ile Yükle (kuruculara gönder)", "depgift")])\n        t += f"⭐ Yıldız: 1 ⭐ = <b>{rate:g}{cur}</b> bakiye\\n"\n    if not rows: t += "⚠️ Şu an aktif bir yükleme yöntemi yok, destekle iletişime geç.\\n"\n    rows.append(HOME)\n    await show(c, t + "━━━━━━━━━━━━━━", kb(rows))\n\n@user.callback_query(F.data == "depgift")\nasync def depgift(c: CallbackQuery, state: FSMContext):\n    await state.clear()\n    fo = (await gets("founder")).strip().lstrip("@")\n    if not fo:\n        return await show(c, "⚠️ Yıldız ile yükleme şu an ayarlanmamış. Destek ile iletişime geçebilirsin.", kb([HOME]))\n    rate = await getf("stars_rate"); cur = await gets("currency")\n    t = (f"⭐ <b>YILDIZ İLE YÜKLE</b>\\n━━━━━━━━━━━━━━\\n💱 1 ⭐ = <b>{rate:g}{cur}</b> bakiye\\n\\n"\n         f"1️⃣ Aşağıdaki butondan <b>@{esc(fo)}</b> profiline git\\n2️⃣ İstediğin kadar ⭐ gönder\\n"\n         "3️⃣ Geri dön, <b>Gönderdim</b> butonuna bas ve kaç ⭐ gönderdiğini yaz\\n\\n"\n         "✅ Kurucu onaylayınca bakiyen yüklenir.\\n━━━━━━━━━━━━━━")\n    await show(c, t, kb([[InlineKeyboardButton(text=f"👤 @{fo} profiline git", url=f"https://t.me/{fo}")],\n                         [btn("✅ Gönderdim", "giftsent")], HOME]))\n\n@user.callback_query(F.data == "giftsent")\nasync def giftsent(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Dep.gift)\n    await c.answer()\n    await c.message.answer("✍️ Kaç ⭐ gönderdin? Sayıyı yaz:", reply_markup=kb([[btn("❌ İptal", "menu")]]))\n\nasync def new_ref():\n    while True:\n        ref = "REF" + "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=6))\n        if not await q("select 1 from payments where ref=?", (ref,), one=True): return ref\n\n@user.message(Dep.gift)\nasync def dep_gift(m: Message, state: FSMContext):\n    t = (m.text or "").strip().replace(".", "").replace(",", "")\n    if not t.isdigit() or int(t) < 1: return await m.answer("⚠️ Geçerli bir sayı gönder (örn: 50).")\n    n = int(t); await state.clear()\n    rate = await getf("stars_rate"); cur = await gets("currency"); ref = await new_ref()\n    amount = round(n * rate, 2)\n    pid = await q("insert into payments(user_id,amount,status,created,ref,method,stars) values(?,?,?,?,?,?,?)",\n                  (m.from_user.id, amount, "pending", int(time.time()), ref, "star", n))\n    await m.answer(f"⭐ <b>YILDIZ BİLDİRİMİ ALINDI</b>\\n━━━━━━━━━━━━━━\\n⭐ {n} yıldız → <b>{amount:g}{cur}</b>\\n"\n                   f"🔖 Referans: <code>{ref}</code>\\n━━━━━━━━━━━━━━\\n"\n                   "Kurucu yıldızı gördüğünde bakiyen yüklenir ⏳\\n"\n                   "İstersen gönderdiğine dair ekran görüntüsü de ekleyebilirsin 👇",\n                   reply_markup=kb([[btn("📸 Ekran Görüntüsü Gönder", f"iproof:{pid}")], [btn("❌ İptal", f"icancel:{pid}")]]))\n    await notify_payment(pid)\n\nPAID_PING = set()\n\nasync def own_pending(uid, pid):\n    return await q("select * from payments where id=? and user_id=? and status=\'pending\'", (pid, uid), one=True)\n\n@user.callback_query(F.data.startswith("ipaid:"))\nasync def ipaid(c: CallbackQuery):\n    pid = int(c.data[6:]); p = await own_pending(c.from_user.id, pid)\n    if not p: return await c.answer("Bu işlem artık geçerli değil.", show_alert=True)\n    if pid in PAID_PING: return await c.answer("Zaten bildirildi, kontrol ediliyor ⏳", show_alert=True)\n    PAID_PING.add(pid)\n    await c.answer("Bildirildi ✅")\n    await notify_payment(pid, "💬 Kullanıcı <b>ödemeyi yaptığını</b> bildirdi.")\n    await send_receipt(c.from_user.id, pay_text(p, await gets(\'currency\')), "wait",\n                       note=f"📨 Ödemen kontrol ediliyor.\\n🔖 Referans: <code>{p[\'ref\']}</code>", markup=kb([HOME]))\n\n@user.callback_query(F.data.startswith("iproof:"))\nasync def iproof(c: CallbackQuery, state: FSMContext):\n    pid = int(c.data[7:])\n    if not await own_pending(c.from_user.id, pid): return await c.answer("Bu işlem artık geçerli değil.", show_alert=True)\n    await state.set_state(Dep.proof); await state.update_data(pid=pid)\n    await c.answer()\n    await c.message.answer("📸 Dekont ekran görüntüsünü <b>fotoğraf</b> olarak gönder:", reply_markup=kb([[btn("❌ İptal", "menu")]]))\n\n@user.callback_query(F.data.startswith("icancel:"))\nasync def icancel(c: CallbackQuery, state: FSMContext):\n    await q("update payments set status=\'cancel\' where id=? and user_id=? and status=\'pending\'", (int(c.data[8:]), c.from_user.id))\n    await state.clear()\n    await menu(c, c.from_user.id)\n\n@user.message(Dep.proof)\nasync def dep_proof(m: Message, state: FSMContext):\n    if not m.photo: return await m.answer("⚠️ Lütfen dekontu fotoğraf olarak gönder.")\n    d = await state.get_data(); await state.clear()\n    p = await own_pending(m.from_user.id, d.get("pid"))\n    if not p: return await m.answer("Bu işlem artık geçerli değil.", reply_markup=kb([HOME]))\n    await q("update payments set file_id=? where id=?", (m.photo[-1].file_id, p["id"]))\n    await notify_payment(p["id"], "📸 Kullanıcı <b>dekont gönderdi</b>.")\n    await send_receipt(m.from_user.id, pay_text(p, await gets(\'currency\')), "wait",\n                       note=f"📨 Dekontun iletildi, onay bekleniyor.\\n🔖 Referans: <code>{p[\'ref\']}</code>", markup=kb([HOME]))\n\nSTATUS = {"done": ("✅", "TAMAMLANDI"), "wait": ("🔄", "DEVAM EDİYOR"),\n          "cancel": ("❌", "İPTAL EDİLDİ"), "ban": ("🚫", "YASAKLANDI")}\n\ndef make_receipt(uname, amount, when, status):\n    """Dekont görselini üretir (PNG bayt). Pillow yoksa None döner."""\n    try:\n        from PIL import Image, ImageDraw, ImageFont\n        def font(size, bold=False):\n            names = (["DejaVuSans-Bold.ttf", "/system/fonts/Roboto-Bold.ttf", "/system/fonts/DroidSans-Bold.ttf",\n                      "arialbd.ttf", "LiberationSans-Bold.ttf"] if bold else\n                     ["DejaVuSans.ttf", "/system/fonts/Roboto-Regular.ttf", "/system/fonts/DroidSans.ttf",\n                      "arial.ttf", "LiberationSans-Regular.ttf"])\n            for n in names:\n                try: return ImageFont.truetype(n, size), True\n                except Exception: pass\n            try: return ImageFont.load_default(size), False\n            except Exception: return ImageFont.load_default(), False\n        f_title, ok = font(54, True); f_sub, _ = font(24); f_lab, _ = font(24); f_val, _ = font(38, True); f_st, _ = font(44, True)\n        fix = (lambda t: t) if ok else (lambda t: t.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")))\n        uname = "".join(ch for ch in uname if ord(ch) < 0x250) or "Kullanici"\n        amount = amount.replace("⭐", "Yıldız")\n        col = {"done": (34, 170, 90), "wait": (240, 150, 20), "cancel": (220, 50, 50), "ban": (150, 20, 20)}[status]\n        W, H = 720, 700\n        img = Image.new("RGB", (W, H), (24, 28, 40)); d = ImageDraw.Draw(img)\n        d.rounded_rectangle((30, 30, W - 30, H - 30), 30, fill=(255, 255, 255))\n        d.rounded_rectangle((30, 30, W - 30, 160), 30, fill=col); d.rectangle((30, 100, W - 30, 160), fill=col)\n        d.text((70, 48), fix("DEKONT"), font=f_title, fill=(255, 255, 255))\n        d.text((72, 112), fix("Bakiye Yükleme Makbuzu"), font=f_sub, fill=(255, 255, 255))\n        y = 195\n        for lab, val in [("Kullanıcı adı", uname), ("Tutar", amount), ("Yükleme zamanı (saat:dk:sn)", when)]:\n            d.text((70, y), fix(lab), font=f_lab, fill=(120, 125, 140))\n            d.text((70, y + 32), fix(val), font=f_val, fill=(25, 30, 45))\n            d.line((70, y + 92, W - 70, y + 92), fill=(225, 228, 235), width=2)\n            y += 110\n        d.rounded_rectangle((70, H - 150, W - 70, H - 70), 40, fill=col)\n        txt = fix("DURUM: " + STATUS[status][1])\n        for size in (44, 40, 36, 32, 28):\n            f_st, _ = font(size, True); bb = d.textbbox((0, 0), txt, font=f_st)\n            if bb[2] - bb[0] <= W - 170: break\n        d.text(((W - (bb[2] - bb[0])) / 2, H - 110 - (bb[3] - bb[1]) / 2 - bb[1] + 0), txt, font=f_st, fill=(255, 255, 255))\n        buf = io.BytesIO(); img.save(buf, "PNG"); return buf.getvalue()\n    except Exception as e:\n        log.warning("dekont görseli üretilemedi: %s", e)\n        return None\n\nasync def send_receipt(uid, amount, status, note="", markup=None, channel=False):\n    """Kullanıcıya (ve istenirse kanıt kanalına) dekont gönderir."""\n    try:\n        u = await q("select username,name from users where id=?", (uid,), one=True)\n        uname = f"@{u[\'username\']}" if u and u["username"] else (u["name"] if u and u["name"] else f"ID {uid}")\n        when = (datetime.now(timezone.utc) + timedelta(hours=TZ_HOURS)).strftime("%d.%m.%Y  %H:%M:%S")\n        em, lab = STATUS[status]\n        cap = (f"🧾 <b>DEKONT</b>\\n━━━━━━━━━━━━━━\\n👤 Kullanıcı: <b>{esc(uname)}</b>\\n💵 Tutar: <b>{esc(amount)}</b>\\n"\n               f"🕒 Yükleme zamanı: <b>{when}</b>\\n━━━━━━━━━━━━━━\\n{em} Durum: <b>{lab}</b>")\n        img = await asyncio.to_thread(make_receipt, uname, amount, when, status)\n        async def out(chat, caption, mk=None):\n            if img: await bot.send_photo(chat, BufferedInputFile(img, "dekont.png"), caption=caption, reply_markup=mk)\n            else: await bot.send_message(chat, caption, reply_markup=mk)\n        try: await out(uid, cap + (f"\\n\\n{note}" if note else ""), markup)\n        except Exception as e: log.warning("dekont kullanıcıya gitmedi: %s", e)\n\n    except Exception as e:\n        log.warning("dekont hatası: %s", e)\n\nasync def credit_deposit(uid, amount, pct=None):\n    bonus = amount * (await getf("bonus") if pct is None else pct) / 100\n    await q("update users set balance=balance+? where id=?", (amount + bonus, uid))\n\n    return bonus\n\n# Telegram Stars ödeme (Gate\'siz, ödeme asla kaybolmasın)\npay_router = Router()\n\n@pay_router.pre_checkout_query()\nasync def pre_checkout(pq: PreCheckoutQuery):\n    await pq.answer(ok=True)\n\n@pay_router.message(F.successful_payment)\nasync def paid(m: Message):\n    sp = m.successful_payment\n    if sp.currency != "XTR": return\n    cid = sp.telegram_payment_charge_id\n    if sp.invoice_payload.startswith("don:"):\n        if await q("select 1 from donations where charge=?", (cid,), one=True): return\n        await q("insert into donations(user_id,stars,charge,created) values(?,?,?,?)",\n                (m.from_user.id, sp.total_amount, cid, int(time.time())))\n        await m.answer(f"💝 {sp.total_amount} ⭐ bağışın için çok teşekkürler!", reply_markup=kb([HOME]))\n        for a in ADMINS:\n            try: await bot.send_message(a, f"💝 <b>Bağış</b>\\n👤 {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\\n{sp.total_amount} ⭐")\n            except Exception: pass\n        return\n    if await q("select 1 from payments where file_id=?", (cid,), one=True): return\n    uid, stars = m.from_user.id, sp.total_amount\n    credit = round(stars * await getf("stars_rate"), 4); cur = await gets("currency")\n    await q("insert into payments(user_id,amount,file_id,status,created) values(?,?,?,?,?)",\n            (uid, credit, cid, "ok", int(time.time())))\n    bonus = await credit_deposit(uid, credit)\n    note = f"✅ {stars} ⭐ alındı! <b>{credit:.2f}{cur}</b> bakiyen yüklendi." + (f" (+{bonus:.2f}{cur} bonus)" if bonus else "")\n    await send_receipt(uid, f"{stars} ⭐ → {credit:.2f}{cur}", "done", note=note, markup=kb([HOME]), channel=True)\n    for a in ADMINS:\n        try: await bot.send_message(a, f"⭐ <b>Yıldız ödemesi</b>\\n👤 {esc(m.from_user.full_name)} (<code>{uid}</code>)\\n{stars} ⭐ → {credit:.2f}{cur}")\n        except Exception: pass\n\ndef pay_text(p, cur):\n    return f"{p[\'stars\']} ⭐ → {p[\'amount\']:g}{cur}" if p["method"] == "star" else f"{p[\'amount\']:g}{cur}"\n\nasync def notify_payment(pid, extra=""):\n    p = await q("select * from payments where id=?", (pid,), one=True)\n    u = await q("select username,name from users where id=?", (p["user_id"],), one=True)\n    who = esc((u["name"] if u else None) or "?") + (f" (@{u[\'username\']})" if u and u["username"] else "")\n    when = (datetime.now(timezone.utc) + timedelta(hours=TZ_HOURS)).strftime("%d.%m.%Y %H:%M:%S")\n    cur = await gets("currency")\n    star = p["method"] == "star"\n    amt = f"{p[\'stars\']} ⭐ (= {p[\'amount\']:g}{cur})" if star else f"{p[\'amount\']:g}{cur}"\n    default = "⏳ Kullanıcı yıldız gönderdiğini söylüyor." if star else "⏳ Kullanıcı bu tutarı yüklemeyi deniyor."\n    ask = ("❓ <b>Size yıldız geldi mi?</b>\\n<i>(Gönderen adını ve varsa hediye mesajındaki referans kodunu kontrol edin)</i>" if star else\n           "❓ <b>Size bakiye geldi mi?</b>\\n<i>(Banka açıklamasındaki referans kodunu kontrol edin)</i>")\n    cap = (f"{\'⭐ YILDIZ\' if star else \'💳 IBAN\'} YÜKLEME #{pid}\\n━━━━━━━━━━━━━━\\n👤 {who}\\n🆔 <code>{p[\'user_id\']}</code>\\n"\n           f"💵 Tutar: <b>{amt}</b>\\n🔖 Referans: <code>{p[\'ref\'] or \'-\'}</code>\\n🕒 {when}\\n━━━━━━━━━━━━━━\\n"\n           f"{extra or default}\\n\\n{ask}")\n    cap = "<b>" + cap.split("\\n", 1)[0] + "</b>\\n" + cap.split("\\n", 1)[1]\n    mk = kb([[btn("✅ Geldi", f"pay:ok:{pid}"), btn("❌ Gelmedi", f"pay:no:{pid}")]])\n    for a in ADMINS:\n        try:\n            if p["file_id"]: await bot.send_photo(a, p["file_id"], caption=cap, reply_markup=mk)\n            else: await bot.send_message(a, cap, reply_markup=mk)\n        except Exception: pass\n\n# ---------------- background: order status ----------------\nasync def on_status(r, st, d):\n    refund = 0\n    if st in ("Canceled", "Cancelled", "Refunded", "Fail", "Failed"): refund = r["price"]\n    elif st == "Partial":\n        rem = int(float(d.get("remains") or 0))\n        refund = round(r["price"] * rem / max(r["qty"], 1), 4)\n    if refund > 0:\n        await q("update users set balance=balance+?, spent=spent-? where id=?", (refund, refund, r["user_id"]))\n    msg = f"{st_emoji(st)} <b>Sipariş #{r[\'id\']}</b> durumu: <b>{st}</b>"\n    if refund > 0: msg += f"\\n💸 İade: {refund:.2f}{await gets(\'currency\')}"\n    try: await bot.send_message(r["user_id"], msg)\n    except Exception: pass\n\nasync def status_loop():\n    while True:\n        try:\n            rows = await q("select * from orders where provider_order is not null and status in (\'Pending\',\'In progress\',\'Processing\')", all=True)\n            for i in range(0, len(rows), 50):\n                part = rows[i:i + 50]\n                res = await api(action="status", orders=",".join(str(r["provider_order"]) for r in part))\n                if not isinstance(res, dict): continue\n                for r in part:\n                    d = res.get(str(r["provider_order"]))\n                    if not isinstance(d, dict) or "status" not in d or d["status"] == r["status"]: continue\n                    await q("update orders set status=? where id=?", (d["status"], r["id"]))\n                    await on_status(r, d["status"], d)\n        except Exception as e:\n            log.warning("status loop: %s", e)\n        await asyncio.sleep(90)\n\n# ---------------- admin (dokunulmadan aynı düzen) ----------------\n@admin.message(Command("admin"))\nasync def adm_cmd(m: Message, state: FSMContext):\n    await state.clear(); await adm_panel(m)\n\n\n@user.callback_query(F.data.startswith("clone"))\n@admin.callback_query(F.data.startswith("clone"))\nasync def clone_disabled_in_clone(c: CallbackQuery):\n    await c.answer("Klon botlarda klon oluşturma kapalıdır.", show_alert=True)\n\n@admin.callback_query(F.data == "adm")\nasync def adm_cb(c: CallbackQuery, state: FSMContext):\n    await state.clear(); await adm_panel(c)\n\nasync def adm_panel(ev):\n    users = (await q("select count(*) from users", one=True))[0]\n    orders = (await q("select count(*) from orders", one=True))[0]\n    pend = (await q("select count(*) from payments where status=\'pending\'", one=True))[0]\n    api_ok = "🟢 bağlı" if await gets("api_url") and await gets("api_key") else "🔴 API girilmedi"\n    txt = (f"🛠 <b>ADMİN PANELİ</b>\\n👥 {users}  •  📦 {orders}  •  ⏳ {pend}\\n"\n           f"🔌 API: {api_ok}\\nBir işlem seç 👇")\n    await show(ev, txt, kb([\n        [btn("🔌 API Bağla", "apim"), btn("⚙️ Ayarlar", "sets")],\n        [btn("📊 İstatistik", "stats"), btn("👥 Kullanıcı", "usr")],\n        [btn("🔄 Servis Çek", "sync"), btn("🗂 Kategoriler", "acat:0")],\n        [btn("💳 Ödemeler", "pend"), btn("📢 Duyuru", "bc")],\n        [btn("📡 Kanallar", "chs"), btn("🎟 Promo Oluştur", "pro")], HOME]))\n\nBACK = [btn("⬅️ Admin", "adm")]\n\n@admin.callback_query(F.data == "stats")\nasync def stats(c: CallbackQuery):\n    day = int(time.time()) - 86400\n    g = lambda s, a=(): q(s, a, one=True)\n    users = (await g("select count(*) from users"))[0]\n    new = (await g("select count(*) from users where joined>?", (day,)))[0]\n    orders = (await g("select count(*) from orders"))[0]\n    rev = (await g("select coalesce(sum(price),0) from orders where status!=\'Error\'"))[0]\n    dep = (await g("select coalesce(sum(amount),0) from payments where status=\'ok\'"))[0]\n    pend = (await g("select count(*) from payments where status=\'pending\'"))[0]\n    don = (await g("select coalesce(sum(stars),0) from donations"))[0]\n    cur = await gets("currency")\n    await show(c, f"📊 <b>İSTATİSTİK</b>\\n━━━━━━━━━━━━━━\\n👥 Kullanıcı: {users} (24s: +{new})\\n📦 Sipariş: {orders}\\n"\n                  f"💵 Satış: {rev:.2f}{cur}\\n💳 Toplam yükleme: {dep:.2f}{cur}\\n⏳ Bekleyen ödeme: {pend}\\n💝 Toplam bağış: {don} ⭐", kb([BACK]))\n\n@admin.callback_query(F.data == "apim")\nasync def apim(c: CallbackQuery, state: FSMContext):\n    await state.clear()\n    url, key = await gets("api_url"), await gets("api_key")\n    n = (await q("select count(*) from services", one=True))[0]\n    t = ("🔌 <b>API BAĞLANTISI</b>\\n━━━━━━━━━━━━━━\\n"\n         f"🔗 Site: <code>{short(url, 40)}</code>\\n🔑 Anahtar: <code>{(key[:4] + \'••••\') if key else \'—\'}</code>\\n"\n         f"📦 Çekilmiş servis: <b>{n}</b>\\n━━━━━━━━━━━━━━\\n"\n         "ℹ️ Sağlayıcının API adresi genelde şöyledir:\\n<code>https://site.com/api/v2</code>")\n    await show(c, t, kb([[btn("🔗 Site Adresi (URL)", "set:api_url"), btn("🔑 Anahtar (Key)", "set:api_key")],\n                         [btn("🧪 Bağlantıyı Test Et", "apitest"), btn("🔄 Servisleri Çek", "sync")], BACK]))\n\n@admin.callback_query(F.data == "apitest")\nasync def apitest(c: CallbackQuery):\n    await c.answer("Test ediliyor...")\n    try:\n        r = await api(action="balance")\n        if isinstance(r, dict) and "balance" in r:\n            t = f"✅ <b>Bağlantı başarılı!</b>\\n💰 Sağlayıcı bakiyesi: <b>{r[\'balance\']} {r.get(\'currency\', \'\')}</b>"\n        else:\n            t = f"❌ Sağlayıcı hata verdi:\\n<code>{esc(str(r)[:300])}</code>\\nAnahtarı kontrol et."\n    except Exception as e:\n        t = f"❌ Bağlanılamadı:\\n<code>{esc(str(e)[:300])}</code>\\nSite adresini kontrol et."\n    await show(c, t, kb([[btn("🔌 API Menüsü", "apim")], BACK]))\n\n\ndef short(v, n=28):\n    return (esc(v[:n]) + ("…" if len(v) > n else "")) if v else "—"\n\n@admin.callback_query(F.data == "sets")\nasync def sets_menu(c: CallbackQuery):\n    g = {k: await gets(k) for k in LABELS}\n    if g["api_key"]: g["api_key"] = g["api_key"][:4] + "••••"\n    t = "⚙️ <b>AYARLAR</b>\\n━━━━━━━━━━━━━━\\n"\n    rows = []\n    for title, keys in SECTIONS:\n        t += f"\\n<b>{title}</b>\\n"\n        for k in keys:\n            t += f"  {SHORT[k]}: <code>{short(g[k])}</code>\\n"\n        btns = [btn(SHORT[k], f"set:{k}") for k in keys]\n        rows += [btns[i:i + 2] for i in range(0, len(btns), 2)]\n    mt = await gets("maintenance") == "1"\n    t += "\\n━━━━━━━━━━━━━━\\nDeğiştirmek istediğine dokun 👇"\n    rows.append([btn(f"🛠 Bakım: {\'🔴 AÇIK\' if mt else \'🟢 kapalı\'}", "tog:maintenance")])\n    rows.append(BACK)\n    await show(c, t, kb(rows))\n\n@admin.callback_query(F.data.startswith("tog:"))\nasync def tog(c: CallbackQuery):\n    k = c.data[4:]\n    if k == "maintenance":\n        await sets(k, "0" if await gets(k) == "1" else "1")\n    await sets_menu(c)\n\n@admin.callback_query(F.data.startswith("set:"))\nasync def set_ask(c: CallbackQuery, state: FSMContext):\n    k = c.data[4:]\n    await state.set_state(Adm.setval); await state.update_data(k=k)\n    back = "apim" if k in ("api_url", "api_key") else "sets"\n    await show(c, f"✏️ <b>{LABELS[k]}</b> için yeni değeri gönder:", kb([[btn("❌ İptal", back)]]))\n\n@admin.message(Adm.setval)\nasync def set_val(m: Message, state: FSMContext):\n    d = await state.get_data(); k = d["k"]; v = (m.text or "").strip()\n    if k in NUMERIC:\n        try: float(v.replace(",", "."))\n        except ValueError: return await m.answer("⚠️ Sayı gönder.")\n        v = v.replace(",", ".")\n    await sets(k, v); await state.clear()\n    if k == "api_key":\n        try: await m.delete()   # anahtarı sohbette bırakma\n        except Exception: pass\n    is_api = k in ("api_url", "api_key")\n    await m.answer("✅ Kaydedildi." + ("\\n🧪 Şimdi bağlantıyı test edebilirsin." if is_api else ""),\n                   reply_markup=kb([[btn("🔌 API Menüsü", "apim")] if is_api else [btn("⚙️ Ayarlar", "sets")], BACK]))\n\n# --- services\n@admin.callback_query(F.data == "sync")\nasync def sync(c: CallbackQuery):\n    await c.answer("Çekiliyor...")\n    try:\n        r = await api(action="services")\n        if not isinstance(r, list): raise Exception(str(r)[:200])\n        for s in r:\n            await q("insert into services(id,name,category,rate,min,max) values(?,?,?,?,?,?) "\n                    "on conflict(id) do update set name=excluded.name,category=excluded.category,rate=excluded.rate,min=excluded.min,max=excluded.max",\n                    (int(s["service"]), s["name"], s.get("category", "Diğer"), float(s["rate"]), int(s["min"]), int(s["max"])))\n        await show(c, f"✅ {len(r)} servis güncellendi.", kb([BACK]))\n    except Exception as e:\n        await show(c, f"❌ Hata: {esc(str(e))}\\n\\nAPI URL ve Key ayarlarını kontrol et.", kb([BACK]))\n\n@admin.callback_query(F.data.startswith("acat:"))\nasync def acat(c: CallbackQuery):\n    page = int(c.data[5:])\n    cs = [r for r in await q("select category, max(active) a from services group by category order by category", all=True)]\n    chunk = cs[page * PER:(page + 1) * PER]\n    rows = [[btn(f"{\'✅\' if r[\'a\'] else \'❌\'} {r[\'category\'][:36]}", f"atg:{page*PER+i}:{page}")] for i, r in enumerate(chunk)]\n    nav = []\n    if page > 0: nav.append(btn("⬅️", f"acat:{page-1}"))\n    if (page + 1) * PER < len(cs): nav.append(btn("➡️", f"acat:{page+1}"))\n    if nav: rows.append(nav)\n    rows.append(BACK)\n    await show(c, "🗂 Kategoriyi aç/kapat (dokununca değişir):", kb(rows))\n\n@admin.callback_query(F.data.startswith("atg:"))\nasync def atg(c: CallbackQuery):\n    _, i, page = c.data.split(":")\n    cs = await q("select category, max(active) a from services group by category order by category", all=True)\n    r = cs[int(i)]\n    await q("update services set active=? where category=?", (0 if r["a"] else 1, r["category"]))\n    c.data = f"acat:{page}"\n    await acat(c)\n\n# --- users\n@admin.callback_query(F.data == "usr")\nasync def usr(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Adm.uid)\n    await show(c, "👥 Kullanıcı ID\'sini gönder:", kb([BACK]))\n\nasync def user_card(uid):\n    u = await q("select * from users where id=?", (uid,), one=True)\n    if not u: return "Kullanıcı bulunamadı.", kb([BACK])\n    n = (await q("select count(*) from orders where user_id=?", (uid,), one=True))[0]\n    t = (f"👤 <b>{esc(u[\'name\'] or \'\')}</b> @{u[\'username\'] or \'-\'}\\n🆔 <code>{uid}</code>\\n💰 {u[\'balance\']:.2f}\\n"\n         f"🧾 Harcanan: {u[\'spent\']:.2f}\\n📦 Sipariş: {n}\\n🚫 Ban: {\'evet\' if u[\'banned\'] else \'hayır\'}")\n    return t, kb([[btn("✅ Banı Kaldır" if u["banned"] else "🚫 Banla", f"ub:{uid}:{0 if u[\'banned\'] else 1}"),\n                   btn("💰 Bakiye", f"ubal:{uid}")], [btn("✉️ Mesaj", f"rep:{uid}")], BACK])\n\n@admin.message(Adm.uid)\nasync def usr_id(m: Message, state: FSMContext):\n    await state.clear()\n    if not (m.text or "").strip().isdigit(): return await m.answer("⚠️ Sayısal ID gönder.", reply_markup=kb([BACK]))\n    t, k = await user_card(int(m.text)); await m.answer(t, reply_markup=k)\n\n@admin.callback_query(F.data.startswith("ub:"))\nasync def ub(c: CallbackQuery):\n    _, uid, v = c.data.split(":")\n    await q("update users set banned=? where id=?", (int(v), int(uid)))\n    t, k = await user_card(int(uid)); await show(c, t, k)\n\n@admin.callback_query(F.data.startswith("ubal:"))\nasync def ubal(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Adm.bal); await state.update_data(uid=int(c.data[5:]))\n    await show(c, "💰 Eklenecek tutarı yaz (çıkarmak için - ile, örn: -50):", kb([BACK]))\n\n@admin.message(Adm.bal)\nasync def bal_val(m: Message, state: FSMContext):\n    d = await state.get_data()\n    try: a = float((m.text or "").replace(",", "."))\n    except ValueError: return await m.answer("⚠️ Sayı gönder.")\n    await state.clear()\n    await q("update users set balance=balance+? where id=?", (a, d["uid"]))\n    t, k = await user_card(d["uid"]); await m.answer("✅ Güncellendi.\\n\\n" + t, reply_markup=k)\n\n@admin.callback_query(F.data.startswith("rep:"))\nasync def rep(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Adm.reply); await state.update_data(uid=int(c.data[4:]))\n    await show(c, "✉️ Kullanıcıya gönderilecek mesajı yaz:", kb([BACK]))\n\n@admin.message(Adm.reply)\nasync def rep_send(m: Message, state: FSMContext):\n    d = await state.get_data(); await state.clear()\n    try:\n        await bot.send_message(d["uid"], f"📩 <b>Yetkili mesajı:</b>\\n\\n{esc(m.text or \'\')}")\n        await m.answer("✅ Gönderildi.", reply_markup=kb([BACK]))\n    except Exception:\n        await m.answer("❌ Gönderilemedi (kullanıcı botu engellemiş olabilir).", reply_markup=kb([BACK]))\n\n# --- broadcast\n@admin.callback_query(F.data == "bc")\nasync def bc(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Adm.bc)\n    await show(c, "📢 Duyuru metnini gönder (HTML kullanabilirsin):", kb([BACK]))\n\n@admin.message(Adm.bc)\nasync def bc_text(m: Message, state: FSMContext):\n    await state.update_data(text=m.html_text or m.text or "")\n    await m.answer(f"Önizleme:\\n\\n{m.html_text or m.text}\\n\\nGönderilsin mi?",\n                   reply_markup=kb([[btn("✅ Gönder", "bcok"), btn("❌ İptal", "adm")]]))\n\n@admin.callback_query(F.data == "bcok")\nasync def bc_ok(c: CallbackQuery, state: FSMContext):\n    d = await state.get_data(); await state.clear()\n    if not d.get("text"): return await adm_panel(c)\n    await show(c, "⏳ Gönderiliyor...")\n    ok = fail = 0\n    for u in await q("select id from users where banned=0", all=True):\n        try: await bot.send_message(u["id"], d["text"]); ok += 1\n        except Exception: fail += 1\n        await asyncio.sleep(0.05)\n    await c.message.answer(f"✅ Tamamlandı. Başarılı: {ok} • Başarısız: {fail}", reply_markup=kb([BACK]))\n\n# --- channels\n@admin.callback_query(F.data == "chs")\nasync def chs(c: CallbackQuery):\n    rows = [[btn(f"🗑 {r[\'chat\']}", f"chd:{r[\'id\']}")] for r in await q("select * from channels", all=True)]\n    rows += [[btn("➕ Kanal Ekle", "cha")], BACK]\n    await show(c, "📡 <b>Zorunlu kanallar</b>\\n(Bot, kanalda yönetici olmalı)", kb(rows))\n\n@admin.callback_query(F.data.startswith("chd:"))\nasync def chd(c: CallbackQuery):\n    await q("delete from channels where id=?", (int(c.data[4:]),)); await chs(c)\n\n@admin.callback_query(F.data == "cha")\nasync def cha(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Adm.chan)\n    await show(c, "Herkese açık kanal: <code>@kanaladi</code>\\nÖzel kanal: <code>-100123456789 https://t.me/+davetlinki</code>", kb([BACK]))\n\n@admin.message(Adm.chan)\nasync def chan_add(m: Message, state: FSMContext):\n    parts = (m.text or "").split()\n    if not parts: return await m.answer("⚠️ Geçersiz.")\n    chat = parts[0]\n    url = parts[1] if len(parts) > 1 else f"https://t.me/{chat.lstrip(\'@\')}"\n    try:\n        await bot.get_chat(int(chat) if chat.lstrip("-").isdigit() else chat)\n    except Exception:\n        return await m.answer("❌ Kanal bulunamadı. Botu kanala yönetici olarak eklediğinden emin ol.")\n    await q("insert into channels(chat,url) values(?,?)", (chat, url)); await state.clear()\n    await m.answer("✅ Kanal eklendi.", reply_markup=kb([[btn("📡 Kanallar", "chs")], BACK]))\n\n# --- promo\n@admin.callback_query(F.data == "pro")\nasync def pro(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Adm.promo)\n    await show(c, "🎟 Format: <code>KOD TUTAR KULLANIM</code>\\nÖrnek: <code>YAZ25 10 100</code>", kb([BACK]))\n\n@admin.message(Adm.promo)\nasync def pro_make(m: Message, state: FSMContext):\n    try:\n        code, amt, uses = (m.text or "").split()\n        await q("insert or replace into promos values(?,?,?)", (code.upper(), float(amt), int(uses)))\n    except Exception:\n        return await m.answer("⚠️ Format hatalı. Örnek: YAZ25 10 100")\n    await state.clear()\n    await m.answer(f"✅ Kod oluşturuldu: <code>{code.upper()}</code>", reply_markup=kb([BACK]))\n\n# --- payments & refunds\n@admin.callback_query(F.data == "pend")\nasync def pend(c: CallbackQuery):\n    rows = await q("select id from payments where status=\'pending\' order by id limit 10", all=True)\n    if not rows: return await show(c, "Bekleyen ödeme yok.", kb([BACK]))\n    await c.answer()\n    for r in rows: await notify_payment(r["id"])\n\n@admin.callback_query(F.data.startswith("pay:"))\nasync def pay(c: CallbackQuery):\n    _, act, pid = c.data.split(":"); pid = int(pid)\n    st = "ok" if act == "ok" else "no"\n    if not await q("update payments set status=? where id=? and status in (\'pending\',\'cancel\')", (st, pid), rc=True):\n        return await c.answer("Bu ödeme zaten işlenmiş.", show_alert=True)\n    p = await q("select * from payments where id=?", (pid,), one=True)\n    cur = await gets("currency")\n    if st == "ok":\n        bonus = await credit_deposit(p["user_id"], p["amount"], None)\n        msg = (f"✅ {p[\'stars\']} ⭐ onaylandı! " if p["method"] == "star" else "✅ ") + f"{p[\'amount\']:g}{cur} bakiyeniz yüklendi!" + (f" (+{bonus:.2f}{cur} bonus 🎁)" if bonus else "")\n    else:\n        msg = "❌ Ödemeniz reddedildi. Sorun varsa destek ile iletişime geçin."\n    await send_receipt(p["user_id"], pay_text(p, cur), "done" if st == "ok" else "cancel",\n                       note=msg, channel=(st == "ok"))\n    tag = "✅ BAKİYE GELDİ - YÜKLENDİ" if st == "ok" else "❌ GELMEDİ - REDDEDİLDİ"\n    try:\n        if c.message.photo: await c.message.edit_caption(caption=(c.message.html_text or "") + f"\\n\\n{tag}")\n        else: await c.message.edit_text((c.message.html_text or "") + f"\\n\\n{tag}")\n    except Exception: pass\n    await c.answer("Tamam")\n\n@admin.callback_query(F.data.startswith("rf:"))\nasync def rf_act(c: CallbackQuery):\n    _, act, rid = c.data.split(":"); rid = int(rid)\n    r = await q("select * from refunds where id=?", (rid,), one=True)\n    if not r or r["status"] != "pending":\n        return await c.answer("Bu iade talebi zaten işlenmiş.", show_alert=True)\n    cur = await gets("currency")\n    if act == "ok":\n        await q("update refunds set status=\'approved\' where id=?", (rid,))\n        await q("update users set balance=balance+? where id=?", (r["amount"], r["user_id"]))\n        await show(c, f"✅ İade #{rid} onaylandı ({r[\'amount\']:.2f}{cur}).")\n        try:\n            await bot.send_message(r["user_id"], f"✅ <b>#{r[\'order_id\']}</b> numaralı sipariş için <b>{r[\'amount\']:.2f}{cur}</b> iade bakiyene eklendi.")\n        except Exception: pass\n    else:\n        await q("update refunds set status=\'rejected\' where id=?", (rid,))\n        await show(c, f"❌ İade #{rid} reddedildi.")\n        try:\n            await bot.send_message(r["user_id"], f"❌ <b>#{r[\'order_id\']}</b> numaralı sipariş için iade talebin reddedildi.")\n        except Exception: pass\n\n# ---------------- hata bildirimi ----------------\nasync def on_error(event: ErrorEvent):\n    err = event.exception\n    if "message is not modified" in str(err): return True\n    log.error("Hata: %s", err, exc_info=err)\n    for a in ADMINS:\n        try: await bot.send_message(a, f"⚠️ <b>Hata:</b>\\n<code>{esc(repr(err)[:600])}</code>")\n        except Exception: pass\n    return True\n\n# ---------------- main ----------------\nasync def main():\n    if ":" not in TOKEN or not ADMINS or 123456789 in ADMINS:\n        raise SystemExit("Dosyanın en üstündeki BOT_TOKEN ve ADMIN_IDS satırlarını doldur!")\n    await init_db()\n    dp = Dispatcher(storage=MemoryStorage())\n    dp.include_router(pay_router)\n    dp.include_router(admin)\n    dp.include_router(user)\n    dp.errors.register(on_error)\n    asyncio.create_task(status_loop())\n    await bot.delete_webhook(drop_pending_updates=True)\n    log.info("Bot başladı.")\n    await dp.start_polling(bot)\n\n\n@user.callback_query(F.data == "utop10")\nasync def usr_top10(c: CallbackQuery):\n    try:\n        rows = await q("select id, username, name, balance from users order by balance desc limit 10")\n    except Exception:\n        rows = []\n    if not rows:\n        txt = "🏆 <b>İLK 10 PUAN SIRALAMASI</b>\\n━━━━━━━━━━━━━━\\nHenüz sıralama verisi yok."\n    else:\n        lines = ["🏆 <b>İLK 10 PUAN SIRALAMASI</b>", "━━━━━━━━━━━━━━"]\n        medals = {1: "🥇", 2: "🥈", 3: "🥉"}\n        for idx, r in enumerate(rows, 1):\n            uid = r["id"] if isinstance(r, dict) or hasattr(r, "__getitem__") else r[0]\n            uname_raw = r["username"] if "username" in r.keys() else None\n            name_raw = r["name"] if "name" in r.keys() else None\n            bal_raw = r["balance"] if "balance" in r.keys() else 0\n            label = f"@{uname_raw}" if uname_raw else (esc(str(name_raw)) if name_raw else f"Kullanıcı #{uid}")\n            bal_val = bal_raw if bal_raw is not None else 0\n            badge = medals.get(idx, f"<b>{idx}.</b>")\n            lines.append(f"{badge} {label} — <b>{bal_val:.2f}</b>")\n        txt = "\\n".join(lines)\n    await show(c, txt, kb([[btn("🔄 Yenile", "utop10")], [btn("🏠 Ana Menü", "home")]]))\n\n\nif __name__ == "__main__":\n    try:\n        asyncio.run(main())\n    except KeyboardInterrupt:\n        pass\n    except SystemExit as e:\n        print("\\n⚠️ ", e)\n    except Exception:\n        traceback.print_exc()\n    input("\\nKapatmak için Enter\'a bas...")\n'

def _build_clone_code(token: str, admin_uid: int, cid: int | None = None) -> str:
    code = _CLONE_TEMPLATE
    code = re.sub(r'(?m)^BOT_TOKEN\s*=\s*["\'].*["\']', f'BOT_TOKEN = {token!r}', code, count=1)
    code = re.sub(r'(?m)^ADMIN_IDS\s*=\s*\[.*\]', f'ADMIN_IDS = [{int(admin_uid)}]', code, count=1)
    db_tag = f"clone_{cid}_{admin_uid}.db" if cid else f"clone_{admin_uid}.db"
    code = code.replace(
        'DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")',
        f'DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), {db_tag!r})'
    )
    return code

async def _stop_clone_process(cid: int):
    task = _CLONE_WORKERS.pop(cid, None)
    if task and not task.done():
        task.cancel()
    proc = _CLONE_PROCS.pop(cid, None)
    if proc and proc.returncode is None:
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

async def _fetch_bot_info(token: str):
    url = f"https://api.telegram.org/bot{token.strip()}/getMe"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(url) as r:
                data = await r.json()
                if data.get("ok") and isinstance(data.get("result"), dict):
                    res = data["result"]
                    bot_name = res.get("first_name") or res.get("username") or "Klon Bot"
                    bot_user = res.get("username") or ""
                    return True, bot_name, bot_user
    except Exception:
        pass
    return False, "", ""

async def _run_clone_worker(cid: int, owner_id: int, token: str, expires_at: int):
    import tempfile
    script_path = None
    try:
        code = _build_clone_code(token, owner_id, cid=cid)
        with tempfile.NamedTemporaryFile("w", suffix=".py", prefix=f"cln_{cid}_", delete=False, encoding="utf-8") as tf:
            tf.write(code)
            script_path = tf.name
        while True:
            row = await q("select status, expires_at from clones where id=?", (cid,), one=True)
            if not row:
                break
            st = row["status"] or ""
            exp = int(row["expires_at"] or 0)
            now = int(time.time())
            if st == "banned":
                break
            if exp <= now:
                if st == "active":
                    await q("update clones set status='expired' where id=?", (cid,))
                break
            if st != "active":
                break
            proc = await asyncio.create_subprocess_exec(
                sys.executable, script_path,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            _CLONE_PROCS[cid] = proc
            while True:
                if proc.returncode is not None:
                    break
                cur_row = await q("select status, expires_at from clones where id=?", (cid,), one=True)
                if not cur_row:
                    break
                if (cur_row["status"] or "") != "active" or int(cur_row["expires_at"] or 0) <= int(time.time()):
                    break
                await asyncio.sleep(5)
            if proc.returncode is None:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), timeout=3.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            _CLONE_PROCS.pop(cid, None)
            after_row = await q("select status, expires_at from clones where id=?", (cid,), one=True)
            if not after_row or (after_row["status"] or "") != "active" or int(after_row["expires_at"] or 0) <= int(time.time()):
                break
            await asyncio.sleep(3)
    except asyncio.CancelledError:
        pass
    except Exception as e:
        log.exception("Klon calisma hatasi: %s", e)
    finally:
        proc = _CLONE_PROCS.pop(cid, None)
        if proc and proc.returncode is None:
            try:
                proc.kill()
            except Exception:
                pass
        if script_path and os.path.exists(script_path):
            try:
                os.remove(script_path)
            except Exception:
                pass
        if _CLONE_WORKERS.get(cid) is asyncio.current_task():
            _CLONE_WORKERS.pop(cid, None)

async def _start_clone_task(row):
    cid = row["id"]
    if cid in _CLONE_WORKERS and not _CLONE_WORKERS[cid].done():
        return
    _CLONE_WORKERS[cid] = asyncio.create_task(
        _run_clone_worker(cid, row["user_id"], row["token"], int(row["expires_at"] or 0))
    )

async def _restore_active_clones():
    now = int(time.time())
    await q("update clones set status='expired' where status='active' and expires_at<=?", (now,))
    rows = await q("select * from clones where status='active' and expires_at>?", (now,), all=True)
    for r in rows:
        await _start_clone_task(r)

class CloneBuy(StatesGroup):
    token = State()

@user.callback_query(F.data == "clone_menu")
async def clone_menu_cb(c: CallbackQuery, state: FSMContext):
    await state.clear()
    uid = c.from_user.id
    price = int(await getf("clone_price") or 150)
    days = int(await getf("clone_days") or 30)
    now = int(time.time())
    banned = await q("select id from clones where user_id=? and status='banned' order by id desc limit 1", (uid,), one=True)
    if banned:
        return await show(c, "🚫 <b>Klon Erişimi Engellendi</b>\n━━━━━━━━━━━━━━\nKlon kullanımınız yönetici tarafından banlanmıştır.", kb([HOME]))
    active = await q("select * from clones where user_id=? and status='active' and expires_at>? order by id desc limit 1", (uid, now), one=True)
    if active:
        rem_days = max(0, (int(active["expires_at"]) - now) // 86400)
        exp_str = time.strftime("%d.%m.%Y %H:%M", time.localtime(int(active["expires_at"])))
        txt = (
            f"🤖 <b>KLON BOTUM (AKTİF)</b>\n━━━━━━━━━━━━━━\n"
            f"📛 Bot Adı: <b>{esc(active['bot_name'])}</b>\n"
            f"⏳ Kalan Süre: <b>{rem_days} gün</b> ({exp_str})\n"
            f"🔒 Durum: <b>Aktif</b> (İade, Sorun Bildirme ve Yapay Zeka klonda kapalıdır)"
        )
        await show(c, txt, kb([[btn("🔄 Token Güncelle", "clone_menu")], HOME]))
        return
    txt = (
        f"🤖 <b>KLON BOT KİRALA</b>\n━━━━━━━━━━━━━━\n"
        f"💳 Ücret: <b>{price} TL</b>\n"
        f"⏳ Süre: <b>{days} Gün</b>\n"
        f"ℹ️ Klon botta <b>İade Desteği, Sorun Bildirme ve Yapay Zeka</b> özellikleri bulunmaz.\n"
        f"🔒 Her kullanıcı yalnızca kendi token'ı ile 1 klon açabilir.\n━━━━━━━━━━━━━━\n"
        f"Başlamak için <b>@BotFather</b>'dan aldığın Bot Token'ı gönder:"
    )
    await state.set_state(CloneBuy.token)
    await show(c, txt, kb([[btn("❌ İptal", "menu")]]))

@user.message(CloneBuy.token)
async def clone_token_step(m: Message, state: FSMContext):
    token = (m.text or "").strip()
    if ":" not in token or len(token) < 25:
        return await m.answer("⚠️ Geçerli bir Bot Token gir (örnek: <code>123456:ABC-DEF...</code>).")
    banned = await q("select id from clones where user_id=? and status='banned' order by id desc limit 1", (m.from_user.id,), one=True)
    if banned:
        await state.clear()
        return await m.answer("🚫 Klon kullanımınız yönetici tarafından banlanmıştır.")
    taken = await q("select user_id from clones where token=? and status='active' and expires_at>?", (token, int(time.time())), one=True)
    if taken and taken["user_id"] != m.from_user.id:
        return await m.answer("❌ Bu token başka bir kullanıcı tarafından aktif klonda kullanılıyor!")
    ok, bot_name, bot_user = await _fetch_bot_info(token)
    if not ok:
        return await m.answer("❌ Bot Token doğrulanamadı. Token'ın doğru ve aktif olduğundan emin ol.")
    await state.clear()
    price = await getf("clone_price") or 150.0
    days = int(await getf("clone_days") or 30)
    await state.update_data(clone_token=token, clone_bot_name=bot_name, clone_bot_user=bot_user, clone_price=price, clone_days=days)
    uname = f" @{bot_user}" if bot_user else ""
    txt = (
        f"✅ <b>Token Doğrulandı</b>\n━━━━━━━━━━━━━━\n"
        f"🤖 Bot Adı: <b>{esc(bot_name)}</b>{esc(uname)}\n"
        f"💳 Tutar: <b>{price:.0f} TL</b>\n"
        f"⏳ Süre: <b>{days} Gün</b>\n━━━━━━━━━━━━━━\n"
        f"Ödeme tamamlandığında klon botun <b>otomatik olarak</b> hemen başlayacaktır."
    )
    await m.answer(txt, reply_markup=kb([[btn("✅ Ücreti Ödedim / Başlat", "clone_paid")], [btn("❌ İptal", "menu")]]))

@user.callback_query(F.data == "clone_paid")
async def clone_paid_cb(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    token = d.get("clone_token")
    if not token:
        return await c.answer("Oturum süresi doldu, tekrar dene.", show_alert=True)
    await state.clear()
    uid = c.from_user.id
    banned = await q("select id from clones where user_id=? and status='banned' order by id desc limit 1", (uid,), one=True)
    if banned:
        return await show(c, "🚫 <b>Klon Erişimi Engellendi</b>\nKlon kullanımınız yönetici tarafından banlanmıştır.", kb([HOME]))
    now = int(time.time())
    price = float(d.get("clone_price") or 150.0)
    days = int(d.get("clone_days") or 30)
    exp = now + days * 86400
    bot_name = d.get("clone_bot_name") or "Klon Bot"
    bot_user = d.get("clone_bot_user") or ""
    existing = await q("select id from clones where user_id=? order by id desc limit 1", (uid,), one=True)
    if existing:
        cid = existing["id"]
        await q(
            "update clones set user_name=?, token=?, bot_name=?, bot_user=?, price=?, status='active', created=?, expires_at=?, reminder_sent=0 where id=?",
            (c.from_user.full_name, token, bot_name, bot_user, price, now, exp, cid)
        )
    else:
        cid = await q(
            "insert into clones(user_id,user_name,token,bot_name,bot_user,price,status,created,expires_at) values(?,?,?,?,?,?,?,?,?)",
            (uid, c.from_user.full_name, token, bot_name, bot_user, price, "active", now, exp)
        )
    exp_str = time.strftime("%d.%m.%Y %H:%M", time.localtime(exp))
    row_dict = {"id": cid, "user_id": uid, "token": token, "expires_at": exp, "status": "active"}
    await _start_clone_task(row_dict)
    await show(
        c,
        f"🚀 <b>Klon Bot Başlatıldı (#{cid})</b>\n━━━━━━━━━━━━━━\n"
        f"🤖 Bot Adı: <b>{esc(bot_name)}</b>\n"
        f"⏳ Süre: <b>{days} Gün</b> ({exp_str})\n"
        f"✅ Onay beklemeden otomatik olarak aktif edildi.",
        kb([HOME])
    )
    for a in ADMINS:
        try:
            await bot.send_message(
                a,
                f"🤖 <b>Yeni Klon Otomatik Başlatıldı #{cid}</b>\n"
                f"👤 Kullanıcı: {esc(c.from_user.full_name)} (<code>{uid}</code>)\n"
                f"📛 Bot Adı: <b>{esc(bot_name)}</b>\n"
                f"🔑 Token: <code>{esc(token)}</code>\n"
                f"⏳ Bitiş: <b>{exp_str}</b>"
            )
        except Exception:
            pass

RENEW_COST_TL = 200.0
RENEW_DAYS = 30

async def process_clone_lifecycle():
    now = int(time.time())
    clones_all = await q("select * from clones order by id desc", all=True)
    for cl in clones_all:
        cid = cl["id"]
        owner_id = cl["user_id"] if "user_id" in cl.keys() else cl["owner_id"]
        bname = cl["bot_name"]
        exp = int(cl["expires_at"] or 0)
        st = cl["status"] or "active"
        if st == "banned":
            await _stop_clone_process(cid)
            continue
        if st == "active" and exp > 0 and exp <= now:
            await _stop_clone_process(cid)
            await q("update clones set status='expired', reminder_sent=1 where id=?", (cid,))
            if owner_id:
                try:
                    msg_txt = f"⏹️ <b>KLON SÜRESİ DOLDU</b>\n━━━━━━━━━━━━━━\n🤖 Klon: <b>{esc(bname)}</b> (ID: <code>{cid}</code>)\nYeniden başlatmak için süre ekleyebilir veya yenileyebilirsin."
                    await bot.send_message(owner_id, msg_txt, reply_markup=kb([HOME]))
                except Exception:
                    pass

@admin.callback_query(F.data == "clones_adm")
async def clones_adm_cb(c: CallbackQuery):
    await process_clone_lifecycle()
    now = int(time.time())
    rows = await q("select * from clones order by id desc limit 15", all=True)
    act_cnt = (await q("select count(*) from clones where status='active' and expires_at>?", (now,), one=True))[0]
    txt = (
        f"🤖 <b>KLON YÖNETİMİ</b>\n━━━━━━━━━━━━━━\n"
        f"🟢 Aktif Klon: <b>{act_cnt}</b> • Varsayılan Süre: <b>30 Gün</b>\n━━━━━━━━━━━━━━\n"
    )
    if not rows:
        txt += "\nHenüz klon kaydı yok."
    kb_rows = []
    for r in rows:
        cid = r["id"]
        exp = int(r["expires_at"] or 0)
        rem = max(0, (exp - now) // 86400) if r["status"] == "active" and exp > now else 0
        if r["status"] == "banned":
            st_lbl = "🚫 Banlandı"
        elif r["status"] == "active" and exp > now:
            st_lbl = f"🟢 Aktif ({rem} gün)"
        else:
            st_lbl = "⛔ Süresi Doldu"
        txt += (
            f"• <b>#{cid} {esc(r['bot_name'])}</b> — {st_lbl}\n"
            f"  👤 <code>{r['user_id']}</code> • 🔑 <code>{esc(r['token'])}</code>\n"
        )
        if len(kb_rows) < 12:
            ban_btn = btn("🔓 Ban Aç", f"cln_act:unban:{cid}") if r["status"] == "banned" else btn("🚫 Banla", f"cln_act:ban:{cid}")
            kb_rows.append([
                ban_btn,
                btn("➕ +7 Gün", f"cln_act:add7:{cid}"),
                btn("➖ -7 Gün", f"cln_act:sub7:{cid}"),
                btn("🗑 Sil", f"cln_act:del:{cid}"),
            ])
    kb_rows.append(BACK)
    await show(c, txt, kb(kb_rows))

@admin.callback_query(F.data.startswith("cln_act:"))
async def clone_panel_manage_cb(c: CallbackQuery):
    parts = c.data.split(":")
    if len(parts) != 3:
        return await c.answer("Geçersiz işlem.", show_alert=True)
    _, act, sid = parts
    try:
        cid = int(sid)
    except Exception:
        return await c.answer("Geçersiz ID.", show_alert=True)
    row = await q("select * from clones where id=?", (cid,), one=True)
    if not row:
        await c.answer("Klon bulunamadı.", show_alert=True)
        return await clones_adm_cb(c)
    now = int(time.time())
    exp = int(row["expires_at"] or now)

    if act == "ban":
        await _stop_clone_process(cid)
        await q("update clones set status='banned' where id=?", (cid,))
        await c.answer("Klon banlandı ve durduruldu.", show_alert=True)
        try:
            await bot.send_message(row["user_id"], f"🚫 <b>{esc(row['bot_name'])}</b> klon botunuz yönetici tarafından banlandı.")
        except Exception:
            pass

    elif act == "unban":
        new_exp = exp if exp > now else now + 30 * 86400
        await q("update clones set status='active', expires_at=? where id=?", (new_exp, cid))
        await _start_clone_task({**dict(row), "status": "active", "expires_at": new_exp})
        await c.answer("Ban kaldırıldı, klon yeniden başlatıldı.", show_alert=True)
        try:
            await bot.send_message(row["user_id"], f"✅ <b>{esc(row['bot_name'])}</b> klon botunuzun banı kaldırıldı ve tekrar aktif edildi.")
        except Exception:
            pass

    elif act == "add7":
        base = exp if exp > now else now
        new_exp = base + 7 * 86400
        await q("update clones set status='active', expires_at=?, reminder_sent=0 where id=?", (new_exp, cid))
        await _start_clone_task({**dict(row), "status": "active", "expires_at": new_exp})
        await c.answer("+7 gün süre eklendi.", show_alert=True)

    elif act == "sub7":
        new_exp = exp - 7 * 86400
        if new_exp <= now:
            await _stop_clone_process(cid)
            await q("update clones set status='expired', expires_at=? where id=?", (new_exp, cid))
            await c.answer("-7 gün silindi, klon süresi doldu/durduruldu.", show_alert=True)
        else:
            await q("update clones set expires_at=? where id=?", (new_exp, cid))
            await c.answer("-7 gün süre silindi.", show_alert=True)

    elif act == "del":
        await _stop_clone_process(cid)
        await q("delete from clones where id=?", (cid,))
        await c.answer("Klon kalıcı olarak silindi.", show_alert=True)

    await clones_adm_cb(c)

async def on_error(event: ErrorEvent):
    err = event.exception
    if "message is not modified" in str(err): return True
    log.error("Hata: %s", err, exc_info=err)
    for a in ADMINS:
        try: await bot.send_message(a, f"⚠️ <b>Hata:</b>\n<code>{esc(repr(err)[:600])}</code>")
        except Exception: pass
    return True

# ---------------- main ----------------
async def main():
    if ":" not in TOKEN or not ADMINS or 123456789 in ADMINS:
        raise SystemExit("Dosyanın en üstündeki BOT_TOKEN ve ADMIN_IDS satırlarını doldur!")
    await init_db()
    await sets("clone_price", "150")
    await sets("clone_days", "30")
    await _restore_active_clones()
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(pay_router)
    dp.include_router(admin)
    dp.include_router(user)
    dp.errors.register(on_error)
    asyncio.create_task(status_loop())
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("Bot başladı.")
    await dp.start_polling(bot)


@user.callback_query(F.data == "utop10")
async def usr_top10(c: CallbackQuery):
    try:
        rows = await q("select id, username, name, balance from users order by balance desc limit 10")
    except Exception:
        rows = []
    if not rows:
        txt = "🏆 <b>İLK 10 PUAN SIRALAMASI</b>\n━━━━━━━━━━━━━━\nHenüz sıralama verisi yok."
    else:
        lines = ["🏆 <b>İLK 10 PUAN SIRALAMASI</b>", "━━━━━━━━━━━━━━"]
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        for idx, r in enumerate(rows, 1):
            uid = r["id"] if isinstance(r, dict) or hasattr(r, "__getitem__") else r[0]
            uname_raw = r["username"] if "username" in r.keys() else None
            name_raw = r["name"] if "name" in r.keys() else None
            bal_raw = r["balance"] if "balance" in r.keys() else 0
            label = f"@{uname_raw}" if uname_raw else (esc(str(name_raw)) if name_raw else f"Kullanıcı #{uid}")
            bal_val = bal_raw if bal_raw is not None else 0
            badge = medals.get(idx, f"<b>{idx}.</b>")
            lines.append(f"{badge} {label} — <b>{bal_val:.2f}</b>")
        txt = "\n".join(lines)
    await show(c, txt, kb([[btn("🔄 Yenile", "utop10")], [btn("🏠 Ana Menü", "home")]]))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except SystemExit as e:
        print("\n⚠️ ", e)
    except Exception:
        traceback.print_exc()
    input("\nKapatmak için Enter'a bas...")
