"""
TELEGRAM SMM BOT - TEK DOSYA (GERÇEKÇİ DEKONT SÜRÜMÜ)
========================================================
KURULUM:
 1) Aşağıdaki BOT_TOKEN ve ADMIN_IDS satırlarını doldur.
      - Token: Telegram'da @BotFather -> /newbot
      - ID:    Telegram'da @userinfobot -> /start
 2) Python 3.10+ kurulu olmalı. Bu dosyaya çift tıkla (veya: python bot_gercek_dekont_v37.py).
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

import asyncio, os, random, time, logging, html, traceback, io, re, json
from datetime import datetime, timezone, timedelta
from typing import Any, List, Dict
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
OWNERS = set(ADMIN_IDS)      # dosyadaki ana yöneticiler (kaldırılamaz, admin ekleyip çıkarabilir)
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")
PER = 8
TZ_HOURS = 3         # saat dilimi (Türkiye = 3)
CAP = {}
AI_HISTORY: dict[int, list[dict]] = {}
MAX_MULTI_APIS = 4
FETCHED_API_SERVICES: dict[int, list[dict]] = {}
_CLONE_WORKERS: dict[int, asyncio.Task] = {}
_CLONE_PROCS: dict[int, asyncio.subprocess.Process] = {}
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
    "clone_price": "150", "clone_days": "30", "clone_free": "0",
    "puan_chat": "", "puan_max": "5", "puan_zero_pct": "35", "puan_cd": "60", "puan_tl_rate": "0.10",
    "order_note": "",
    "api_maint": "0", "api_maint_msg": "API bakımı devam ediyor. Lütfen biraz sonra tekrar dene.", "api_check_sec": "60",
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
    "clone_price": "Klon Ücreti", "clone_days": "Klon Varsayılan Gün",
    "puan_chat": "/puan Sohbet Chat ID", "puan_max": "/puan Max Puan",
    "puan_zero_pct": "/puan 0 Gelme İhtimali %", "puan_cd": "/puan Bekleme Süresi (sn)",
    "puan_tl_rate": "1 Puan Kaç Bakiye",
    "order_note": "Sipariş notu (servis ve onay ekranında görünür)",
    "api_maint_msg": "API bakım mesajı", "api_check_sec": "API kontrol aralığı (sn)",
}
NUMERIC = {
    "markup", "usd_rate", "ref_percent", "min_deposit", "bonus", "stars_rate", "iban_min", "iban_max", "iban_bonus",
    "clone_price", "clone_days", "puan_max", "puan_zero_pct", "puan_cd", "puan_tl_rate", "api_check_sec"
}

# ---------------- DB ----------------
_SCHEMA_CHECKED = False

async def _ensure_orders_cols(db):
    global _SCHEMA_CHECKED
    if _SCHEMA_CHECKED:
        return
    try:
        cur = await db.execute("PRAGMA table_info(orders)")
        cols = {row[1] for row in await cur.fetchall()}
        if cols:
            for col_name, col_type in (
                ("api_id", "integer"),
                ("remote_service_id", "integer"),
                ("start_count", "text"),
                ("target_count", "text"),
                ("service_type", "text"),
            ):
                if col_name not in cols:
                    await db.execute(f"alter table orders add column {col_name} {col_type}")
            _SCHEMA_CHECKED = True
    except Exception:
        pass

async def q(sql, args=(), one=False, all=False, rc=False, all_rows=False):
    async with aiosqlite.connect(DB) as db:
        db.row_factory = aiosqlite.Row
        if "orders" in sql.lower():
            await _ensure_orders_cols(db)
        cur = await db.execute(sql, args)
        await db.commit()
        if one:
            return await cur.fetchone()
        if all or all_rows:
            return await cur.fetchall()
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
        "create table if not exists extra_apis(id integer primary key autoincrement, name text, api_url text, api_key text, active integer default 1)",
        "create table if not exists multi_apis(id integer primary key autoincrement, slot_no integer, name text, api_url text, api_key text, active integer default 1)",
        "create table if not exists tasks(id integer primary key autoincrement, title text, description text, task_type text, target text, reward real default 5, active integer default 1)",
        "create table if not exists user_tasks(user_id integer, task_id integer, done_at integer, primary key(user_id, task_id))",
        "create table if not exists puan_cd_log(user_id integer primary key, last_ts integer)",
    ]
    for s in stm:
        await q(s)
    for col in ("ref text", "method text", "stars integer"):
        try:
            await q(f"alter table payments add column {col}")
        except Exception:
            pass
    for col in ("bot_type text default 'smm'", "unlimited integer default 0", "payer_username text"):
        try:
            await q(f"alter table clones add column {col}")
        except Exception:
            pass
    for col in ("api_id integer", "remote_service_id integer"):
        try:
            await q(f"alter table services add column {col}")
        except Exception:
            pass
    for col in ("api_id integer", "remote_service_id integer", "start_count text", "target_count text", "service_type text"):
        try:
            await q(f"alter table orders add column {col}")
        except Exception:
            pass
    try:   # eski (otomatik numaralı) çoklu API servislerini yeni numaraya taşı
        old = await q("select id, api_id, remote_service_id from services where api_id is not null "
                      "and remote_service_id is not null and id < 1000000000", all=True)
        for r in old:
            nid = int(r["api_id"]) * 1_000_000_000 + int(r["remote_service_id"])
            if await q("select 1 from services where id=?", (nid,), one=True):
                continue
            await q("update services set id=? where id=?", (nid, r["id"]))
            await q("update orders set service_id=? where service_id=?", (nid, r["id"]))
    except Exception as e:
        log.warning("çoklu API servis taşıma: %s", e)
    try:
        await q("alter table users add column points real default 0")
    except Exception:
        pass
    for k, v in DEFAULTS.items():
        await q("insert or ignore into settings(k,v) values(?,?)", (k, v))
    if AI_API_KEY and not await gets("ai_api_key"):
        await sets("ai_api_key", AI_API_KEY)
    if not await q("select 1 from settings where k='mig_dekont'", one=True):
        await sets("manual_on", "1")
        await sets("mig_dekont", "1")
    await q("create table if not exists admins(id integer primary key, added_by integer, created integer)")
    for col in ("descr text", "descr_custom integer default 0"):
        try:
            await q(f"alter table services add column {col}")
        except Exception:
            pass
    for r in await q("select id from admins", all=True):
        ADMINS.add(int(r["id"]))

async def gets(k):
    r = await q("select v from settings where k=?", (k,), one=True)
    return r["v"] if r else ""

async def sets(k, v):
    await q("insert into settings(k,v) values(?,?) on conflict(k) do update set v=excluded.v", (k, str(v)))

async def getf(k):
    try:
        return float(await gets(k))
    except Exception:
        return 0.0

async def calc(rate, qty):
    return round(rate / 1000 * qty * await getf("usd_rate") * (1 + await getf("markup") / 100), 4)

async def api(**params):
    url, key = await gets("api_url"), await gets("api_key")
    async with aiohttp.ClientSession() as s:
        async with s.post(url, data={"key": key, **{k: str(v) for k, v in params.items()}}, timeout=aiohttp.ClientTimeout(total=30)) as r:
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

async def call_multi_api(api_row, **params) -> Any:
    url = (api_row["api_url"] or "").strip()
    key = (api_row["api_key"] or "").strip()
    if not url or not key:
        return {"error": "API URL veya API Key eksik."}
    async with aiohttp.ClientSession() as session:
        async with session.post(url, data={"key": key, **{k: str(v) for k, v in params.items()}}, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            return await resp.json(content_type=None)


# ---------------- API bakım algılama (v40) ----------------
API_STATE = {}          # "main" veya çoklu API id -> {"down", "fails", "since", "reason", "checked"}
MAINT_WAITERS = set()   # bakım ekranını görüp bekleyen kullanıcılar (bakım bitince haber verilir)
MAINT_WORDS = ("maintenance", "bakım", "bakim", "temporar", "unavailable", "try again later", "under construction",
               "service is down", "bad gateway", "gateway timeout", "502", "503", "504")

def is_maint_text(txt):
    t = str(txt).lower()
    return any(w in t for w in MAINT_WORDS)

def is_net_exc(e):
    return isinstance(e, (aiohttp.ClientError, asyncio.TimeoutError, ValueError, OSError))

def api_label(key):
    return "Ana API" if key == "main" else f"Çoklu API #{key}"

def clock(ts):
    return (datetime.fromtimestamp(ts, tz=timezone.utc) + timedelta(hours=TZ_HOURS)).strftime("%d.%m.%Y %H:%M:%S")

async def notify_admins_txt(txt):
    for a in list(ADMINS):
        try:
            await bot.send_message(a, txt)
        except Exception:
            pass

async def probe_api(url, key):
    """(True|False|None, sebep): True=çalışıyor, False=bakımda/ulaşılamıyor, None=API ayarlı değil."""
    url, key = (url or "").strip(), (key or "").strip()
    if not url or not key:
        return None, "API ayarlı değil"
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(url, data={"key": key, "action": "balance"}, timeout=aiohttp.ClientTimeout(total=20)) as r:
                status = r.status
                txt = await r.text()
        if status >= 500:
            return False, f"HTTP {status}"
        try:
            data = json.loads(txt)
        except Exception:
            return False, "Geçersiz yanıt (bakım sayfası olabilir)"
    except asyncio.TimeoutError:
        return False, "Zaman aşımı"
    except Exception as e:
        return False, f"Bağlantı hatası: {type(e).__name__}"
    if isinstance(data, dict) and data.get("error") and is_maint_text(data["error"]):
        return False, str(data["error"])[:120]
    return True, "ok"      # yanıt veriyor (anahtar/bakiye sorunu bakım sayılmaz)

async def api_down_info(key):
    if key == "main" and await gets("api_maint") == "1":
        return True, "Manuel bakım modu"
    st = API_STATE.get(key)
    return (True, st["reason"]) if st and st["down"] else (False, "")

async def down_ids():
    main = (await api_down_info("main"))[0]
    multi = []
    for a in await q("select id from multi_apis where active=1", all=True):
        if (await api_down_info(a["id"]))[0]:
            multi.append(a["id"])
    return main, multi

async def avail_sql():
    """Bakımdaki API'lerin servislerini eleyen SQL parçası."""
    main, multi = await down_ids()
    conds, params = [], []
    if main:
        conds.append("api_id is not null")
    if multi:
        conds.append(f"(api_id is null or api_id not in ({','.join('?' * len(multi))}))")
        params += multi
    return ((" and " + " and ".join(conds)) if conds else ""), params

async def total_services():
    return (await q("select count(*) from services where active=1", one=True))[0]

async def avail_count():
    extra, params = await avail_sql()
    return (await q("select count(*) from services where active=1" + extra, tuple(params), one=True))[0]

async def any_api_down():
    main, multi = await down_ids()
    return bool(main or multi)

async def all_apis_down():
    return await total_services() > 0 and await any_api_down() and await avail_count() == 0

async def service_down(s):
    key = s["api_id"] if "api_id" in s.keys() and s["api_id"] else "main"
    return (await api_down_info(key))[0]

async def maint_notify_users_if_clear():
    if not MAINT_WAITERS or await avail_count() == 0:
        return
    ids = list(MAINT_WAITERS)
    MAINT_WAITERS.clear()
    for uid in ids:
        try:
            await bot.send_message(uid, "✅ <b>API bakımı bitti!</b>\n━━━━━━━━━━━━━━\nArtık sipariş verebilirsin 🎉",
                                   reply_markup=kb([[btn("🛒 Sipariş Ver", "cats:0")], HOME]))
        except Exception:
            pass
        await asyncio.sleep(0.05)

async def api_mark(key, ok, reason="", force=False):
    st = API_STATE.setdefault(key, {"down": False, "fails": 0, "since": 0, "reason": "", "checked": 0})
    st["checked"] = int(time.time())
    if ok:
        st["fails"] = 0
        if st["down"]:
            st["down"], st["reason"] = False, ""
            await notify_admins_txt(f"✅ <b>API tekrar çalışıyor</b> — {api_label(key)}\nSipariş ekranı kullanıcılara otomatik açıldı.")
            await maint_notify_users_if_clear()
        return
    st["fails"] += 1
    st["reason"] = str(reason)[:150]
    if not st["down"] and (force or st["fails"] >= 2):
        st["down"], st["since"] = True, int(time.time())
        await notify_admins_txt(
            f"🛠 <b>API BAKIMA GİRDİ</b> — {api_label(key)}\n━━━━━━━━━━━━━━\n❗ Sebep: <code>{esc(st['reason'])}</code>\n"
            "Kullanıcılara <b>API bakımı devam ediyor</b> ekranı gösteriliyor. API düzelince otomatik açılır.")

async def maint_screen(ev, extra=""):
    msg = (await gets("api_maint_msg")).strip() or "API bakımı devam ediyor. Lütfen biraz sonra tekrar dene."
    downs = [st for st in API_STATE.values() if st["down"]]
    since = min((st["since"] for st in downs if st["since"]), default=0)
    checked = max((st["checked"] for st in API_STATE.values()), default=0)
    t = f"🛠 <b>API BAKIMI</b>\n━━━━━━━━━━━━━━\n{esc(msg)}\n━━━━━━━━━━━━━━\n"
    if since:
        t += f"⏱ Bakım başlangıcı: <b>{clock(since)}</b>\n"
    if checked:
        t += f"🔄 Son kontrol: <b>{clock(checked)}</b>\n"
    if extra:
        t += extra + "\n"
    t += "💡 Bakım bitince sipariş ekranı <b>otomatik</b> açılır. Bakiye yükleme ve diğer işlemler çalışmaya devam eder.\n🔔 Bakım bitince sana haber vereceğim."
    MAINT_WAITERS.add(ev.from_user.id)
    await show(ev, t, kb([[btn("🔄 Tekrar Dene", "cats:0")], HOME]))

async def api_health_loop():
    await asyncio.sleep(10)
    while True:
        try:
            ok, why = await probe_api(await gets("api_url"), await gets("api_key"))
            if ok is not None:
                await api_mark("main", ok, why)
            for a in await q("select * from multi_apis where active=1", all=True):
                ok, why = await probe_api(a["api_url"], a["api_key"])
                if ok is not None:
                    await api_mark(a["id"], ok, why)
        except Exception as e:
            log.warning("api health: %s", e)
        await asyncio.sleep(max(20, int(await getf("api_check_sec") or 60)))

MULTI_BASE = 1_000_000_000

def multi_sid(api_id, remote_id) -> int:
    """Çoklu API servisinin bot içi numarası: ana sağlayıcı numaralarıyla asla çakışmaz."""
    return int(api_id) * MULTI_BASE + int(remote_id)

async def notify_order_error(oid, s, err):
    """Sipariş hatasını (sebebiyle) adminlere bildirir."""
    try:
        aid = s["api_id"] if s and "api_id" in s.keys() else None
        txt = (f"⚠️ <b>SİPARİŞ HATASI #{oid}</b>\n━━━━━━━━━━━━━━\n🛍 Servis: <code>{s['id'] if s else '?'}</code> {esc(str(s['name'])[:50]) if s else ''}\n"
               f"🔌 API: {('Çoklu API #' + str(aid)) if aid else 'Ana API'}\n❗ Sebep: <code>{esc(str(err)[:300])}</code>\n"
               "💡 Genelde: sağlayıcı bakiyesi bitti, servis numarası/link hatalı veya API anahtarı yanlış.")
    except Exception:
        txt = f"⚠️ Sipariş hatası #{oid}: {esc(str(err)[:300])}"
    for a in ADMINS:
        try:
            await bot.send_message(a, txt)
        except Exception:
            pass

async def fetch_services_from_api(api_row) -> List[Dict[str, Any]]:
    data = await call_multi_api(api_row, action="services")
    if not isinstance(data, list):
        raise RuntimeError(str(data)[:250])
    parsed: List[Dict[str, Any]] = []
    for idx, item in enumerate(data):
        if not isinstance(item, dict) or "service" not in item:
            continue
        try:
            parsed.append({
                "idx": idx,
                "remote_id": int(item["service"]),
                "name": str(item.get("name") or f"Servis #{item['service']}").strip(),
                "category": str(item.get("category") or "Genel").strip(),
                "rate": float(item.get("rate") or 0.0),
                "min": int(float(item.get("min") or 10)),
                "max": int(float(item.get("max") or 100000)),
                "descr": str(item.get("description") or item.get("desc") or "").strip(),
            })
        except Exception:
            continue
    return parsed


async def renumber_api_slots() -> None:
    rows = await q("SELECT id FROM multi_apis ORDER BY id ASC", all_rows=True)
    for slot_idx, r in enumerate(rows, start=1):
        await q("UPDATE multi_apis SET slot_no=? WHERE id=?", (slot_idx, r["id"]))


# ---------------- helpers ----------------
def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)

def style_for(t, d):
    if t.startswith("❌") or d.startswith(("pay:no", "chd:", "rf:no", "bg:close", "aiclear", "mapi_del", "mapi_del_srv", "admdel")) or (d.startswith("ub:") and d.endswith(":1")):
        return "danger"
    if d in ("menu", "adm") or t.startswith(("⬅️", "➡️", "🏠")):
        return None
    if d in ("dons", "ai", "refund", "bug"):
        return "primary"
    if d == "don" or d.startswith(("ook", "pay:ok", "bcok", "buy:", "dep", "cha", "sync", "ub:", "ipaid", "rf:ok", "mapi_save_draft", "mapi_pull", "mapi_add", "mapi_menu", "mapi_db_srvs")):
        return "success"
    return "primary"

def btn(t, d):
    st = style_for(t, d)
    try:
        return InlineKeyboardButton(text=t, callback_data=d, **({"style": st} if st else {}))
    except Exception:
        return InlineKeyboardButton(text=t, callback_data=d)

def st_emoji(st):
    return {
        "Completed": "✅", "Pending": "⏳", "In progress": "🔄", "Processing": "🔄",
        "Partial": "🟡", "Canceled": "❌", "Cancelled": "❌", "Refunded": "💸",
        "Fail": "❌", "Failed": "❌", "Error": "⚠️"
    }.get(st, "📦")

HOME = [btn("🏠 Ana Menü", "menu")]
esc = html.escape

async def show(ev, text, markup=None):
    if isinstance(ev, CallbackQuery):
        try:
            await ev.message.edit_text(text, reply_markup=markup)
        except Exception:
            await ev.message.answer(text, reply_markup=markup)
        try:
            await ev.answer()
        except Exception:
            pass
    else:
        await ev.answer(text, reply_markup=markup)

async def say(ev, text):
    if isinstance(ev, CallbackQuery):
        await ev.answer(text, show_alert=True)
    else:
        await ev.answer(text)

async def menu(ev, uid):
    u = await q("select balance, points from users where id=?", (uid,), one=True)
    bal = u["balance"] if u else 0
    pts = (u["points"] if u and "points" in u.keys() else 0) or 0
    head = (
        f"{await gets('welcome')}\n\n━━━━━━━━━━━━━━\n👤 <b>{esc(ev.from_user.full_name)}</b>\n"
        f"💰 Bakiye: <b>{bal:.2f}{await gets('currency')}</b>  •  ⭐ Puan: <b>{pts:g}</b>\n━━━━━━━━━━━━━━"
    )
    order_lbl = "🛠 Sipariş (API Bakımda)" if await all_apis_down() else "🛒 Sipariş Ver"
    rows = [
        [btn(order_lbl, "cats:0"), btn("💰 Bakiye Yükle", "dep")],
        [btn("📦 Siparişlerim", "myord"), btn("👤 Hesabım", "acc")],
        [btn("🏆 İlk 10", "utop10"), btn("🎁 Promo Kod", "promo")],
        [btn("🎯 Görevler", "utasks"), btn("🔄 Puan Bozdur", "uconvpts")],
        [btn("💸 İade Desteği", "refund"), btn("🐞 Sorun Bildirme", "bug")],
        [btn("🤖 Yapay Zeka", "ai"), btn("🆘 Destek", "sup")],
        [btn("👥 Referans", "ref"), btn("💝 Bağış Yap ⭐", "don")],
        [btn("🤖 Klon Al", "clone_menu")]
    ]
    if uid in ADMINS:
        rows.append([btn("🛠 Admin Panel", "adm")])
    await show(ev, head, kb(rows))

async def not_joined(uid):
    miss = []
    for c in await q("select * from channels", all=True):
        chat = int(c["chat"]) if c["chat"].lstrip("-").isdigit() else c["chat"]
        try:
            m = await bot.get_chat_member(chat, uid)
            if m.status in ("left", "kicked"):
                miss.append(c)
        except Exception:
            pass
    return miss

async def show_join(ev, miss):
    rows = [[InlineKeyboardButton(text=f"📢 Kanal {i+1}", url=c["url"])] for i, c in enumerate(miss)]
    rows.append([btn("✅ Kontrol Et", "chk")])
    await show(ev, "⚠️ Botu kullanmak için aşağıdaki kanallara katılmalısın:", kb(rows))

async def entry(ev, uid):
    miss = await not_joined(uid)
    if miss:
        await show_join(ev, miss)
    else:
        await menu(ev, uid)

async def send_captcha(ev, uid):
    a, b = random.randint(2, 15), random.randint(2, 15)
    op = random.choice(["+", "-", "×"])
    if op == "-" and a < b:
        a, b = b, a
    ans = a + b if op == "+" else a - b if op == "-" else a * b
    opts = {ans}
    while len(opts) < 4:
        opts.add(max(0, ans + random.randint(-10, 10)))
    opts = random.sample(list(opts), 4)
    CAP[uid] = ans
    rows = [
        [btn(str(opts[0]), f"cap:{opts[0]}"), btn(str(opts[1]), f"cap:{opts[1]}")],
        [btn(str(opts[2]), f"cap:{opts[2]}"), btn(str(opts[3]), f"cap:{opts[3]}")]
    ]
    await show(ev, f"🤖🔐 <b>ROBOT DOĞRULAMASI</b>\n━━━━━━━━━━━━━━\n🧮 İşlemin sonucu nedir?\n\n<b>{a} {op} {b} = ?</b>", kb(rows))

# ---------------- gate ----------------
class Gate(BaseMiddleware):
    async def __call__(self, handler, event, data):
        u = event.from_user
        if u.id in ADMINS:
            return await handler(event, data)
        if isinstance(event, Message) and (event.text or "").startswith("/start"):
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and (event.data == "chk" or event.data.startswith("cap:")):
            return await handler(event, data)
        row = await q("select * from users where id=?", (u.id,), one=True)
        if not row:
            return await say(event, "Başlamak için /start yaz.")
        if row["banned"]:
            if isinstance(event, CallbackQuery) and event.data.startswith("dep"):
                try:
                    await event.answer()
                except Exception:
                    pass
                return await send_receipt(u.id, "—", "ban")
            return await say(event, "🚫 Hesabınız yasaklandı.")
        if await gets("maintenance") == "1":
            return await say(event, "🛠 Bot bakımda, daha sonra tekrar deneyin.")
        if not row["verified"]:
            return await send_captcha(event, u.id)
        miss = await not_joined(u.id)
        if miss:
            return await show_join(event, miss)
        return await handler(event, data)

# ---------------- states ----------------
class Ord(StatesGroup):
    link = State()
    qty = State()

class Dep(StatesGroup):
    gift = State()
    amount = State()
    proof = State()

class Promo(StatesGroup):
    code = State()

class Don(StatesGroup):
    amount = State()

class Sup(StatesGroup):
    msg = State()

class AIAsk(StatesGroup):
    chat = State()

class RefundReq(StatesGroup):
    oid = State()
    reason = State()

class BugReq(StatesGroup):
    detail = State()

class MultiApiFSM(StatesGroup):
    add_api = State()
    edit_name = State()
    edit_price = State()
    edit_category = State()
    edit_minmax = State()


class Adm(StatesGroup):
    setval = State()
    uid = State()
    bal = State()
    bc = State()
    bctitle = State()
    chan = State()
    promo = State()
    reply = State()
    addcat = State()
    addsrv = State()
    delsrv_id = State()
    addapi = State()
    addtask = State()
    clndays = State()

admin = Router()
async def _is_admin(event) -> bool:
    u = getattr(event, "from_user", None)
    return bool(u and u.id in ADMINS)

admin.message.filter(_is_admin)
admin.callback_query.filter(_is_admin)
user = Router()
user.message.middleware(Gate())
user.callback_query.middleware(Gate())

# ---------------- user: start / captcha / menu / puan / tasks ----------------
@user.message(CommandStart())
async def start(m: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    u = m.from_user
    row = await q("select * from users where id=?", (u.id,), one=True)
    if row and row["banned"]:
        return await m.answer("🚫 Hesabınız yasaklandı.")
    if await gets("maintenance") == "1" and u.id not in ADMINS:
        return await m.answer("🛠 Bot bakımda, daha sonra tekrar deneyin.")
    if not row:
        ref = None
        a = command.args or ""
        if a.startswith("ref_") and a[4:].isdigit() and int(a[4:]) != u.id:
            if await q("select 1 from users where id=?", (int(a[4:]),), one=True):
                ref = int(a[4:])
        await q("insert into users(id,username,name,ref_by,joined) values(?,?,?,?,?)",
                (u.id, u.username, u.full_name, ref, int(time.time())))
        row = await q("select * from users where id=?", (u.id,), one=True)
    if not row["verified"] and u.id not in ADMINS:
        return await send_captcha(m, u.id)
    await entry(m, u.id)

@user.callback_query(F.data.startswith("cap:"))
async def cap(c: CallbackQuery):
    uid = c.from_user.id
    if CAP.get(uid) is None:
        return await send_captcha(c, uid)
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
    if miss:
        return await c.answer("Henüz tüm kanallara katılmadın.", show_alert=True)
    await menu(c, c.from_user.id)

@user.callback_query(F.data == "menu")
async def menu_cb(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await menu(c, c.from_user.id)

@user.message(Command("puan"))
async def group_puan_cmd(m: Message):
    allowed = (await gets("puan_chat")).strip()
    if allowed and str(m.chat.id) != allowed:
        return
    u = await q("select * from users where id=?", (m.from_user.id,), one=True)
    if not u:
        await q("insert into users(id,username,name,verified,joined) values(?,?,?,1,?)",
                (m.from_user.id, m.from_user.username, m.from_user.full_name, int(time.time())))
    cd = int(await getf("puan_cd") or 60)
    now = int(time.time())
    row = await q("select last_ts from puan_cd_log where user_id=?", (m.from_user.id,), one=True)
    if row and (now - int(row["last_ts"])) < cd:
        rem = cd - (now - int(row["last_ts"]))
        return await m.reply(f"⏳ Tekrar <code>/puan</code> yazmak için <b>{rem} saniye</b> beklemelisin!")
    await q("insert into puan_cd_log(user_id,last_ts) values(?,?) on conflict(user_id) do update set last_ts=excluded.last_ts",
            (m.from_user.id, now))
    zero_pct = int(await getf("puan_zero_pct") or 35)
    max_p = max(1, int(await getf("puan_max") or 5))
    earned = 0 if random.randint(1, 100) <= zero_pct else random.randint(1, max_p)
    if earned > 0:
        await q("update users set points=coalesce(points,0)+? where id=?", (earned, m.from_user.id))
        await m.reply(f"🎉 <b>Tebrikler {esc(m.from_user.first_name)}!</b>\n⭐ <b>+{earned} Puan</b> kazandın!")
    else:
        await m.reply(f"🎲 <b>Şansını Denedin!</b>\n😔 Bu sefer <b>0 Puan</b> geldi. {cd} sn sonra tekrar dene!")

@user.callback_query(F.data == "utasks")
async def user_tasks_cb(c: CallbackQuery):
    ts = await q("select * from tasks where active=1 order by id desc", all=True)
    if not ts:
        return await show(c, "🎯 <b>GÖREVLER</b>\n━━━━━━━━━━━━━━\nŞu anda aktif görev bulunmuyor.", kb([HOME]))
    rows = [[btn(f"🎁 {t['title'][:28]} (+{t['reward']:g} Puan)", f"utask_do:{t['id']}")] for t in ts]
    rows.append(HOME)
    await show(c, "🎯 <b>GÖREVLER & PUAN KAZAN</b>\n━━━━━━━━━━━━━━\nAşağıdaki görevleri tamamlayarak puan kazanabilirsin:", kb(rows))

@user.callback_query(F.data.startswith("utask_do:"))
async def user_task_do_cb(c: CallbackQuery):
    tid = int(c.data.split(":")[1])
    uid = c.from_user.id
    if await q("select 1 from user_tasks where user_id=? and task_id=?", (uid, tid), one=True):
        return await c.answer("✅ Bu görevi zaten tamamladın!", show_alert=True)
    t = await q("select * from tasks where id=? and active=1", (tid,), one=True)
    if not t:
        return await c.answer("Görev bulunamadı.", show_alert=True)
    ok = False
    if t["task_type"] == "join_channel":
        chat = t["target"].strip()
        try:
            m = await bot.get_chat_member(int(chat) if chat.lstrip("-").isdigit() else chat, uid)
            ok = m.status not in ("left", "kicked")
        except Exception:
            ok = False
    elif t["task_type"] == "order_count":
        cnt = (await q("select count(*) from orders where user_id=?", (uid,), one=True))[0]
        ok = cnt >= int(t["target"] or 1)
    else:
        ok = True
    if not ok:
        return await c.answer(f"❌ Görev şartı sağlanmadı!\n{t['description']}", show_alert=True)
    await q("insert into user_tasks(user_id,task_id,done_at) values(?,?,?)", (uid, tid, int(time.time())))
    await q("update users set points=coalesce(points,0)+? where id=?", (t["reward"], uid))
    await c.answer(f"🎉 Tebrikler! +{t['reward']:g} Puan kazandın!", show_alert=True)

@user.callback_query(F.data == "uconvpts")
async def user_convert_pts(c: CallbackQuery):
    uid = c.from_user.id
    u = await q("select points from users where id=?", (uid,), one=True)
    pts = (u["points"] if u else 0) or 0
    if pts <= 0:
        return await c.answer("❌ Çevrilecek puanın bulunmuyor!", show_alert=True)
    rate = await getf("puan_tl_rate") or 0.10
    gain = round(pts * rate, 2)
    cur = await gets("currency")
    await q("update users set points=0, balance=balance+? where id=?", (gain, uid))
    await c.answer(f"✅ {pts:g} Puan → {gain:.2f}{cur} bakiyene eklendi!", show_alert=True)
    await menu(c, uid)

# ---------------- user: order ----------------
async def categories():
    extra, params = await avail_sql()
    return [r["category"] for r in await q("select distinct category from services where active=1" + extra + " order by category", tuple(params), all=True)]

@user.callback_query(F.data.startswith("cats:"))
async def cats(c: CallbackQuery):
    page = int(c.data.split(":")[1])
    cs = await categories()
    if not cs:
        if await total_services() > 0 and await any_api_down():
            return await maint_screen(c)
        return await show(c, "Şu an aktif servis yok.", kb([HOME]))
    chunk = cs[page * PER:(page + 1) * PER]
    rows = [[btn("📂 " + n[:38], f"cat:{page*PER+i}:0")] for i, n in enumerate(chunk)]
    nav = []
    if page > 0:
        nav.append(btn("⬅️", f"cats:{page-1}"))
    if (page + 1) * PER < len(cs):
        nav.append(btn("➡️", f"cats:{page+1}"))
    if nav:
        rows.append(nav)
    rows.append(HOME)
    await show(c, "🛒 <b>SİPARİŞ VER</b>\n━━━━━━━━━━━━━━\n📂 Bir kategori seç 👇", kb(rows))

@user.callback_query(F.data.startswith("cat:"))
async def cat(c: CallbackQuery):
    _, i, p = c.data.split(":")
    i, p = int(i), int(p)
    cs = await categories()
    if i >= len(cs):
        return await show(c, "Kategori bulunamadı.", kb([[btn("⬅️", "cats:0")]]))
    extra, params = await avail_sql()
    ss = await q("select * from services where category=? and active=1" + extra + " order by id", (cs[i], *params), all=True)
    chunk = ss[p * PER:(p + 1) * PER]
    mk = 1 + await getf("markup") / 100
    kur = await getf("usd_rate")
    cur = await gets("currency")
    rows = [[btn(f"🔥 {s['name'][:30]} • {s['rate']*kur*mk:.2f}{cur}/1K", f"svc:{s['id']}")] for s in chunk]
    nav = []
    if p > 0:
        nav.append(btn("⬅️", f"cat:{i}:{p-1}"))
    if (p + 1) * PER < len(ss):
        nav.append(btn("➡️", f"cat:{i}:{p+1}"))
    if nav:
        rows.append(nav)
    rows.append([btn("⬅️ Kategoriler", "cats:0")])
    await show(c, f"📂 <b>{esc(cs[i])}</b>\n━━━━━━━━━━━━━━\n🔥 Bir servis seç 👇", kb(rows))

# ---------------- sipariş akışı (v39: zengin ekranlar) ----------------
ST_TR = {"Pending": "Bekliyor", "In progress": "İşleniyor", "Processing": "İşleniyor", "Completed": "Tamamlandı",
         "Partial": "Kısmi tamamlandı", "Canceled": "İptal edildi", "Cancelled": "İptal edildi",
         "Refunded": "İade edildi", "Fail": "Başarısız", "Failed": "Başarısız", "Error": "Hata"}
ACTIVE_ST = ("Pending", "In progress", "Processing")

def st_tr(st):
    return ST_TR.get(st, st)


def detect_service_type(name: str, category: str = "") -> str:
    txt = f"{name} {category}".lower()
    if any(k in txt for k in ("tepki", "reaksiyon", "reaction", "emoji")):
        return "Tepki"
    if any(k in txt for k in ("beğeni", "begeni", "like")):
        return "Beğeni"
    if any(k in txt for k in ("yorum", "mesaj", "comment", "message")):
        return "Mesaj / Yorum"
    if any(k in txt for k in ("izlenme", "görüntüleme", "goruntuleme", "view")):
        return "İzlenme"
    if any(k in txt for k in ("abone", "subscriber", "üye", "uye", "member", "kanal", "grup")):
        return "Abone / Üye"
    if any(k in txt for k in ("takipçi", "takipci", "follower")):
        return "Takipçi"
    return "Standart İşlem"

def extract_tg_target(link: str) -> str:
    m = re.search(r"(?:t\.me|telegram\.me|telegram\.dog)/([a-zA-Z0-9_+/]+(?:/\d+)?)", link.strip())
    if m:
        val = m.group(1)
        if not val.startswith("+") and not val.startswith("joinchat"):
            return "@" + val
        return val
    return link.strip()

async def fetch_pre_order_metrics(link: str, qty: int, svc_type: str) -> tuple[str, str]:
    """Bot basılmadan önce mevcut sayı (başlangıç) ve olması gereken hedef sayıyı hesaplar."""
    start_val = "Bilinmiyor"
    target_val = f"+{fmt_n(qty)} Adet"
    try:
        m = re.search(r"(?:t\.me|telegram\.me|telegram\.dog)/([a-zA-Z0-9_]+)(?:/(\d+))?$", link.strip().split("?")[0])
        if m:
            username = m.group(1)
            post_id = m.group(2)
            if not post_id and username not in ("joinchat", "c", "s"):
                chat = await bot.get_chat(f"@{username}")
                cnt = await bot.get_chat_member_count(chat.id)
                start_val = fmt_n(cnt)
                target_val = fmt_n(cnt + qty)
            elif post_id:
                start_val = f"Gönderi #{post_id} (İşlem Öncesi)"
                target_val = f"Gönderi #{post_id} (+{fmt_n(qty)} {svc_type})"
    except Exception:
        pass
    return start_val, target_val

def fmt_n(n):
    try:
        return f"{int(n):,}".replace(",", ".")
    except Exception:
        return str(n)

def now_str():
    return (datetime.now(timezone.utc) + timedelta(hours=TZ_HOURS)).strftime("%d.%m.%Y %H:%M:%S")

def svc_desc(s):
    return (s["descr"] or "").strip() if "descr" in s.keys() else ""

@user.callback_query(F.data.startswith("svc:"))
async def svc(c: CallbackQuery):
    s = await q("select * from services where id=?", (int(c.data[4:]),), one=True)
    if not s:
        return await show(c, "Servis bulunamadı.", kb([HOME]))
    if await service_down(s):
        return await maint_screen(c)
    cur = await gets("currency")
    p = await calc(s["rate"], 1000)
    ex = sorted({n for n in (s["min"], 1000, 5000, 10000) if s["min"] <= n <= s["max"]})[:3]
    ex_lines = []
    for n in ex:
        ex_lines.append(f"{fmt_n(n)} → <b>{await calc(s['rate'], n):.2f}{cur}</b>")
    t = (
        f"🛍 <b>{esc(s['name'])}</b>\n━━━━━━━━━━━━━━\n"
        f"🆔 Servis No: <code>{s['id']}</code>\n📂 Kategori: {esc(s['category'])}\n"
        f"💵 1000 adet: <b>{p:.2f}{cur}</b>\n"
        f"📉 Min: <b>{fmt_n(s['min'])}</b>   📈 Max: <b>{fmt_n(s['max'])}</b>\n"
    )
    if ex_lines:
        t += "🧮 Örnek: " + "  •  ".join(ex_lines) + "\n"
    t += "━━━━━━━━━━━━━━\n"
    d = svc_desc(s)
    if d:
        t += f"📝 <b>Açıklama</b>\n{esc(d[:800])}\n━━━━━━━━━━━━━━\n"
    note = (await gets("order_note")).strip()
    if note:
        t += f"📌 {esc(note)}\n"
    await show(c, t, kb([[btn("🛒 Sipariş Ver", f"buy:{s['id']}")], [btn("⬅️ Kategoriler", "cats:0")]]))

@user.callback_query(F.data.startswith("buy:"))
async def buy(c: CallbackQuery, state: FSMContext):
    s = await q("select * from services where id=?", (int(c.data[4:]),), one=True)
    if not s:
        return await show(c, "Servis bulunamadı.", kb([HOME]))
    if await service_down(s):
        return await maint_screen(c)
    await state.set_state(Ord.link)
    await state.update_data(sid=s["id"])
    await show(
        c,
        f"🔗 <b>LİNK GÖNDER</b>\n━━━━━━━━━━━━━━\n🛍 {esc(s['name'])}\n━━━━━━━━━━━━━━\n"
        "✍️ Siparişin yapılacağı <b>linki</b> yapıştır.\n"
        "⚠️ Hesabın / gönderinin <b>herkese açık</b> (gizli olmayan) olduğundan emin ol.",
        kb([[btn("❌ İptal", "menu")]]),
    )

@user.message(Ord.link)
async def o_link(m: Message, state: FSMContext):
    link = (m.text or "").strip()
    if not link.startswith("http"):
        return await m.answer("⚠️ Geçerli bir link gönder (http veya https ile başlamalı).")
    await state.update_data(link=link)
    await ask_qty(m, state)

@user.callback_query(F.data == "ochl")
async def o_change_link(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    if not d.get("sid"):
        return await menu(c, c.from_user.id)
    await state.set_state(Ord.link)
    await show(c, "🔗 <b>Yeni linki</b> gönder:", kb([[btn("❌ İptal", "menu")]]))

@user.callback_query(F.data == "ochq")
async def o_change_qty(c: CallbackQuery, state: FSMContext):
    await ask_qty(c, state)

async def ask_qty(ev, state):
    d = await state.get_data()
    s = await q("select * from services where id=?", (d.get("sid"),), one=True)
    if not s or not d.get("link"):
        return await menu(ev, ev.from_user.id)
    await state.set_state(Ord.qty)
    cur = await gets("currency")
    p = await calc(s["rate"], 1000)
    opts = sorted({n for n in (s["min"], 100, 500, 1000, 2500, 5000, 10000) if s["min"] <= n <= s["max"]})[:6]
    rows = [[btn(fmt_n(n), f"oq:{n}") for n in opts[i:i + 3]] for i in range(0, len(opts), 3)]
    rows.append([btn("🔗 Linki Değiştir", "ochl"), btn("❌ İptal", "menu")])
    await show(
        ev,
        f"🔢 <b>MİKTAR SEÇ</b>\n━━━━━━━━━━━━━━\n🛍 {esc(s['name'])}\n🔗 <code>{esc(d['link'])}</code>\n━━━━━━━━━━━━━━\n"
        f"💵 1000 adet: <b>{p:.2f}{cur}</b>\n📉 Min: <b>{fmt_n(s['min'])}</b>   📈 Max: <b>{fmt_n(s['max'])}</b>\n\n"
        "👇 Hazır miktarlardan seç veya <b>istediğin miktarı yaz</b>:",
        kb(rows),
    )

async def qty_confirm(ev, state, qty):
    d = await state.get_data()
    s = await q("select * from services where id=?", (d.get("sid"),), one=True)
    if not s or not d.get("link"):
        return await menu(ev, ev.from_user.id)
    if not (s["min"] <= qty <= s["max"]):
        return await say(ev, f"⚠️ Miktar {fmt_n(s['min'])} ile {fmt_n(s['max'])} arasında olmalı.")
    uid = ev.from_user.id
    cur = await gets("currency")
    price = await calc(s["rate"], qty)
    u = await q("select balance from users where id=?", (uid,), one=True)
    bal = u["balance"] if u else 0
    enough = bal + 1e-9 >= price
    svc_type = detect_service_type(s["name"], s["category"])
    tg_target = extract_tg_target(d["link"])
    start_cnt, target_cnt = await fetch_pre_order_metrics(d["link"], qty, svc_type)
    cur_dt = now_str()
    await state.update_data(qty=qty, price=price, svc_type=svc_type, start_cnt=start_cnt, target_cnt=target_cnt)
    t = (
        f"🧾 <b>SİPARİŞ ÖZETİ (İŞLEM ÖNCESİ KONTROL)</b>\n━━━━━━━━━━━━━━\n"
        f"🛍 <b>{esc(s['name'])}</b>\n📂 {esc(s['category'])}  •  🆔 <code>{s['id']}</code>\n"
        f"🏷 İşlem Türü: <b>{esc(svc_type)}</b> (Takipçi / Beğeni / Tepki / Mesaj)\n"
        f"📢 Yapılacak Kanal / Hedef: <code>{esc(tg_target)}</code>\n"
        f"🔗 Link: <code>{esc(d['link'])}</code>\n"
        f"📊 Bot Basılmadan Önceki Sayı: <b>{esc(start_cnt)}</b>\n"
        f"🎯 Olması Gereken Hedef: <b>{esc(target_cnt)}</b>\n"
        f"🔢 Sipariş Miktarı: <b>{fmt_n(qty)}</b>\n"
        f"🕒 Tarih & Saat: <b>{cur_dt}</b>\n━━━━━━━━━━━━━━\n"
        f"💵 Tutar: <b>{price:.2f}{cur}</b>\n💰 Bakiyen: <b>{bal:.2f}{cur}</b>\n"
    )
    if enough:
        t += f"🧮 Ödemeden sonra kalan: <b>{bal - price:.2f}{cur}</b>\n"
    else:
        t += f"⚠️ <b>Bakiyen yetersiz</b> — eksik: <b>{price - bal:.2f}{cur}</b>\n"
    t += "━━━━━━━━━━━━━━\n"
    desc = svc_desc(s)
    if desc:
        t += f"📝 {esc(desc[:300])}{'…' if len(desc) > 300 else ''}\n"
    note = (await gets("order_note")).strip()
    if note:
        t += f"📌 {esc(note)}\n"
    t += "\n❓ <b>Siparişi onaylıyor musun?</b>"
    first = [btn("✅ Onayla ve Öde", "ook")] if enough else [btn("💰 Bakiye Yükle", "dep")]
    await show(ev, t, kb([first, [btn("✏️ Miktarı Değiştir", "ochq"), btn("🔗 Linki Değiştir", "ochl")], [btn("❌ İptal", "menu")]]))

@user.callback_query(F.data.startswith("oq:"))
async def o_qty_btn(c: CallbackQuery, state: FSMContext):
    await qty_confirm(c, state, int(c.data[3:]))

@user.message(Ord.qty)
async def o_qty(m: Message, state: FSMContext):
    t = (m.text or "").strip().replace(".", "").replace(",", "").replace(" ", "")
    if not t.isdigit() or int(t) < 1:
        return await m.answer("⚠️ Geçerli bir miktar yaz (sadece rakam, örn: 1000).")
    await qty_confirm(m, state, int(t))

@user.callback_query(F.data == "ook")
async def o_ok(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    if not d or "qty" not in d:
        return await menu(c, c.from_user.id)
    uid = c.from_user.id
    cur = await gets("currency")
    s = await q("select * from services where id=?", (d["sid"],), one=True)
    if not s:
        return await show(c, "❌ Bu servis artık mevcut değil, başka bir servis seç.", kb([[btn("🛒 Sipariş Ver", "cats:0")], HOME]))
    if await service_down(s):
        return await maint_screen(c)
    price = await calc(s["rate"], d["qty"])
    ok = await q("update users set balance=balance-?, spent=spent+? where id=? and balance>=?",
                 (price, price, uid, price), rc=True)
    if not ok:
        return await show(c, "❌ Yetersiz bakiye.", kb([[btn("💰 Bakiye Yükle", "dep")], HOME]))
    svc_type = d.get("svc_type") or detect_service_type(s["name"], s["category"])
    start_cnt = d.get("start_cnt") or "Bilinmiyor"
    target_cnt = d.get("target_cnt") or f"+{fmt_n(d['qty'])} Adet"
    oid = await q("insert into orders(user_id,service_id,link,qty,price,status,created,start_count,target_count,service_type) values(?,?,?,?,?,?,?,?,?,?)",
                  (uid, s["id"], d["link"], d["qty"], price, "Pending", int(time.time()), str(start_cnt), str(target_cnt), svc_type))
    m_api_id = None
    maint = False
    try:
        s_cols = s.keys()
        m_api_id = s["api_id"] if "api_id" in s_cols and s["api_id"] else None
        m_rem_id = s["remote_service_id"] if "remote_service_id" in s_cols and s["remote_service_id"] else None
        if m_api_id and m_rem_id:
            api_row = await q("select * from multi_apis where id=? and active=1", (m_api_id,), one=True)
            if not api_row:
                raise RuntimeError("Bağlı çoklu API aktif değil.")
            r = await call_multi_api(api_row, action="add", service=int(m_rem_id), link=d["link"], quantity=int(d["qty"]))
        else:
            r = await api(action="add", service=s["id"], link=d["link"], quantity=d["qty"])
        if isinstance(r, dict) and "order" in r:
            await q("update orders set provider_order=?, api_id=? where id=?", (int(str(r["order"])), m_api_id, oid))
            u = await q("select balance from users where id=?", (uid,), one=True)
            tg_target = extract_tg_target(d["link"])
            return await show(
                c,
                f"✅ <b>SİPARİŞ ALINDI</b>\n━━━━━━━━━━━━━━\n🆔 Sipariş No: <b>#{oid}</b>\n🛍 {esc(s['name'])}\n"
                f"🏷 İşlem Türü: <b>{esc(svc_type)}</b>\n"
                f"📢 Kanal / Hedef: <code>{esc(tg_target)}</code>\n"
                f"📊 Bot Öncesi Sayı: <b>{esc(str(start_cnt))}</b>\n"
                f"🎯 Olması Gereken: <b>{esc(str(target_cnt))}</b>\n"
                f"🔢 Miktar: <b>{fmt_n(d['qty'])}</b>\n💵 Ödenen: <b>{price:.2f}{cur}</b>\n"
                f"💰 Kalan bakiye: <b>{(u['balance'] if u else 0):.2f}{cur}</b>\n📊 Durum: ⏳ <b>Bekliyor</b>\n"
                f"🕒 Tarih & Saat: <b>{now_str()}</b>\n━━━━━━━━━━━━━━\n🔔 Durum değiştiğinde sana bildirim göndereceğim.",
                kb([[btn("📄 Sipariş Detayı", f"odt:{oid}")], [btn("📦 Siparişlerim", "myord"), btn("🛒 Yeni Sipariş", "cats:0")], HOME]),
            )
        err = r.get("error") if isinstance(r, dict) else "bilinmeyen hata"
        maint = isinstance(r, dict) and is_maint_text(err)
    except Exception as e:
        err = str(e)
        maint = is_net_exc(e)
    await q("update users set balance=balance+?, spent=spent-? where id=?", (price, price, uid))
    await q("update orders set status='Error' where id=?", (oid,))
    log.warning("order error: %s", err)
    if maint:
        await api_mark(m_api_id or "main", False, err, force=True)
        return await maint_screen(c, "💸 Ödediğin tutar bakiyene iade edildi.")
    await notify_order_error(oid, s, err)
    await show(c, "❌ Sipariş verilemedi, bakiyen iade edildi. Yetkili bilgilendirildi, biraz sonra tekrar dene.", kb([HOME]))

@user.callback_query(F.data == "myord")
async def myord(c: CallbackQuery):
    rows = await q(
        "select o.id,o.qty,o.status,s.name from orders o left join services s on s.id=o.service_id where o.user_id=? order by o.id desc limit 10",
        (c.from_user.id,), all=True
    )
    if not rows:
        return await show(c, "📭 Henüz siparişin yok.", kb([[btn("🛒 Sipariş Ver", "cats:0")], HOME]))
    t = "📦 <b>SON SİPARİŞLERİN</b>\n━━━━━━━━━━━━━━\n" + "\n".join(
        f"{st_emoji(r['status'])} <b>#{r['id']}</b> • {esc((r['name'] or '')[:28])}\n      🔢 {fmt_n(r['qty'])} • <b>{st_tr(r['status'])}</b>" for r in rows
    ) + "\n━━━━━━━━━━━━━━\n👇 Ayrıntı için sipariş numarasına dokun"
    btns = [btn(f"{st_emoji(r['status'])} #{r['id']}", f"odt:{r['id']}") for r in rows]
    await show(c, t, kb([btns[i:i + 3] for i in range(0, len(btns), 3)] + [HOME]))

async def show_order(c, oid, extra=""):
    o = await q("select o.*, s.name sname from orders o left join services s on s.id=o.service_id where o.id=? and o.user_id=?",
                (oid, c.from_user.id), one=True)
    if not o:
        return await show(c, "Sipariş bulunamadı.", kb([HOME]))
    cur = await gets("currency")
    when = (datetime.fromtimestamp(o["created"], tz=timezone.utc) + timedelta(hours=TZ_HOURS)).strftime("%d.%m.%Y %H:%M:%S")
    okeys = o.keys()
    stype = (o["service_type"] if "service_type" in okeys and o["service_type"] else detect_service_type(o["sname"] or ""))
    scnt = (o["start_count"] if "start_count" in okeys and o["start_count"] else "Bilinmiyor")
    tcnt = (o["target_count"] if "target_count" in okeys and o["target_count"] else f"+{fmt_n(o['qty'])} Adet")
    tg_target = extract_tg_target(o["link"] or "")
    t = (
        f"📄 <b>SİPARİŞ #{oid}</b>\n━━━━━━━━━━━━━━\n🛍 {esc(o['sname'] or 'Servis')}\n"
        f"🏷 Tür: <b>{esc(stype)}</b>\n"
        f"📢 Kanal / Hedef: <code>{esc(tg_target)}</code>\n"
        f"🔗 Link: <code>{esc(o['link'] or '')}</code>\n"
        f"📊 Bot Öncesi Sayı: <b>{esc(str(scnt))}</b>\n"
        f"🎯 Olması Gereken: <b>{esc(str(tcnt))}</b>\n"
        f"🔢 Miktar: <b>{fmt_n(o['qty'])}</b>\n💵 Tutar: <b>{o['price']:.2f}{cur}</b>\n"
        f"📊 Durum: {st_emoji(o['status'])} <b>{st_tr(o['status'])}</b>\n🕒 Tarih & Saat: <b>{when}</b>\n{extra}━━━━━━━━━━━━━━"
    )
    rows = []
    if o["provider_order"] and o["status"] in ACTIVE_ST:
        rows.append([btn("🔄 Durumu Yenile", f"odr:{oid}")])
    rows += [[btn("📦 Siparişlerim", "myord")], HOME]
    await show(c, t, kb(rows))

@user.callback_query(F.data.startswith("odt:"))
async def order_detail(c: CallbackQuery):
    await show_order(c, int(c.data[4:]))

@user.callback_query(F.data.startswith("odr:"))
async def order_refresh(c: CallbackQuery):
    oid = int(c.data[4:])
    o = await q("select * from orders where id=? and user_id=?", (oid, c.from_user.id), one=True)
    if not o or not o["provider_order"] or o["status"] not in ACTIVE_ST:
        return await c.answer("Güncellenecek bir durum yok.", show_alert=True)
    try:
        if o["api_id"]:
            api_row = await q("select * from multi_apis where id=?", (o["api_id"],), one=True)
            res = await call_multi_api(api_row, action="status", order=o["provider_order"]) if api_row else None
        else:
            res = await api(action="status", order=o["provider_order"])
    except Exception as e:
        log.warning("status refresh: %s", e)
        return await c.answer("Sağlayıcıya ulaşılamadı, biraz sonra tekrar dene.", show_alert=True)
    extra = ""
    if isinstance(res, dict) and res.get("status"):
        st = str(res["status"])
        if st != o["status"]:
            await q("update orders set status=? where id=?", (st, oid))
            await on_status(o, st, res)
        if res.get("start_count") not in (None, ""):
            extra += f"▶️ Başlangıç sayısı: <b>{esc(str(res['start_count']))}</b>\n"
        if res.get("remains") not in (None, ""):
            extra += f"⏳ Kalan: <b>{esc(str(res['remains']))}</b>\n"
    else:
        await c.answer("Sağlayıcıdan durum alınamadı.", show_alert=True)
    await show_order(c, oid, extra)

# ---------------- user: account / ref / promo / ai / refund / bug / support ----------------
@user.callback_query(F.data == "acc")
async def acc(c: CallbackQuery):
    u = await q("select * from users where id=?", (c.from_user.id,), one=True)
    n = (await q("select count(*) from orders where user_id=?", (u["id"],), one=True))[0]
    cur = await gets("currency")
    pts = (u["points"] if "points" in u.keys() else 0) or 0
    await show(
        c,
        f"👤 <b>HESABIM</b>\n━━━━━━━━━━━━━━\n🆔 <code>{u['id']}</code>\n💰 Bakiye: <b>{u['balance']:.2f}{cur}</b>\n"
        f"⭐ Puan: <b>{pts:g}</b>\n🧾 Harcanan: <b>{u['spent']:.2f}{cur}</b>\n📦 Sipariş: <b>{n}</b>\n━━━━━━━━━━━━━━",
        kb([HOME])
    )

@user.callback_query(F.data == "ref")
async def ref(c: CallbackQuery):
    me = await bot.get_me()
    n = (await q("select count(*) from users where ref_by=?", (c.from_user.id,), one=True))[0]
    p = await gets("ref_percent")
    await show(
        c,
        f"👥 <b>REFERANS SİSTEMİ</b>\n━━━━━━━━━━━━━━\n💸 Davet ettiğin kişilerin her bakiye yüklemesinden <b>%{p}</b> komisyon kazanırsın.\n\n"
        f"🔗 Linkin:\nhttps://t.me/{me.username}?start=ref_{c.from_user.id}\n\n👥 Davet ettiklerin: <b>{n}</b>\n━━━━━━━━━━━━━━",
        kb([HOME])
    )

@user.callback_query(F.data == "promo")
async def promo(c: CallbackQuery, state: FSMContext):
    await state.set_state(Promo.code)
    await show(c, "🎁 Promo kodunu gönder:", kb([[btn("❌ İptal", "menu")]]))

@user.message(Promo.code)
async def promo_code(m: Message, state: FSMContext):
    await state.clear()
    code = (m.text or "").strip().upper()
    p = await q("select * from promos where code=?", (code,), one=True)
    if not p or p["uses_left"] <= 0:
        return await m.answer("❌ Geçersiz veya tükenmiş kod.", reply_markup=kb([HOME]))
    if await q("select 1 from promo_used where code=? and user_id=?", (code, m.from_user.id), one=True):
        return await m.answer("⚠️ Bu kodu zaten kullandın.", reply_markup=kb([HOME]))
    await q("insert into promo_used values(?,?)", (code, m.from_user.id))
    await q("update promos set uses_left=uses_left-1 where code=?", (code,))
    await q("update users set balance=balance+? where id=?", (p["amount"], m.from_user.id))
    await m.answer(f"✅ {p['amount']:.2f}{await gets('currency')} bakiye eklendi!", reply_markup=kb([HOME]))

@user.callback_query(F.data == "ai")
async def ai_open(c: CallbackQuery, state: FSMContext):
    await state.set_state(AIAsk.chat)
    await show(
        c,
        "🤖 <b>YAPAY ZEKA ASİSTANI</b>\n━━━━━━━━━━━━━━\nServis seçimi, büyüme önerileri veya bot hakkında soracağın her şeyi yazabilirsin 👇",
        kb([[btn("🗑 Sohbeti Temizle", "aiclear")], HOME])
    )

@user.callback_query(F.data == "aiclear")
async def ai_clear(c: CallbackQuery):
    AI_HISTORY.pop(c.from_user.id, None)
    await c.answer("Sohbet geçmişi temizlendi.", show_alert=True)

@user.message(AIAsk.chat)
async def ai_reply(m: Message):
    txt = (m.text or "").strip()
    if not txt:
        return
    wait = await m.answer("🤖 <i>Yanıt hazırlanıyor...</i>")
    ans = await ask_ai(m.from_user.id, txt)
    try:
        await wait.edit_text(esc(ans), reply_markup=kb([[btn("🗑 Sohbeti Temizle", "aiclear")], HOME]))
    except Exception:
        await m.answer(esc(ans), reply_markup=kb([[btn("🗑 Sohbeti Temizle", "aiclear")], HOME]))

@user.callback_query(F.data == "refund")
async def refund_open(c: CallbackQuery, state: FSMContext):
    await state.set_state(RefundReq.oid)
    recent = await q(
        "select o.id, o.qty, o.status, o.created, s.name sname from orders o left join services s on s.id=o.service_id where o.user_id=? order by o.id desc limit 5",
        (c.from_user.id,), all=True
    )
    hint = ""
    if recent:
        hint = "\n\n📋 <b>Son Siparişlerin:</b>\n" + "\n".join(
            f"• <b>#{r['id']}</b> — {esc((r['sname'] or 'Servis')[:26])} ({fmt_n(r['qty'])})" for r in recent
        )
    await show(c, f"💸 <b>İADE DESTEĞİ</b>\n━━━━━━━━━━━━━━\nİade talep ettiğin <b>Sipariş No</b>'yu yaz (örn: 15):{hint}", kb([[btn("❌ İptal", "menu")]]))

@user.message(RefundReq.oid)
async def refund_oid(m: Message, state: FSMContext):
    raw = (m.text or "").replace("#", "").strip()
    if not raw.isdigit():
        return await m.answer("⚠️ Geçerli bir sipariş numarası yaz.")
    o = await q(
        "select o.*, s.name sname, s.category scategory from orders o left join services s on s.id=o.service_id where o.id=? and o.user_id=?",
        (int(raw), m.from_user.id), one=True
    )
    if not o:
        return await m.answer("❌ Bu numaraya ait siparişin bulunamadı.")
    okeys = o.keys()
    stype = (o["service_type"] if "service_type" in okeys and o["service_type"] else detect_service_type(o["sname"] or "", o["scategory"] or ""))
    scnt = (o["start_count"] if "start_count" in okeys and o["start_count"] else "Bilinmiyor")
    tcnt = (o["target_count"] if "target_count" in okeys and o["target_count"] else f"+{fmt_n(o['qty'])} Adet")
    tg_target = extract_tg_target(o["link"] or "")
    when = clock(o["created"]) if o["created"] else now_str()
    cur = await gets("currency")
    await state.update_data(
        oid=o["id"], amt=o["price"], sname=o["sname"] or "Servis", stype=stype,
        scnt=str(scnt), tcnt=str(tcnt), tg_target=tg_target, link=o["link"] or "",
        qty=o["qty"], when=when
    )
    await state.set_state(RefundReq.reason)
    await m.answer(
        f"🧾 <b>SEÇİLEN SİPARİŞ DETAYI (#{o['id']})</b>\n━━━━━━━━━━━━━━\n"
        f"🛍 Servis: <b>{esc(o['sname'] or 'Servis')}</b>\n"
        f"🏷 İşlem Türü: <b>{esc(stype)}</b> (Takipçi / Beğeni / Tepki / Mesaj)\n"
        f"📢 Yapılan Kanal / Hedef: <code>{esc(tg_target)}</code>\n"
        f"🔗 Link: <code>{esc(o['link'] or '')}</code>\n"
        f"📊 Bot Basılmadan Önceki Sayı: <b>{esc(str(scnt))}</b>\n"
        f"🎯 Olması Gereken Hedef: <b>{esc(str(tcnt))}</b>\n"
        f"🔢 Sipariş Miktarı: <b>{fmt_n(o['qty'])}</b>\n"
        f"💵 Tutar: <b>{o['price']:.2f}{cur}</b>\n"
        f"🕒 Sipariş Tarih & Saat: <b>{when}</b>\n━━━━━━━━━━━━━━\n"
        f"📝 İade sebebini kısaca yaz:"
    )

@user.message(RefundReq.reason)
async def refund_reason(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    reason = (m.text or "").strip() or "Belirtilmedi"
    cur = await gets("currency")
    req_time = now_str()
    rid = await q("insert into refunds(user_id,order_id,amount,reason,created) values(?,?,?,?,?)",
                  (m.from_user.id, d["oid"], d["amt"], reason, int(time.time())))
    await m.answer(
        f"✅ <b>İade talebin alındı!</b>\n━━━━━━━━━━━━━━\n"
        f"🆔 Talep No: <b>#{rid}</b> • Sipariş: <b>#{d['oid']}</b>\n"
        f"🏷 Tür: <b>{esc(d.get('stype', '-'))}</b>\n"
        f"📢 Kanal / Hedef: <code>{esc(d.get('tg_target', '-'))}</code>\n"
        f"📊 Bot Öncesi: <b>{esc(d.get('scnt', '-'))}</b> → Olması Gereken: <b>{esc(d.get('tcnt', '-'))}</b>\n"
        f"🕒 Talep Zamanı: <b>{req_time}</b>",
        reply_markup=kb([HOME])
    )
    for a in ADMINS:
        try:
            await bot.send_message(
                a,
                f"💸 <b>İade Talebi #{rid}</b>\n━━━━━━━━━━━━━━\n"
                f"👤 {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n"
                f"📦 Sipariş: <b>#{d['oid']}</b> • 💵 <b>{d['amt']:.2f}{cur}</b>\n"
                f"🛍 Servis: <b>{esc(d.get('sname', '-'))}</b>\n"
                f"🏷 İşlem Türü: <b>{esc(d.get('stype', '-'))}</b>\n"
                f"📢 Kanal / Hedef: <code>{esc(d.get('tg_target', '-'))}</code>\n"
                f"🔗 Link: <code>{esc(d.get('link', '-'))}</code>\n"
                f"📊 Bot Öncesi Sayı: <b>{esc(d.get('scnt', '-'))}</b>\n"
                f"🎯 Olması Gereken: <b>{esc(d.get('tcnt', '-'))}</b>\n"
                f"🔢 Miktar: <b>{fmt_n(d.get('qty', 0))}</b>\n"
                f"🕒 Sipariş Zamanı: <b>{d.get('when', '-')}</b>\n"
                f"🕒 İade Talep Zamanı: <b>{req_time}</b>\n"
                f"📝 Sebep: {esc(reason)}",
                reply_markup=kb([[btn("✅ İade Et", f"rf:ok:{rid}"), btn("❌ Reddet", f"rf:no:{rid}")]])
            )
        except Exception:
            pass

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
        except Exception:
            pass

@user.callback_query(F.data == "don")
async def don(c: CallbackQuery, state: FSMContext):
    await state.set_state(Don.amount)
    await show(
        c,
        "💝 <b>BAĞIŞ YAP</b>\n━━━━━━━━━━━━━━\n🙏 Botu desteklemek için istediğin kadar ⭐ bağışlayabilirsin\n🌟 (1 - 10000)\n\n✍️ Miktarı yaz:",
        kb([[btn("❌ İptal", "menu")]])
    )

@user.message(Don.amount)
async def don_amount(m: Message, state: FSMContext):
    t = (m.text or "").strip()
    if not t.isdigit() or not (1 <= int(t) <= 10000):
        return await m.answer("⚠️ 1 ile 10000 arasında bir sayı gönder.")
    n = int(t)
    await state.clear()
    await m.answer_invoice(
        title="Bağış", description=f"{n} ⭐ bağış. Desteğin için teşekkürler! 💝",
        payload=f"don:{m.from_user.id}:{n}", currency="XTR",
        prices=[LabeledPrice(label="Bağış", amount=n)], provider_token=""
    )

@user.callback_query(F.data == "sup")
async def sup(c: CallbackQuery, state: FSMContext):
    await state.set_state(Sup.msg)
    await show(c, "🆘 Mesajını yaz, yetkililere iletilecek:", kb([[btn("❌ İptal", "menu")]]))

@user.message(Sup.msg)
async def sup_msg(m: Message, state: FSMContext):
    await state.clear()
    for a in ADMINS:
        try:
            await bot.send_message(
                a, f"🆘 <b>Destek</b> • {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n\n{esc(m.text or '[metin değil]')}",
                reply_markup=kb([[btn("✉️ Cevapla", f"rep:{m.from_user.id}")]])
            )
        except Exception:
            pass
    await m.answer("✅ Mesajın iletildi.", reply_markup=kb([HOME]))

# ---------------- user: deposit ----------------
@user.callback_query(F.data == "dep")
async def dep(c: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = []
    rate = await getf("stars_rate")
    cur = await gets("currency")
    t = "💰 <b>BAKİYE YÜKLE</b>\n━━━━━━━━━━━━━━\n"
    if (await gets("founder")).strip():
        rows.append([btn("⭐ Yıldız ile Yükle (kuruculara gönder)", "depgift")])
        t += f"⭐ Yıldız: 1 ⭐ = <b>{rate:g}{cur}</b> bakiye\n"
    if await gets("manual_on") == "1" and (await gets("iban")).strip():
        rows.append([btn("🏦 IBAN ile Yükle (havale/EFT)", "depiban")])
        t += f"🏦 IBAN: <b>+%{await getf('iban_bonus'):g} bonus</b> kazanırsın 🎁\n"
    if not rows:
        t += "⚠️ Şu an aktif bir yükleme yöntemi yok, destekle iletişime geç.\n"
    rows.append(HOME)
    await show(c, t + "━━━━━━━━━━━━━━", kb(rows))

@user.callback_query(F.data == "depiban")
async def depiban(c: CallbackQuery, state: FSMContext):
    if not (await gets("iban")).strip():
        return await show(
            c, "⚠️ IBAN şu an ayarlanmamış. Lütfen yıldız ile yükle veya destekle iletişime geç.",
            kb([[btn("⭐ Yıldız ile yükle", "depgift")], HOME])
        )
    await state.set_state(Dep.amount)
    mn, mx, cur = await getf("iban_min"), await getf("iban_max"), await gets("currency")
    await show(
        c,
        f"🏦 <b>IBAN İLE YÜKLE</b>\n━━━━━━━━━━━━━━\n💵 Tutar aralığı: <b>{mn:g}{cur} - {mx:g}{cur}</b>\n"
        f"🎁 Bonus: <b>+%{await getf('iban_bonus'):g}</b>\n━━━━━━━━━━━━━━\n✍️ Yüklemek istediğin tutarı yaz:",
        kb([[btn("❌ İptal", "menu")]])
    )

@user.callback_query(F.data == "depgift")
async def depgift(c: CallbackQuery, state: FSMContext):
    await state.clear()
    fo = (await gets("founder")).strip().lstrip("@")
    if not fo:
        return await show(c, "⚠️ Yıldız ile yükleme şu an ayarlanmamış. IBAN ile yükleyebilir veya destekle iletişime geçebilirsin.", kb([HOME]))
    rate = await getf("stars_rate")
    cur = await gets("currency")
    t = (
        f"⭐ <b>YILDIZ İLE YÜKLE</b>\n━━━━━━━━━━━━━━\n💱 1 ⭐ = <b>{rate:g}{cur}</b> bakiye\n\n"
        f"1️⃣ Aşağıdaki butondan <b>@{esc(fo)}</b> profiline git\n2️⃣ İstediğin kadar ⭐ gönder\n"
        "3️⃣ Geri dön, <b>Gönderdim</b> butonuna bas ve kaç ⭐ gönderdiğini yaz\n\n"
        "✅ Kurucu onaylayınca bakiyen yüklenir.\n━━━━━━━━━━━━━━"
    )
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
        if not await q("select 1 from payments where ref=?", (ref,), one=True):
            return ref

@user.message(Dep.gift)
async def dep_gift(m: Message, state: FSMContext):
    t = (m.text or "").strip().replace(".", "").replace(",", "")
    if not t.isdigit() or int(t) < 1:
        return await m.answer("⚠️ Geçerli bir sayı gönder (örn: 50).")
    n = int(t)
    await state.clear()
    rate = await getf("stars_rate")
    cur = await gets("currency")
    ref = await new_ref()
    amount = round(n * rate, 2)
    pid = await q("insert into payments(user_id,amount,status,created,ref,method,stars) values(?,?,?,?,?,?,?)",
                  (m.from_user.id, amount, "pending", int(time.time()), ref, "star", n))
    await m.answer(
        f"⭐ <b>YILDIZ BİLDİRİMİ ALINDI</b>\n━━━━━━━━━━━━━━\n⭐ {n} yıldız → <b>{amount:g}{cur}</b>\n"
        f"🔖 Referans: <code>{ref}</code>\n━━━━━━━━━━━━━━\n"
        "Kurucu yıldızı gördüğünde bakiyen yüklenir ⏳\n"
        "İstersen gönderdiğine dair ekran görüntüsü de ekleyebilirsin 👇",
        reply_markup=kb([[btn("📸 Ekran Görüntüsü Gönder", f"iproof:{pid}")], [btn("❌ İptal", f"icancel:{pid}")]])
    )
    await notify_payment(pid)

PAID_PING = set()

@user.message(Dep.amount)
async def dep_amount(m: Message, state: FSMContext):
    try:
        a = round(float((m.text or "").replace(",", ".")), 2)
    except ValueError:
        return await m.answer("⚠️ Sayı gönder (örn: 100).")
    mn, mx, cur = await getf("iban_min"), await getf("iban_max"), await gets("currency")
    if not (mn <= a <= mx):
        return await m.answer(f"⚠️ Tutar {mn:g}{cur} ile {mx:g}{cur} arasında olmalı.")
    await state.clear()
    while True:
        ref = "REF" + "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=6))
        if not await q("select 1 from payments where ref=?", (ref,), one=True):
            break
    pid = await q("insert into payments(user_id,amount,status,created,ref,method) values(?,?,?,?,?,?)",
                  (m.from_user.id, a, "pending", int(time.time()), ref, "iban"))
    ib = await getf("iban_bonus")
    credit = a * (1 + ib / 100)
    bank = (await gets("iban_bank")).strip()
    name = (await gets("iban_name")).strip()
    t = (
        "🏦 <b>IBAN İLE YÜKLEME</b>\n━━━━━━━━━━━━━━\n"
        + (f"🏛 Banka: <b>{esc(bank)}</b>\n" if bank else "")
        + (f"👤 Alıcı: <b>{esc(name)}</b>\n" if name else "")
        + f"💳 IBAN: <code>{esc((await gets('iban')).strip())}</code>\n"
        f"💵 Tutar: <b>{a:g}{cur}</b>\n"
        f"🔖 Açıklama (zorunlu): <code>{ref}</code>\n━━━━━━━━━━━━━━\n"
        f"🎁 Bonus %{ib:g} → bakiyene <b>{credit:.2f}{cur}</b> eklenecek\n\n"
        "⚠️ Havale/EFT <b>açıklama</b> kısmına sadece yukarıdaki referans kodunu yaz!\n"
        "Ödemeyi yaptıktan sonra aşağıdan bildir 👇"
    )
    await m.answer(t, reply_markup=kb([[btn("✅ Ödemeyi Yaptım", f"ipaid:{pid}")],
                                       [btn("📸 Dekont Gönder", f"iproof:{pid}")],
                                       [btn("❌ İptal", f"icancel:{pid}")]]))
    await notify_payment(pid)

async def own_pending(uid, pid):
    return await q("select * from payments where id=? and user_id=? and status='pending'", (pid, uid), one=True)

@user.callback_query(F.data.startswith("ipaid:"))
async def ipaid(c: CallbackQuery):
    pid = int(c.data[6:])
    p = await own_pending(c.from_user.id, pid)
    if not p:
        return await c.answer("Bu işlem artık geçerli değil.", show_alert=True)
    if pid in PAID_PING:
        return await c.answer("Zaten bildirildi, kontrol ediliyor ⏳", show_alert=True)
    PAID_PING.add(pid)
    await c.answer("Bildirildi ✅")
    await notify_payment(pid, "💬 Kullanıcı <b>ödemeyi yaptığını</b> bildirdi.")
    await send_receipt(c.from_user.id, pay_text(p, await gets('currency')), "wait",
                       note=f"📨 Ödemen kontrol ediliyor.\n🔖 Referans: <code>{p['ref']}</code>",
                       markup=kb([HOME]), ref_no=p["ref"] or f"TX-{pid:06d}")

@user.callback_query(F.data.startswith("iproof:"))
async def iproof(c: CallbackQuery, state: FSMContext):
    pid = int(c.data[7:])
    if not await own_pending(c.from_user.id, pid):
        return await c.answer("Bu işlem artık geçerli değil.", show_alert=True)
    await state.set_state(Dep.proof)
    await state.update_data(pid=pid)
    await c.answer()
    await c.message.answer("📸 Dekont ekran görüntüsünü <b>fotoğraf</b> olarak gönder:", reply_markup=kb([[btn("❌ İptal", "menu")]]))

@user.callback_query(F.data.startswith("icancel:"))
async def icancel(c: CallbackQuery, state: FSMContext):
    await q("update payments set status='cancel' where id=? and user_id=? and status='pending'", (int(c.data[8:]), c.from_user.id))
    await state.clear()
    await menu(c, c.from_user.id)

@user.message(Dep.proof)
async def dep_proof(m: Message, state: FSMContext):
    if not m.photo:
        return await m.answer("⚠️ Lütfen dekontu fotoğraf olarak gönder.")
    d = await state.get_data()
    await state.clear()
    p = await own_pending(m.from_user.id, d.get("pid"))
    if not p:
        return await m.answer("Bu işlem artık geçerli değil.", reply_markup=kb([HOME]))
    await q("update payments set file_id=? where id=?", (m.photo[-1].file_id, p["id"]))
    await notify_payment(p["id"], "📸 Kullanıcı <b>dekont gönderdi</b>.")
    await send_receipt(m.from_user.id, pay_text(p, await gets('currency')), "wait",
                       note=f"📨 Dekontun iletildi, onay bekleniyor.\n🔖 Referans: <code>{p['ref']}</code>",
                       markup=kb([HOME]), ref_no=p["ref"] or f"TX-{p['id']:06d}")

STATUS = {
    "done": ("✅", "ONAYLANDI / TAMAMLANDI"),
    "wait": ("🔄", "İŞLEMDE / İNCELENİYOR"),
    "cancel": ("❌", "İPTAL / REDDEDİLDİ"),
    "ban": ("🚫", "HESAP YASAKLI")
}

def _load_pil_font(size: int, bold: bool = False):
    from PIL import ImageFont
    paths = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/system/fonts/Roboto-Bold.ttf",
            "/system/fonts/DroidSans-Bold.ttf",
            "arialbd.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/system/fonts/Roboto-Regular.ttf",
            "/system/fonts/DroidSans.ttf",
            "arial.ttf",
        ]
    )
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size), True
            except Exception:
                pass
    try:
        return ImageFont.load_default(size), False
    except Exception:
        return ImageFont.load_default(), False

def _draw_barcode(draw, x0: int, y0: int, width: int, height: int, seed_str: str):
    rng = random.Random(seed_str)
    cx = x0
    while cx < x0 + width - 4:
        bw = rng.choice([2, 3, 5, 7])
        gw = rng.choice([2, 3, 4])
        if rng.random() > 0.14:
            draw.rectangle((cx, y0, min(x0 + width, cx + bw), y0 + height), fill=(30, 41, 59))
        cx += bw + gw

def _draw_sawtooth_bottom(draw, x0: int, x1: int, y_base: int, outer_bg):
    tooth_w = 24
    tooth_h = 14
    cx = x0
    while cx < x1:
        nx = min(x1, cx + tooth_w)
        mid = (cx + nx) // 2
        draw.polygon([(cx, y_base), (mid, y_base + tooth_h), (nx, y_base)], fill=outer_bg)
        draw.line([(cx, y_base), (mid, y_base + tooth_h), (nx, y_base)], fill=(203, 213, 225), width=2)
        cx = nx

def make_receipt(uname, amount, when, status, ref_no="DEKONT-000001", issuer_bot="SMM Finans Botu", uid_str="-"):
    """Gerçek banka/finans makbuzu görünümünde dekont PNG görseli üretir."""
    try:
        from PIL import Image, ImageDraw
        f_hdr, ok_hdr = _load_pil_font(30, True)
        f_sub, _ = _load_pil_font(20, False)
        f_sec, _ = _load_pil_font(22, True)
        f_lab, _ = _load_pil_font(21, False)
        f_val, _ = _load_pil_font(23, True)
        f_amt, _ = _load_pil_font(38, True)
        f_stamp, _ = _load_pil_font(21, True)
        f_small, _ = _load_pil_font(18, False)

        fix = (lambda t: t) if ok_hdr else (lambda t: t.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")))
        clean_user = "".join(ch for ch in str(uname) if ord(ch) < 0x250) or "Kullanici"
        clean_amt = str(amount).replace("⭐", "Yildiz")
        clean_bot = "".join(ch for ch in str(issuer_bot) if ord(ch) < 0x250) or "SMM Bot"

        accent = {
            "done": (4, 120, 87),
            "wait": (180, 83, 9),
            "cancel": (185, 28, 28),
            "ban": (127, 29, 29),
        }.get(status, (15, 41, 74))

        badge_bg = {
            "done": (236, 253, 245),
            "wait": (255, 251, 235),
            "cancel": (254, 242, 242),
            "ban": (254, 226, 226),
        }.get(status, (241, 245, 249))

        W, H = 960, 1280
        outer_bg = (17, 24, 39)
        slip_bg = (252, 253, 254)

        img = Image.new("RGB", (W, H), outer_bg)
        draw = ImageDraw.Draw(img)

        slip_l, slip_r = 48, W - 48
        slip_t, slip_b = 40, H - 56

        draw.rounded_rectangle((slip_l + 6, slip_t + 8, slip_r + 6, slip_b + 6), 16, fill=(6, 9, 17))
        draw.rounded_rectangle((slip_l, slip_t, slip_r, slip_b), 14, fill=slip_bg, outline=(203, 213, 225), width=2)

        # Üst kurumsal şerit
        draw.rounded_rectangle((slip_l + 2, slip_t + 2, slip_r - 2, slip_t + 108), 12, fill=(15, 41, 74))
        draw.rectangle((slip_l + 2, slip_t + 56, slip_r - 2, slip_t + 108), fill=(15, 41, 74))
        draw.line((slip_l + 2, slip_t + 108, slip_r - 2, slip_t + 108), fill=(217, 119, 6), width=4)

        draw.text((78, slip_t + 20), fix("ELEKTRONİK İŞLEM DEKONTU"), font=f_hdr, fill=(255, 255, 255))
        draw.text((78, slip_t + 62), fix(f"Düzenleyen: {clean_bot}  •  No: {ref_no}"), font=f_sub, fill=(147, 197, 253))

        y = slip_t + 130
        draw.text((78, y), fix("BAKİYE YÜKLEME MAKBUZU"), font=f_sec, fill=(15, 41, 74))
        st_label = fix(STATUS.get(status, ("", "İŞLEM"))[1])
        draw.rounded_rectangle((slip_r - 310, y - 6, slip_r - 76, y + 34), 8, fill=badge_bg, outline=accent, width=2)
        draw.text((slip_r - 292, y + 1), st_label, font=f_stamp, fill=accent)

        y += 52
        draw.line((74, y, slip_r - 74, y), fill=(226, 232, 240), width=2)

        # Tutar kutusu
        y += 18
        draw.rounded_rectangle((74, y, slip_r - 74, y + 106), 12, fill=(241, 245, 249), outline=(148, 163, 184), width=2)
        draw.text((98, y + 16), fix("İŞLEM TUTARI"), font=f_lab, fill=(71, 85, 105))
        draw.text((98, y + 52), fix("Elektronik Bakiye Yükleme Kaydı"), font=f_small, fill=(100, 116, 139))
        amt_txt = fix(clean_amt)
        bb_amt = draw.textbbox((0, 0), amt_txt, font=f_amt)
        draw.text((slip_r - 98 - (bb_amt[2] - bb_amt[0]), y + 30), amt_txt, font=f_amt, fill=(15, 41, 74))

        y += 128
        parts_dt = str(when).strip().split()
        date_str = parts_dt[0] if len(parts_dt) >= 1 else str(when)
        time_str = parts_dt[-1] if len(parts_dt) >= 2 else ""

        rows = [
            ("Düzenleyen Bot", clean_bot),
            ("Kullanıcı Adı", clean_user),
            ("Kullanıcı ID", str(uid_str)),
            ("İşlem Tarihi", date_str),
            ("İşlem Saati (SS:DD:SN)", time_str),
            ("Dekont / Referans No", str(ref_no)),
        ]
        for idx, (lab, val) in enumerate(rows):
            rh = 58
            if idx % 2 == 0:
                draw.rectangle((74, y - 4, slip_r - 74, y + rh - 6), fill=(248, 250, 252))
            draw.text((94, y + 6), fix(lab), font=f_lab, fill=(71, 85, 105))
            v_txt = fix(str(val))
            bb = draw.textbbox((0, 0), v_txt, font=f_val)
            draw.text((slip_r - 94 - (bb[2] - bb[0]), y + 5), v_txt, font=f_val, fill=(15, 41, 74))
            draw.line((74, y + rh - 6, slip_r - 74, y + rh - 6), fill=(226, 232, 240), width=1)
            y += rh

        y += 16
        _draw_barcode(draw, 94, y, slip_r - slip_l - 92, 56, f"{ref_no}-{uid_str}-{clean_user}")
        y += 68
        draw.text((94, y), fix(f"Belge No: {ref_no}  •  Saat Dilimi: UTC+{TZ_HOURS}"), font=f_small, fill=(100, 116, 139))
        y += 26
        draw.text((94, y), fix("Bu makbuz elektronik sistem verilerine göre üretilmiştir."), font=f_small, fill=(148, 163, 184))

        _draw_sawtooth_bottom(draw, slip_l + 10, slip_r - 10, slip_b - 4, outer_bg)

        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()
    except Exception as e:
        log.warning("dekont görseli üretilemedi: %s", e)
        return None

async def send_receipt(uid, amount, status, note="", markup=None, channel=False, ref_no=None):
    try:
        u = await q("select username,name from users where id=?", (uid,), one=True)
        uname = f"@{u['username']}" if u and u["username"] else (u["name"] if u and u["name"] else f"ID {uid}")
        now_dt = datetime.now(timezone.utc) + timedelta(hours=TZ_HOURS)
        when = now_dt.strftime("%d.%m.%Y  %H:%M:%S")
        doc_no = ref_no or f"DEK-{now_dt.strftime('%Y%m%d%H%M%S')}-{uid}"
        try:
            me = await bot.get_me()
            issuer_bot = f"@{me.username} ({me.full_name})" if me.username else (me.full_name or "SMM Bot")
        except Exception:
            issuer_bot = "SMM Bot"
        em, lab = STATUS[status]
        cap = (
            f"🧾 <b>ELEKTRONİK DEKONT</b>\n━━━━━━━━━━━━━━\n"
            f"🤖 Bot: <b>{esc(issuer_bot)}</b>\n"
            f"🔖 Dekont No: <code>{esc(doc_no)}</code>\n"
            f"👤 Kullanıcı: <b>{esc(uname)}</b> (<code>{uid}</code>)\n"
            f"💵 Tutar: <b>{esc(amount)}</b>\n"
            f"🕒 İşlem Zamanı: <b>{when}</b>\n━━━━━━━━━━━━━━\n"
            f"{em} Durum: <b>{lab}</b>"
        )
        img = await asyncio.to_thread(make_receipt, uname, amount, when, status, doc_no, issuer_bot, str(uid))
        async def out(chat, caption, mk=None):
            if img:
                await bot.send_photo(chat, BufferedInputFile(img, f"dekont_{doc_no}.png"), caption=caption, reply_markup=mk)
            else:
                await bot.send_message(chat, caption, reply_markup=mk)
        try:
            await out(uid, cap + (f"\n\n{note}" if note else ""), markup)
        except Exception as e:
            log.warning("dekont kullanıcıya gitmedi: %s", e)
        ch = (await gets("proof_channel")).strip()
        if channel and ch:
            try:
                await out(int(ch) if ch.lstrip("-").isdigit() else ch, cap)
            except Exception as e:
                log.warning("kanıt kanalına gitmedi: %s", e)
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
            try:
                await bot.send_message(u["ref_by"], f"🎉 Referans komisyonu: <b>{com:.2f}{await gets('currency')}</b>")
            except Exception:
                pass
    return bonus

# Telegram Stars ödeme
pay_router = Router()

@pay_router.pre_checkout_query()
async def pre_checkout(pq: PreCheckoutQuery):
    await pq.answer(ok=True)

@pay_router.message(F.successful_payment)
async def paid(m: Message):
    sp = m.successful_payment
    if sp.currency != "XTR":
        return
    cid = sp.telegram_payment_charge_id
    if sp.invoice_payload.startswith("don:"):
        if await q("select 1 from donations where charge=?", (cid,), one=True):
            return
        await q("insert into donations(user_id,stars,charge,created) values(?,?,?,?)",
                (m.from_user.id, sp.total_amount, cid, int(time.time())))
        await m.answer(f"💝 {sp.total_amount} ⭐ bağışın için çok teşekkürler!", reply_markup=kb([HOME]))
        for a in ADMINS:
            try:
                await bot.send_message(a, f"💝 <b>Bağış</b>\n👤 {esc(m.from_user.full_name)} (<code>{m.from_user.id}</code>)\n{sp.total_amount} ⭐")
            except Exception:
                pass
        ch = (await gets("don_channel")).strip()
        if ch:
            try:
                await bot.send_message(int(ch) if ch.lstrip("-").isdigit() else ch,
                                       f"💝 <b>{esc(m.from_user.full_name)}</b> {sp.total_amount} ⭐ bağış yaptı.\nDesteğiniz için çok teşekkürler! 🙏")
            except Exception as e:
                log.warning("bağış kanalına gönderilemedi: %s", e)
        return
    if await q("select 1 from payments where file_id=?", (cid,), one=True):
        return
    uid, stars = m.from_user.id, sp.total_amount
    credit = round(stars * await getf("stars_rate"), 4)
    cur = await gets("currency")
    ref_code = cid[-10:].upper() if cid else f"STR-{uid}"
    await q("insert into payments(user_id,amount,file_id,status,created,ref,method,stars) values(?,?,?,?,?,?,?,?)",
            (uid, credit, cid, "ok", int(time.time()), ref_code, "star", stars))
    bonus = await credit_deposit(uid, credit)
    note = f"✅ {stars} ⭐ alındı! <b>{credit:.2f}{cur}</b> bakiyen yüklendi." + (f" (+{bonus:.2f}{cur} bonus)" if bonus else "")
    await send_receipt(uid, f"{stars} ⭐ → {credit:.2f}{cur}", "done", note=note, markup=kb([HOME]), channel=True, ref_no=ref_code)
    for a in ADMINS:
        try:
            await bot.send_message(a, f"⭐ <b>Yıldız ödemesi</b>\n👤 {esc(m.from_user.full_name)} (<code>{uid}</code>)\n{stars} ⭐ → {credit:.2f}{cur}")
        except Exception:
            pass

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
    cap = (
        f"{'⭐ YILDIZ' if star else '💳 IBAN'} YÜKLEME #{pid}\n━━━━━━━━━━━━━━\n👤 {who}\n🆔 <code>{p['user_id']}</code>\n"
        f"💵 Tutar: <b>{amt}</b>\n🔖 Referans: <code>{p['ref'] or '-'}</code>\n🕒 {when}\n━━━━━━━━━━━━━━\n"
        f"{extra or default}\n\n{ask}"
    )
    cap = "<b>" + cap.split("\n", 1)[0] + "</b>\n" + cap.split("\n", 1)[1]
    mk = kb([[btn("✅ Geldi", f"pay:ok:{pid}"), btn("❌ Gelmedi", f"pay:no:{pid}")]])
    for a in ADMINS:
        try:
            if p["file_id"]:
                await bot.send_photo(a, p["file_id"], caption=cap, reply_markup=mk)
            else:
                await bot.send_message(a, cap, reply_markup=mk)
        except Exception:
            pass

# ---------------- background: order status ----------------
async def on_status(r, st, d):
    refund = 0
    if st in ("Canceled", "Cancelled", "Refunded", "Fail", "Failed"):
        refund = r["price"]
    elif st == "Partial":
        rem = int(float(d.get("remains") or 0))
        refund = round(r["price"] * rem / max(r["qty"], 1), 4)
    if refund > 0:
        await q("update users set balance=balance+?, spent=spent-? where id=?", (refund, refund, r["user_id"]))
    msg = f"{st_emoji(st)} <b>Sipariş #{r['id']}</b> durumu: <b>{st}</b>"
    if refund > 0:
        msg += f"\n💸 İade: {refund:.2f}{await gets('currency')}"
    try:
        await bot.send_message(r["user_id"], msg)
    except Exception:
        pass

async def status_loop():
    while True:
        try:
            rows = await q("select * from orders where provider_order is not null and status in ('Pending','In progress','Processing')", all=True)
            groups = {}
            for r in rows:
                groups.setdefault(r["api_id"], []).append(r)
            for aid, grp in groups.items():
                api_row = await q("select * from multi_apis where id=?", (aid,), one=True) if aid else None
                if aid and not api_row:
                    continue
                for i in range(0, len(grp), 50):
                    part = grp[i:i + 50]
                    ids = ",".join(str(r["provider_order"]) for r in part)
                    res = await (call_multi_api(api_row, action="status", orders=ids) if api_row else api(action="status", orders=ids))
                    if not isinstance(res, dict):
                        continue
                    for r in part:
                        d = res.get(str(r["provider_order"]))
                        if not isinstance(d, dict) or "status" not in d or d["status"] == r["status"]:
                            continue
                        await q("update orders set status=? where id=?", (d["status"], r["id"]))
                        await on_status(r, d["status"], d)
        except Exception as e:
            log.warning("status loop: %s", e)
        await asyncio.sleep(90)

# ---------------- admin ----------------
@admin.message(Command("admin"))
async def adm_cmd(m: Message, state: FSMContext):
    await state.clear()
    await adm_panel(m)

@admin.callback_query(F.data == "adm")
async def adm_cb(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await adm_panel(c)

async def adm_panel(ev):
    users = (await q("select count(*) from users", one=True))[0]
    orders = (await q("select count(*) from orders", one=True))[0]
    pend = (await q("select count(*) from payments where status='pending'", one=True))[0]
    main_dn, multi_dn = await down_ids()
    if await gets("api_url") and await gets("api_key"):
        api_ok = "🛠 BAKIMDA" if main_dn else "🟢 bağlı"
    else:
        api_ok = "🔴 API girilmedi (Ayarlar)"
    if multi_dn:
        api_ok += f" • ⚠️ {len(multi_dn)} çoklu API bakımda"
    txt = (
        f"🛠 <b>ADMİN PANELİ</b>\n━━━━━━━━━━━━━━\n👥 {users} kullanıcı  •  📦 {orders} sipariş\n"
        f"⏳ {pend} bekleyen ödeme\n🔌 Sağlayıcı: {api_ok}\n━━━━━━━━━━━━━━\nBir işlem seç 👇"
    )
    await show(ev, txt, kb([
        [btn("🔌 API Bağla (Site + Anahtar)", "apim")],
        [btn("📊 İstatistik", "stats"), btn("👥 Kullanıcı", "usr")],
        [btn("📢 Duyuru", "bc"), btn("📡 Kanallar", "chs")],
        [btn("🔄 Servisleri Çek", "sync"), btn("🗂 Kategoriler", "acat:0")],
        [btn("➕ Kategori Ekle", "aaddcat"), btn("➕ Servis Ekle", "aaddsrv")],
        [btn("🗑 Kategori Sil", "adelcat:0"), btn("🗑 Servis Sil", "adelsrv:0")],
        [btn("💳 Bekleyen Ödemeler", "pend"), btn("🎟 Promo Oluştur", "pro")],
        [btn("💝 Bağışlar", "dons"), btn("🤖 Klonlar", "clones_adm")],
        [btn("🔌 Çoklu API (1-4)", "mapi_menu"), btn("📥 Çoklu API Servis Çek", "mapi_pull_list")],
        [btn("➕ API'den Servis Ekle/Düzenle", "mapi_add_pick_api:0"), btn("📋 Kayıtlı Servisler", "mapi_db_srvs:0")],
        [btn("🔌 Ekstra API", "adm_eapis"), btn("🎯 Görevler", "adm_tasks")],
        [btn("📝 Servis Açıklamaları", "sdc:0"), btn("👑 Adminler", "adms")],
        [btn("⚙️ Ayarlar", "sets")], HOME
    ]))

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
    await show(
        c,
        f"📊 <b>İSTATİSTİK</b>\n━━━━━━━━━━━━━━\n👥 Kullanıcı: {users} (24s: +{new})\n📦 Sipariş: {orders}\n"
        f"💵 Satış: {rev:.2f}{cur}\n💳 Toplam yükleme: {dep:.2f}{cur}\n⏳ Bekleyen ödeme: {pend}\n💝 Toplam bağış: {don} ⭐",
        kb([BACK])
    )

@admin.callback_query(F.data == "apim")
async def apim(c: CallbackQuery, state: FSMContext):
    await state.clear()
    url, key = await gets("api_url"), await gets("api_key")
    n = (await q("select count(*) from services", one=True))[0]
    down, why = await api_down_info("main")
    st = API_STATE.get("main")
    if not url or not key:
        status = "⚪ Ayarlanmadı"
    elif down:
        status = f"🛠 <b>BAKIMDA</b> — {esc(why)}"
    elif st and st["checked"]:
        status = f"🟢 <b>Çalışıyor</b> (son kontrol {clock(st['checked'])})"
    else:
        status = "🟡 Henüz kontrol edilmedi"
    manual = await gets("api_maint") == "1"
    t = (
        "🔌 <b>API BAĞLANTISI</b>\n━━━━━━━━━━━━━━\n"
        f"🔗 Site: <code>{short(url, 40)}</code>\n🔑 Anahtar: <code>{(key[:4] + '••••') if key else '—'}</code>\n"
        f"📦 Çekilmiş servis: <b>{n}</b>\n🔌 Durum: {status}\n━━━━━━━━━━━━━━\n"
        "🤖 Bot API'yi düzenli kontrol eder. API <b>bakıma girerse</b> kullanıcılara otomatik <i>\"API bakımı devam ediyor\"</i> ekranı gösterilir, "
        "API düzelince ekran kendiliğinden açılır.\n"
        "🛠 <b>Manuel bakım modu</b> ile bakımı sen de elle açıp kapatabilirsin.\n━━━━━━━━━━━━━━\n"
        "ℹ️ Sağlayıcının API adresi genelde şöyledir:\n<code>https://site.com/api/v2</code>"
    )
    await show(c, t, kb([[btn("🔗 Site Adresi (URL)", "set:api_url"), btn("🔑 Anahtar (Key)", "set:api_key")],
                         [btn("🧪 Bağlantıyı Test Et", "apitest"), btn("🔄 Servisleri Çek", "sync")],
                         [btn(f"🛠 Manuel Bakım: {'🔴 AÇIK' if manual else '🟢 kapalı'}", "apimt"), btn("🔎 Şimdi Kontrol Et", "apichk")],
                         [btn("📝 Bakım Mesajı", "set:api_maint_msg")], BACK]))

@admin.callback_query(F.data == "apimt")
async def apimt(c: CallbackQuery, state: FSMContext):
    new = "0" if await gets("api_maint") == "1" else "1"
    await sets("api_maint", new)
    if new == "0":
        await maint_notify_users_if_clear()
    await c.answer("Bakım modu " + ("AÇILDI: kullanıcılar 'API bakımı' ekranı görüyor." if new == "1" else "KAPATILDI."), show_alert=True)
    await apim(c, state)

@admin.callback_query(F.data == "apichk")
async def apichk(c: CallbackQuery, state: FSMContext):
    await c.answer("Kontrol ediliyor...")
    ok, why = await probe_api(await gets("api_url"), await gets("api_key"))
    if ok is None:
        return await c.answer("Önce API adresi ve anahtarını gir.", show_alert=True)
    await api_mark("main", ok, why, force=True)
    await apim(c, state)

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
    if not rows:
        t += "\nHenüz bağış yok 🌱"
    for r in rows:
        d = time.strftime("%d.%m %H:%M", time.localtime(r["created"]))
        t += f"💖 <b>{esc(r['name'] or '?')}</b> — {r['stars']} ⭐  <i>{d}</i>\n"
    await show(c, t, kb([BACK]))

# --- settings
SHORT = {
    "api_url": "🔗 API URL", "api_key": "🔑 API Key", "markup": "📈 Kâr %", "usd_rate": "💱 Kur",
    "currency": "💲 Simge", "stars_rate": "⭐ Yıldız kuru",
    "bonus": "🎁 Bonus %", "min_deposit": "📉 Min yükleme", "ref_percent": "👥 Referans %",
    "don_channel": "💝 Bağış kanalı", "proof_channel": "🧾 Kanıt kanalı",
    "founder": "👑 Kurucu", "iban": "💳 IBAN", "iban_name": "👤 Alıcı adı", "iban_bank": "🏛 Banka", "iban_min": "📉 Min tutar",
    "iban_max": "📈 Max tutar", "iban_bonus": "🎁 IBAN bonusu %", "pay_info": "🏦 Ödeme bilgisi", "welcome": "👋 Karşılama",
    "ai_api_key": "🤖 Yapay Zeka Key", "ai_model": "🧠 Yapay Zeka Model",
    "clone_price": "🤖 Klon Ücreti", "clone_days": "⏳ Klon Gün",
    "puan_chat": "💬 /puan Chat ID", "puan_max": "🎲 Max Puan",
    "puan_zero_pct": "0️⃣ 0 İhtimali %", "puan_cd": "⏱ Bekleme (sn)", "puan_tl_rate": "💱 1 Puan TL", "order_note": "📌 Sipariş notu", "api_maint_msg": "🛠 Bakım mesajı", "api_check_sec": "⏱ API kontrol (sn)"
}
SECTIONS = [
    ("🔌 Sağlayıcı API", ["api_url", "api_key", "api_maint_msg", "api_check_sec"]),
    ("💹 Fiyatlandırma", ["markup", "usd_rate", "currency"]),
    ("⭐ Yıldız / Bakiye", ["founder", "stars_rate", "bonus"]),
    ("🏦 IBAN", ["iban", "iban_name", "iban_bank", "iban_min", "iban_max", "iban_bonus"]),
    ("🤖 Klon & /puan Sistemi", ["clone_price", "clone_days", "puan_chat", "puan_max", "puan_zero_pct", "puan_cd", "puan_tl_rate"]),
    ("🤖 Yapay Zeka", ["ai_api_key", "ai_model"]),
    ("🧩 Diğer", ["ref_percent", "don_channel", "proof_channel", "welcome", "order_note"]),
]

def short(v, n=28):
    return (esc(v[:n]) + ("…" if len(v) > n else "")) if v else "—"

@admin.callback_query(F.data == "sets")
async def sets_menu(c: CallbackQuery):
    g = {k: await gets(k) for k in LABELS}
    if g["api_key"]:
        g["api_key"] = g["api_key"][:4] + "••••"
    if g["ai_api_key"]:
        g["ai_api_key"] = g["ai_api_key"][:4] + "••••"
    t = "⚙️ <b>AYARLAR</b>\n━━━━━━━━━━━━━━\n"
    rows = []
    for title, keys in SECTIONS:
        t += f"\n<b>{title}</b>\n"
        for k in keys:
            t += f"  {SHORT[k]}: <code>{short(g[k])}</code>\n"
        btns = [btn(SHORT[k], f"set:{k}") for k in keys]
        rows += [btns[i:i + 2] for i in range(0, len(btns), 2)]
    mt = await gets("maintenance") == "1"
    mo = await gets("manual_on") == "1"
    cf = await gets("clone_free") == "1"
    t += "\n━━━━━━━━━━━━━━\nDeğiştirmek istediğine dokun 👇"
    rows.append([
        btn(f"🛠 Bakım: {'🔴 AÇIK' if mt else '🟢 kapalı'}", "tog:maintenance"),
        btn(f"🏦 IBAN: {'🟢 AÇIK' if mo else '⚪ kapalı'}", "tog:manual_on")
    ])
    rows.append([btn(f"🤖 Klon Modu: {'🟢 ÜCRETSİZ' if cf else '💳 ÜCRETLİ'}", "tog:clone_free")])
    rows.append(BACK)
    await show(c, t, kb(rows))

@admin.callback_query(F.data.startswith("tog:"))
async def tog(c: CallbackQuery):
    k = c.data[4:]
    if k in ("maintenance", "manual_on", "clone_free"):
        await sets(k, "0" if await gets(k) == "1" else "1")
    await sets_menu(c)

@admin.callback_query(F.data.startswith("set:"))
async def set_ask(c: CallbackQuery, state: FSMContext):
    k = c.data[4:]
    await state.set_state(Adm.setval)
    await state.update_data(k=k)
    back = "apim" if k in ("api_url", "api_key") else "sets"
    await show(c, f"✏️ <b>{LABELS[k]}</b> için yeni değeri gönder:", kb([[btn("❌ İptal", back)]]))

@admin.message(Adm.setval)
async def set_val(m: Message, state: FSMContext):
    d = await state.get_data()
    k = d["k"]
    v = (m.text or "").strip()
    if k in NUMERIC:
        try:
            float(v.replace(",", "."))
        except ValueError:
            return await m.answer("⚠️ Sayı gönder.")
        v = v.replace(",", ".")
    await sets(k, v)
    await state.clear()
    if k in ("api_key", "ai_api_key"):
        try:
            await m.delete()
        except Exception:
            pass
    is_api = k in ("api_url", "api_key")
    await m.answer(
        "✅ Kaydedildi." + ("\n🧪 Şimdi bağlantıyı test edebilirsin." if is_api else ""),
        reply_markup=kb([[btn("🔌 API Menüsü", "apim")] if is_api else [btn("⚙️ Ayarlar", "sets")], BACK])
    )

# --- services
# ================= ADMİN YÖNETİMİ + SERVİS AÇIKLAMALARI (v39) =================
class AdmMgr(StatesGroup):
    add = State()

class SrvDesc(StatesGroup):
    text = State()

@admin.callback_query(F.data == "adms")
async def adms(c: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = await q("select a.id, a.created, u.username, u.name from admins a left join users u on u.id=a.id order by a.created", all=True)
    t = (
        "👑 <b>ADMİN YÖNETİMİ</b>\n━━━━━━━━━━━━━━\n"
        "ℹ️ <b>Admin</b>, botta /admin yazıp paneli kullanabilen kişidir. Sipariş, ödeme ve destek bildirimleri tüm adminlere gider.\n"
        "👑 <b>Ana yönetici</b> dosyadaki ADMIN_IDS ile belirlenir, kaldırılamaz ve sadece ana yönetici admin ekleyip çıkarabilir.\n"
        "━━━━━━━━━━━━━━\n"
    )
    for o in sorted(OWNERS):
        t += f"👑 <code>{o}</code> — Ana yönetici\n"
    for r in rows:
        who = esc(r["name"] or "-") + (f" @{r['username']}" if r["username"] else "")
        t += f"🛡 <code>{r['id']}</code> — {who}\n"
    if not rows:
        t += "🛡 Ek admin yok.\n"
    krows = []
    if c.from_user.id in OWNERS:
        krows.append([btn("➕ Admin Ekle", "admadd")])
        krows += [[btn(f"🗑 Kaldır: {r['id']}", f"admdel:{r['id']}")] for r in rows]
    krows.append(BACK)
    await show(c, t, kb(krows))

@admin.callback_query(F.data == "admadd")
async def adm_add(c: CallbackQuery, state: FSMContext):
    if c.from_user.id not in OWNERS:
        return await c.answer("Sadece ana yönetici admin ekleyebilir.", show_alert=True)
    await state.set_state(AdmMgr.add)
    await show(
        c,
        "➕ <b>ADMİN EKLE</b>\n━━━━━━━━━━━━━━\n✍️ Yeni adminin <b>Telegram ID</b> numarasını yaz.\n\n"
        "💡 ID'yi öğrenmek için kişi @userinfobot'a /start yazabilir.\n"
        "🔎 Botu daha önce kullanmış birinin <b>@kullanıcıadı</b> ile de ekleyebilirsin.",
        kb([[btn("❌ İptal", "adms")]]),
    )

@admin.message(AdmMgr.add)
async def adm_add_save(m: Message, state: FSMContext):
    if m.from_user.id not in OWNERS:
        await state.clear()
        return await m.answer("Sadece ana yönetici admin ekleyebilir.")
    t = (m.text or "").strip()
    uid = None
    if t.isdigit():
        uid = int(t)
    elif t.startswith("@"):
        r = await q("select id from users where lower(username)=?", (t[1:].lower(),), one=True)
        uid = r["id"] if r else None
    if not uid:
        return await m.answer("⚠️ Geçerli bir ID yaz (veya botu kullanmış birinin @kullanıcıadı).")
    if uid in ADMINS:
        return await m.answer("ℹ️ Bu kişi zaten admin.", reply_markup=kb([[btn("👑 Adminler", "adms")]]))
    await q("insert or ignore into admins(id, added_by, created) values(?,?,?)", (uid, m.from_user.id, int(time.time())))
    ADMINS.add(uid)
    await state.clear()
    warn = ""
    try:
        await bot.send_message(uid, "🛡 <b>Admin yapıldın!</b>\n━━━━━━━━━━━━━━\nArtık botta /admin yazarak yönetim paneline girebilirsin.")
    except Exception:
        warn = "\n⚠️ Kişiye bildirim gitmedi (botu henüz başlatmamış olabilir). Ona /start yazmasını söyle."
    await m.answer(f"✅ <code>{uid}</code> admin yapıldı.{warn}", reply_markup=kb([[btn("👑 Adminler", "adms")], BACK]))

@admin.callback_query(F.data.startswith("admdel:"))
async def adm_del(c: CallbackQuery):
    if c.from_user.id not in OWNERS:
        return await c.answer("Sadece ana yönetici admin kaldırabilir.", show_alert=True)
    uid = int(c.data.split(":")[1])
    if uid in OWNERS:
        return await c.answer("Ana yönetici kaldırılamaz.", show_alert=True)
    await show(c, f"🗑 <code>{uid}</code> adminlikten kaldırılsın mı?",
               kb([[btn("🗑 Evet, Kaldır", f"admdel2:{uid}"), btn("❌ Vazgeç", "adms")]]))

@admin.callback_query(F.data.startswith("admdel2:"))
async def adm_del2(c: CallbackQuery, state: FSMContext):
    if c.from_user.id not in OWNERS:
        return await c.answer("Sadece ana yönetici admin kaldırabilir.", show_alert=True)
    uid = int(c.data.split(":")[1])
    if uid in OWNERS:
        return await c.answer("Ana yönetici kaldırılamaz.", show_alert=True)
    await q("delete from admins where id=?", (uid,))
    ADMINS.discard(uid)
    try:
        await bot.send_message(uid, "ℹ️ Admin yetkin kaldırıldı.")
    except Exception:
        pass
    await c.answer("Kaldırıldı.")
    await adms(c, state)

# --- servis açıklamaları
async def sd_cat_list():
    return [r["category"] for r in await q("select distinct category from services order by category", all=True)]

@admin.callback_query(F.data.startswith("sdc:"))
async def sd_cats(c: CallbackQuery, state: FSMContext):
    await state.clear()
    page = int(c.data[4:])
    cs = await q("select category, count(*) n, sum(case when coalesce(descr,'')<>'' then 1 else 0 end) d "
                 "from services group by category order by category", all=True)
    head = (
        "📝 <b>SERVİS AÇIKLAMALARI</b>\n━━━━━━━━━━━━━━\n"
        "ℹ️ Açıklama, kullanıcı bir servise girince <b>Açıklama</b> bölümünde görünür (hız, garanti, başlangıç süresi gibi).\n"
        "🔄 <b>Servisleri Çek</b> yapınca sağlayıcının açıklaması otomatik gelir; sen elle yazarsan <b>senin yazdığın korunur</b>.\n"
        "━━━━━━━━━━━━━━\n📂 Bir kategori seç 👇"
    )
    if not cs:
        return await show(c, head + "\n\n📭 Henüz servis yok. Önce Servisleri Çek.", kb([BACK]))
    chunk = cs[page * PER:(page + 1) * PER]
    rows = [[btn(f"📂 {r['category'][:28]} • 📝{r['d'] or 0}/{r['n']}", f"sdk:{page * PER + i}:0")] for i, r in enumerate(chunk)]
    nav = []
    if page > 0:
        nav.append(btn("⬅️", f"sdc:{page - 1}"))
    if (page + 1) * PER < len(cs):
        nav.append(btn("➡️", f"sdc:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append(BACK)
    await show(c, head, kb(rows))

@admin.callback_query(F.data.startswith("sdk:"))
async def sd_services(c: CallbackQuery):
    _, i, p = c.data.split(":")
    i, p = int(i), int(p)
    cs = await sd_cat_list()
    if i >= len(cs):
        return await show(c, "Kategori bulunamadı.", kb([[btn("⬅️ Kategoriler", "sdc:0")]]))
    ss = await q("select id, name, descr from services where category=? order by id", (cs[i],), all=True)
    chunk = ss[p * PER:(p + 1) * PER]
    rows = [[btn(f"{'📝' if (s['descr'] or '').strip() else '▫️'} {s['name'][:34]}", f"sds:{s['id']}")] for s in chunk]
    nav = []
    if p > 0:
        nav.append(btn("⬅️", f"sdk:{i}:{p - 1}"))
    if (p + 1) * PER < len(ss):
        nav.append(btn("➡️", f"sdk:{i}:{p + 1}"))
    if nav:
        rows.append(nav)
    rows.append([btn("⬅️ Kategoriler", "sdc:0")])
    await show(c, f"📂 <b>{esc(cs[i])}</b>\n📝 = açıklaması var  •  ▫️ = boş\n━━━━━━━━━━━━━━\nBir servis seç 👇", kb(rows))

async def sd_card(sid):
    s = await q("select * from services where id=?", (sid,), one=True)
    if not s:
        return "Servis bulunamadı.", kb([[btn("⬅️ Kategoriler", "sdc:0")]])
    d = (s["descr"] or "").strip()
    src = "✍️ elle yazıldı (Servis Çek değiştirmez)" if s["descr_custom"] else "🔄 sağlayıcıdan geliyor"
    cats = await sd_cat_list()
    back = f"sdk:{cats.index(s['category']) if s['category'] in cats else 0}:0"
    t = (
        f"📝 <b>{esc(s['name'])}</b>\n🆔 <code>{s['id']}</code>\n━━━━━━━━━━━━━━\n"
        + (f"{esc(d[:1500])}\n" if d else "▫️ <i>Açıklama yok</i>\n")
        + f"━━━━━━━━━━━━━━\n🔖 Kaynak: {src}"
    )
    return t, kb([[btn("✏️ Açıklamayı Düzenle", f"sde:{sid}")],
                  [btn("🧹 Temizle", f"sdx:{sid}"), btn("🔄 Sağlayıcıya Bırak", f"sdr:{sid}")],
                  [btn("⬅️ Servisler", back)]])

@admin.callback_query(F.data.startswith("sds:"))
async def sd_open(c: CallbackQuery, state: FSMContext):
    await state.clear()
    t, k = await sd_card(int(c.data[4:]))
    await show(c, t, k)

@admin.callback_query(F.data.startswith("sde:"))
async def sd_edit(c: CallbackQuery, state: FSMContext):
    sid = int(c.data[4:])
    await state.set_state(SrvDesc.text)
    await state.update_data(sid=sid)
    await show(c, "✏️ <b>Yeni açıklamayı</b> yaz.\n💡 Örnek: <i>Başlangıç: 0-1 saat • Hız: günde 10K • 30 gün garantili</i>\n(En fazla 1500 karakter)",
               kb([[btn("❌ İptal", f"sds:{sid}")]]))

@admin.message(SrvDesc.text)
async def sd_save(m: Message, state: FSMContext):
    sid = (await state.get_data()).get("sid")
    txt = (m.text or "").strip()
    if not txt:
        return await m.answer("⚠️ Bir açıklama yaz.")
    await q("update services set descr=?, descr_custom=1 where id=?", (txt[:1500], sid))
    await state.clear()
    t, k = await sd_card(sid)
    await m.answer("✅ Açıklama kaydedildi.\n\n" + t, reply_markup=k)

@admin.callback_query(F.data.startswith("sdx:"))
async def sd_clear(c: CallbackQuery):
    sid = int(c.data[4:])
    await q("update services set descr='', descr_custom=1 where id=?", (sid,))
    await c.answer("Açıklama temizlendi.")
    t, k = await sd_card(sid)
    await show(c, t, k)

@admin.callback_query(F.data.startswith("sdr:"))
async def sd_reset(c: CallbackQuery):
    sid = int(c.data[4:])
    await q("update services set descr_custom=0 where id=?", (sid,))
    await c.answer("Bir sonraki Servis Çek'te sağlayıcının açıklaması gelecek.", show_alert=True)
    t, k = await sd_card(sid)
    await show(c, t, k)

@admin.callback_query(F.data == "sync")
async def sync(c: CallbackQuery):
    await c.answer("Çekiliyor...")
    try:
        r = await api(action="services")
        if not isinstance(r, list):
            raise Exception(str(r)[:200])
        data = []
        for s in r:
            ds = str(s.get("description") or s.get("desc") or "").strip()
            data.append((int(s["service"]), s["name"], s.get("category") or "Diğer", float(s["rate"]),
                         int(float(s["min"])), int(float(s["max"])), ds))
        async with aiosqlite.connect(DB) as db:
            await db.executemany(
                "insert into services(id,name,category,rate,min,max,descr) values(?,?,?,?,?,?,?) "
                "on conflict(id) do update set name=excluded.name, category=excluded.category, rate=excluded.rate, "
                "min=excluded.min, max=excluded.max, "
                "descr=case when services.descr_custom=1 then services.descr else excluded.descr end", data)
            await db.commit()
        with_desc = sum(1 for x in data if x[6])
        await show(c, f"✅ {len(r)} servis güncellendi.\n📝 Açıklaması olan: <b>{with_desc}</b>\n✏️ Elle yazdığın açıklamalar korundu.",
                   kb([[btn("📝 Servis Açıklamaları", "sdc:0")], BACK]))
    except Exception as e:
        await show(c, f"❌ Hata: {esc(str(e))}\n\nAPI URL ve Key ayarlarını kontrol et.", kb([BACK]))

@admin.callback_query(F.data.startswith("acat:"))
async def acat(c: CallbackQuery):
    page = int(c.data[5:])
    cs = [r for r in await q("select category, max(active) a from services group by category order by category", all=True)]
    chunk = cs[page * PER:(page + 1) * PER]
    rows = [[btn(f"{'✅' if r['a'] else '❌'} {r['category'][:36]}", f"atg:{page*PER+i}:{page}")] for i, r in enumerate(chunk)]
    nav = []
    if page > 0:
        nav.append(btn("⬅️", f"acat:{page-1}"))
    if (page + 1) * PER < len(cs):
        nav.append(btn("➡️", f"acat:{page+1}"))
    if nav:
        rows.append(nav)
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
    if page > 0:
        nav.append(btn("⬅️", f"adelcat:{page-1}"))
    if (page + 1) * PER < len(cs):
        nav.append(btn("➡️", f"adelcat:{page+1}"))
    if nav:
        rows.append(nav)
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
        if page > 0:
            nav.append(btn("⬅️", f"adelsrv:{page-1}"))
        if (page + 1) * PER < len(ss):
            nav.append(btn("➡️", f"adelsrv:{page+1}"))
        if nav:
            rows.append(nav)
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
    ex = await q("select id from services where category=?", (cat_name,), one=True)
    if ex:
        await q("update services set active=1 where category=?", (cat_name,))
    else:
        row_min = await q("select coalesce(min(id), 0) from services", one=True)
        new_id = (row_min[0] if row_min and row_min[0] < 0 else 0) - 1
        await q("insert into services(id,name,category,rate,min,max,active) values(?,?,?,?,?,?,1)",
                (new_id, f"{cat_name} — Varsayılan Servis", cat_name, 10.0, 10, 10000))
    await m.answer(f"✅ <b>{esc(cat_name)}</b> kategorisi eklendi ve aktif edildi.", reply_markup=kb([BACK]))

@admin.callback_query(F.data == "aaddsrv")
async def aaddsrv(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.addsrv)
    t = (
        "➕ <b>Yeni Servis Ekle</b>\n━━━━━━━━━━━━━━\n"
        "Şu formatta tek mesaj gönder:\n"
        "<code>Kategori | Servis Adı | 1K Fiyat | Min | Max</code>\n\n"
        "Örnek:\n<code>TikTok İzlenme | Hızlı İzlenme | 5.5 | 50 | 100000</code>"
    )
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
    if not u:
        return "Kullanıcı bulunamadı.", kb([BACK])
    n = (await q("select count(*) from orders where user_id=?", (uid,), one=True))[0]
    pts = (u["points"] if "points" in u.keys() else 0) or 0
    t = (
        f"👤 <b>{esc(u['name'] or '')}</b> @{u['username'] or '-'}\n🆔 <code>{uid}</code>\n💰 {u['balance']:.2f}  •  ⭐ Puan: {pts:g}\n"
        f"🧾 Harcanan: {u['spent']:.2f}\n📦 Sipariş: {n}\n🚫 Ban: {'evet' if u['banned'] else 'hayır'}"
    )
    return t, kb([[btn("✅ Banı Kaldır" if u["banned"] else "🚫 Banla", f"ub:{uid}:{0 if u['banned'] else 1}"),
                   btn("💰 Bakiye", f"ubal:{uid}")], [btn("✉️ Mesaj", f"rep:{uid}")], BACK])

@admin.message(Adm.uid)
async def usr_id(m: Message, state: FSMContext):
    await state.clear()
    if not (m.text or "").strip().isdigit():
        return await m.answer("⚠️ Sayısal ID gönder.", reply_markup=kb([BACK]))
    t, k = await user_card(int(m.text))
    await m.answer(t, reply_markup=k)

@admin.callback_query(F.data.startswith("ub:"))
async def ub(c: CallbackQuery):
    _, uid, v = c.data.split(":")
    await q("update users set banned=? where id=?", (int(v), int(uid)))
    t, k = await user_card(int(uid))
    await show(c, t, k)

@admin.callback_query(F.data.startswith("ubal:"))
async def ubal(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.bal)
    await state.update_data(uid=int(c.data[5:]))
    await show(c, "💰 Eklenecek tutarı yaz (çıkarmak için - ile, örn: -50):", kb([BACK]))

@admin.message(Adm.bal)
async def bal_val(m: Message, state: FSMContext):
    d = await state.get_data()
    try:
        a = float((m.text or "").replace(",", "."))
    except ValueError:
        return await m.answer("⚠️ Sayı gönder.")
    await state.clear()
    await q("update users set balance=balance+? where id=?", (a, d["uid"]))
    t, k = await user_card(d["uid"])
    await m.answer("✅ Güncellendi.\n\n" + t, reply_markup=k)

@admin.callback_query(F.data.startswith("rep:"))
async def rep(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.reply)
    await state.update_data(uid=int(c.data[4:]))
    await show(c, "✉️ Kullanıcıya gönderilecek mesajı yaz:", kb([BACK]))

@admin.message(Adm.reply)
async def rep_send(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    try:
        await bot.send_message(d["uid"], f"📩 <b>Yetkili mesajı:</b>\n\n{esc(m.text or '')}")
        await m.answer("✅ Gönderildi.", reply_markup=kb([BACK]))
    except Exception:
        await m.answer("❌ Gönderilemedi (kullanıcı botu engellemiş olabilir).", reply_markup=kb([BACK]))

# --- broadcast (Üstte Başlık + Duyuru)
@admin.callback_query(F.data == "bc")
async def bc(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.bctitle)
    await show(c, "📢 <b>Duyuru Başlığını</b> gönder (ör: <code>DUYURU</code> veya <code>ÖNEMLİ GÜNCELLEME</code>):", kb([BACK]))

@admin.message(Adm.bctitle)
async def bc_title_step(m: Message, state: FSMContext):
    title = (m.text or "DUYURU").strip().upper()
    await state.update_data(bctitle=title)
    await state.set_state(Adm.bc)
    await m.answer(f"📣 Başlık: <b>{esc(title)}</b>\n\nŞimdi duyuru içeriğini gönder (HTML kullanabilirsin):", reply_markup=kb([BACK]))

@admin.message(Adm.bc)
async def bc_text(m: Message, state: FSMContext):
    d = await state.get_data()
    title = d.get("bctitle", "DUYURU")
    body = m.html_text or m.text or ""
    full_msg = f"📣 <b>═══ {esc(title)} ═══</b> 📣\n\n{body}"
    await state.update_data(text=full_msg)
    await m.answer(f"Önizleme:\n\n{full_msg}\n\nGönderilsin mi?",
                   reply_markup=kb([[btn("✅ Gönder", "bcok"), btn("❌ İptal", "adm")]]))

@admin.callback_query(F.data == "bcok")
async def bc_ok(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    if not d.get("text"):
        return await adm_panel(c)
    await show(c, "⏳ Gönderiliyor...")
    ok = fail = 0
    for u in await q("select id from users where banned=0", all=True):
        try:
            await bot.send_message(u["id"], d["text"])
            ok += 1
        except Exception:
            fail += 1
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
    await q("delete from channels where id=?", (int(c.data[4:]),))
    await chs(c)

@admin.callback_query(F.data == "cha")
async def cha(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.chan)
    await show(c, "Herkese açık kanal: <code>@kanaladi</code>\nÖzel kanal: <code>-100123456789 https://t.me/+davetlinki</code>", kb([BACK]))

@admin.message(Adm.chan)
async def chan_add(m: Message, state: FSMContext):
    parts = (m.text or "").split()
    if not parts:
        return await m.answer("⚠️ Geçersiz.")
    chat = parts[0]
    url = parts[1] if len(parts) > 1 else f"https://t.me/{chat.lstrip('@')}"
    try:
        await bot.get_chat(int(chat) if chat.lstrip("-").isdigit() else chat)
    except Exception:
        return await m.answer("❌ Kanal bulunamadı. Botu kanala yönetici olarak eklediğinden emin ol.")
    await q("insert into channels(chat,url) values(?,?)", (chat, url))
    await state.clear()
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
    if not rows:
        return await show(c, "Bekleyen ödeme yok.", kb([BACK]))
    await c.answer()
    for r in rows:
        await notify_payment(r["id"])

@admin.callback_query(F.data.startswith("pay:"))
async def pay(c: CallbackQuery):
    _, act, pid = c.data.split(":")
    pid = int(pid)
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
                       note=msg, channel=(st == "ok"), ref_no=p["ref"] or f"TX-{pid:06d}")
    tag = "✅ BAKİYE GELDİ - YÜKLENDİ" if st == "ok" else "❌ GELMEDİ - REDDEDİLDİ"
    try:
        if c.message.photo:
            await c.message.edit_caption(caption=(c.message.html_text or "") + f"\n\n{tag}")
        else:
            await c.message.edit_text((c.message.html_text or "") + f"\n\n{tag}")
    except Exception:
        pass
    await c.answer("Tamam")

@admin.callback_query(F.data.startswith("rf:"))
async def rf_act(c: CallbackQuery):
    _, act, rid = c.data.split(":")
    rid = int(rid)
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
        except Exception:
            pass
    else:
        await q("update refunds set status='rejected' where id=?", (rid,))
        await show(c, f"❌ İade #{rid} reddedildi.")
        try:
            await bot.send_message(r["user_id"], f"❌ <b>#{r['order_id']}</b> numaralı sipariş için iade talebin reddedildi.")
        except Exception:
            pass

# --- çoklu api & görevler
@admin.callback_query(F.data == "adm_eapis")
async def adm_eapis(c: CallbackQuery):
    rows_db = await q("select * from extra_apis order by id desc", all=True)
    rows = [[btn(f"🗑 {r['name']} ({r['api_url'][:22]})", f"del_eapi:{r['id']}")] for r in rows_db]
    rows += [[btn("➕ Yeni API Ekle", "add_eapi")], BACK]
    await show(c, "🔌 <b>ÇOKLU API SAĞLAYICILARI</b>\n━━━━━━━━━━━━━━\nEkstra SMM API sağlayıcılarını buradan ekleyip silebilirsin:", kb(rows))

@admin.callback_query(F.data.startswith("del_eapi:"))
async def del_eapi(c: CallbackQuery):
    await q("delete from extra_apis where id=?", (int(c.data.split(":")[1]),))
    await adm_eapis(c)

@admin.callback_query(F.data == "add_eapi")
async def add_eapi(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.addapi)
    await show(c, "➕ <b>Yeni API Ekle</b>\nFormat: <code>API Adı | API URL | API Key</code>\nÖrnek: <code>MedyaPanel | https://site.com/api/v2 | xyz123</code>", kb([BACK]))

@admin.message(Adm.addapi)
async def add_eapi_save(m: Message, state: FSMContext):
    parts = [p.strip() for p in (m.text or "").split("|")]
    if len(parts) != 3:
        return await m.answer("❌ Format: <code>API Adı | API URL | API Key</code>")
    await q("insert into extra_apis(name,api_url,api_key) values(?,?,?)", (parts[0], parts[1], parts[2]))
    await state.clear()
    await m.answer(f"✅ <b>{esc(parts[0])}</b> API sağlayıcısı eklendi.", reply_markup=kb([[btn("🔌 Çoklu API", "adm_eapis")], BACK]))

@admin.callback_query(F.data == "adm_tasks")
async def adm_tasks(c: CallbackQuery):
    rows_db = await q("select * from tasks order by id desc", all=True)
    rows = [[btn(f"🗑 {r['title'][:25]} (+{r['reward']:g}P)", f"del_task:{r['id']}")] for r in rows_db]
    rows += [[btn("➕ Yeni Görev Ekle", "add_task")], BACK]
    await show(c, "🎯 <b>GÖREV YÖNETİMİ</b>\n━━━━━━━━━━━━━━\nTürler: <code>join_channel</code> (Kanala Katılma), <code>order_count</code> (İşlem Sayısı), <code>custom</code> (Genel)", kb(rows))

@admin.callback_query(F.data.startswith("del_task:"))
async def del_task(c: CallbackQuery):
    await q("delete from tasks where id=?", (int(c.data.split(":")[1]),))
    await adm_tasks(c)

@admin.callback_query(F.data == "add_task")
async def add_task(c: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.addtask)
    await show(c, "➕ <b>Yeni Görev Ekle</b>\nFormat: <code>Başlık | Açıklama | Tür | Hedef(@kanal veya sayı) | Puan</code>\nÖrnek: <code>Kanala Katıl | @kanal katıl puan kap | join_channel | @kanal | 10</code>", kb([BACK]))

@admin.message(Adm.addtask)
async def add_task_save(m: Message, state: FSMContext):
    parts = [p.strip() for p in (m.text or "").split("|")]
    if len(parts) != 5:
        return await m.answer("❌ Format: <code>Başlık | Açıklama | Tür | Hedef | Puan</code>")
    try:
        rew = float(parts[4].replace(",", "."))
    except ValueError:
        return await m.answer("❌ Puan sayısal olmalıdır.")
    await q("insert into tasks(title,description,task_type,target,reward) values(?,?,?,?,?)",
            (parts[0], parts[1], parts[2], parts[3], rew))
    await state.clear()
    await m.answer(f"✅ <b>{esc(parts[0])}</b> görevi (+{rew:g} Puan) eklendi.", reply_markup=kb([[btn("🎯 Görevler", "adm_tasks")], BACK]))

# ============ ADMIN & ÇOKLU API YÖNETİMİ ============
async def render_admin_panel(ev):
    apis = await q("SELECT * FROM multi_apis ORDER BY slot_no ASC, id ASC", all_rows=True)
    srv_cnt = (await q("SELECT COUNT(*) FROM services", one=True))[0]
    ord_cnt = (await q("SELECT COUNT(*) FROM orders", one=True))[0]
    txt = (
        f"🛠 <b>ADMIN PANELİ (v36)</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"🔌 Çoklu API: <b>{len(apis)}/{MAX_MULTI_APIS}</b> • 🛍 Servis: <b>{srv_cnt}</b> • 📦 Sipariş: <b>{ord_cnt}</b>\n"
        f"━━━━━━━━━━━━━━"
    )
    rows = [
        [btn("🔌 Çoklu API Menüsü", "mapi_menu"), btn("📥 Çoklu API Servis Çek", "mapi_pull_list")],
        [btn("➕ API'den Servis Ekle (Düzenle)", "mapi_add_pick_api:0")],
        [btn("📋 Kayıtlı Servisleri Gör", "mapi_db_srvs:0")],
        HOME,
    ]
    await show(ev, txt, kb(rows))


@admin.callback_query(F.data == "mapi_menu")
async def cb_mapi_menu(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await renumber_api_slots()
    apis = await q("SELECT * FROM multi_apis ORDER BY slot_no ASC, id ASC", all_rows=True)
    lines = [
        f"🔌 <b>ÇOKLU API YÖNETİMİ (Max {MAX_MULTI_APIS})</b>",
        "━━━━━━━━━━━━━━",
    ]
    kb_rows: List[List[InlineKeyboardButton]] = []
    if not apis:
        lines.append("Henüz API eklenmemiş.")
    else:
        for idx, a in enumerate(apis, start=1):
            st = "🟢" if a["active"] else "🔴"
            lines.append(f"<b>{idx}.</b> {st} <b>{esc(a['name'])}</b>\n    <code>{esc(a['api_url'])}</code>")
            kb_rows.append([
                btn(f"{idx}. {a['name'][:18]}", f"mapi_detail:{a['id']}"),
                btn("📥 Servis Çek", f"mapi_pull_one:{a['id']}"),
                btn("🗑", f"mapi_del:{a['id']}"),
            ])
    if len(apis) < MAX_MULTI_APIS:
        kb_rows.append([btn(f"➕ API Ekle ({len(apis)}/{MAX_MULTI_APIS})", "mapi_add_ask")])
    else:
        lines.append(f"\n⚠️ En fazla <b>{MAX_MULTI_APIS}</b> API ekleyebilirsiniz.")
    kb_rows.append([btn("📥 Çoklu API Servis Çek", "mapi_pull_list")])
    kb_rows.append(BACK)
    await show(c, "\n".join(lines), kb(kb_rows))


@admin.callback_query(F.data == "mapi_add_ask")
async def cb_mapi_add_ask(c: CallbackQuery, state: FSMContext):
    await renumber_api_slots()
    cnt = (await q("SELECT COUNT(*) FROM multi_apis", one=True))[0]
    if cnt >= MAX_MULTI_APIS:
        return await c.answer(f"❌ En fazla {MAX_MULTI_APIS} API ekleyebilirsiniz!", show_alert=True)
    await state.set_state(MultiApiFSM.add_api)
    txt = (
        f"➕ <b>Yeni API Ekle ({cnt + 1}/{MAX_MULTI_APIS})</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"Format: <code>API Adı | API URL | API Key</code>\n"
        f"Örnek:\n<code>Panel1 | https://ornekpanel.com/api/v2 | abc123apiKey</code>"
    )
    await show(c, txt, kb([[btn("❌ İptal", "mapi_menu")]]))


@admin.message(MultiApiFSM.add_api)
async def fsm_mapi_add_save(m: Message, state: FSMContext):
    await renumber_api_slots()
    cnt = (await q("SELECT COUNT(*) FROM multi_apis", one=True))[0]
    if cnt >= MAX_MULTI_APIS:
        await state.clear()
        return await m.answer(f"❌ En fazla {MAX_MULTI_APIS} API ekleyebilirsiniz.", reply_markup=kb([[btn("🔌 Çoklu API", "mapi_menu")]]))
    parts = [p.strip() for p in (m.text or "").split("|")]
    if len(parts) != 3 or not parts[0] or not parts[1] or not parts[2]:
        return await m.answer("❌ Hatalı format! Şu şekilde girin:\n<code>API Adı | API URL | API Key</code>")
    name, url, key = parts[0], parts[1], parts[2]
    slot_no = cnt + 1
    await q(
        "INSERT INTO multi_apis(slot_no, name, api_url, api_key, active) VALUES(?, ?, ?, ?, 1)",
        (slot_no, name, url, key),
    )
    await state.clear()
    try:
        await m.delete()
    except Exception:
        pass
    await m.answer(
        f"✅ <b>{slot_no}. API Eklendi:</b> <b>{esc(name)}</b>",
        reply_markup=kb([[btn("🔌 Çoklu API Menüsü", "mapi_menu")], BACK]),
    )


@admin.callback_query(F.data.startswith("mapi_del:"))
async def cb_mapi_del(c: CallbackQuery):
    aid = int(c.data.split(":")[1])
    await q("DELETE FROM multi_apis WHERE id=?", (aid,))
    FETCHED_API_SERVICES.pop(aid, None)
    await renumber_api_slots()
    await c.answer("🗑 API silindi.", show_alert=True)
    await cb_mapi_menu(c, None)


@admin.callback_query(F.data.startswith("mapi_detail:"))
async def cb_mapi_detail(c: CallbackQuery):
    aid = int(c.data.split(":")[1])
    a = await q("SELECT * FROM multi_apis WHERE id=?", (aid,), one=True)
    if not a:
        return await c.answer("API bulunamadı.", show_alert=True)
    masked_key = f"{a['api_key'][:4]}••••" if a["api_key"] else "—"
    cached_n = len(FETCHED_API_SERVICES.get(aid, []))
    txt = (
        f"🔌 <b>API #{a['slot_no']} — {esc(a['name'])}</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"🔗 URL: <code>{esc(a['api_url'])}</code>\n"
        f"🔑 Key: <code>{esc(masked_key)}</code>\n"
        f"📥 Çekilmiş Servis: <b>{cached_n}</b>\n"
        f"━━━━━━━━━━━━━━"
    )
    await show(
        c,
        txt,
        kb([
            [btn("📥 Bu API'den Servis Çek", f"mapi_pull_one:{aid}")],
            [btn("➕ Bu API'den Servis Seç/Düzenle", f"mapi_pick_srv:{aid}:0")],
            [btn("⬅️ Çoklu API Menüsü", "mapi_menu")],
        ]),
    )


# ============ ÇOKLU API SERVİS ÇEK (1, 2, 3 GÖRÜNÜMÜ) ============
@admin.callback_query(F.data == "mapi_pull_list")
async def cb_mapi_pull_list(c: CallbackQuery):
    await renumber_api_slots()
    apis = await q("SELECT * FROM multi_apis ORDER BY slot_no ASC, id ASC", all_rows=True)
    if not apis:
        return await show(
            c,
            "⚠️ <b>Kayıtlı API bulunamadı!</b>\nÖnce en fazla 4 API ekleyebilirsiniz.",
            kb([[btn("➕ API Ekle", "mapi_add_ask")], BACK]),
        )
    lines = [
        f"📥 <b>ÇOKLU API SERVİS ÇEK (Max {MAX_MULTI_APIS} API)</b>",
        "━━━━━━━━━━━━━━",
        "Servislerini çekmek istediğiniz API'yi seçin:\n",
    ]
    kb_rows: List[List[InlineKeyboardButton]] = []
    for idx, a in enumerate(apis[:MAX_MULTI_APIS], start=1):
        cached = len(FETCHED_API_SERVICES.get(a["id"], []))
        lines.append(f"<b>{idx}.</b> <b>{esc(a['name'])}</b>  <i>(Çekili: {cached})</i>")
        kb_rows.append([btn(f"{idx}. {a['name']} — Servis Çek", f"mapi_pull_one:{a['id']}")])
    kb_rows.append([btn("⬅️ Çoklu API Menüsü", "mapi_menu"), btn("🛠 Admin", "adm")])
    await show(c, "\n".join(lines), kb(kb_rows))


@admin.callback_query(F.data.startswith("mapi_pull_one:"))
async def cb_mapi_pull_one(c: CallbackQuery):
    aid = int(c.data.split(":")[1])
    a = await q("SELECT * FROM multi_apis WHERE id=?", (aid,), one=True)
    if not a:
        return await c.answer("❌ API bulunamadı.", show_alert=True)
    await c.answer(f"{a['slot_no']}. API'den servisler çekiliyor...")
    try:
        srvs = await fetch_services_from_api(a)
        FETCHED_API_SERVICES[aid] = srvs
        synced = 0
        for s in srvs:
            ex = await q(
                "SELECT id FROM services WHERE api_id=? AND remote_service_id=?",
                (aid, s["remote_id"]),
                one=True,
            )
            if ex:
                await q(
                    "UPDATE services SET name=?, category=?, rate=?, min=?, max=?, active=1, "
                    "descr=CASE WHEN descr_custom=1 THEN descr ELSE ? END WHERE id=?",
                    (s["name"], s["category"], s["rate"], s["min"], s["max"], s.get("descr", ""), ex["id"]),
                )
            else:
                await q(
                    "INSERT INTO services(id, api_id, remote_service_id, name, category, rate, min, max, active, descr) VALUES(?,?,?,?,?,?,?,?,1,?) "
                    "ON CONFLICT(id) DO UPDATE SET name=excluded.name, category=excluded.category, rate=excluded.rate, min=excluded.min, max=excluded.max, active=1, "
                    "descr=CASE WHEN services.descr_custom=1 THEN services.descr ELSE excluded.descr END",
                    (multi_sid(aid, s["remote_id"]), aid, s["remote_id"], s["name"], s["category"], s["rate"], s["min"], s["max"], s.get("descr", "")),
                )
            synced += 1
        txt = (
            f"✅ <b>{a['slot_no']}. API ({esc(a['name'])}) Servisleri Çekildi!</b>\n"
            f"━━━━━━━━━━━━━━\n"
            f"📦 Gelen Servis: <b>{len(srvs)}</b>\n"
            f"💾 Senkronize Edilen: <b>{synced}</b>\n"
            f"━━━━━━━━━━━━━━"
        )
        await show(
            c,
            txt,
            kb([
                [btn("➕ Bu API'den Servis Seç & Düzenle", f"mapi_pick_srv:{aid}:0")],
                [btn("📥 API Listesine Dön", "mapi_pull_list")],
                BACK,
            ]),
        )
    except Exception as ex:
        await show(
            c,
            f"❌ <b>{a['slot_no']}. API ({esc(a['name'])}) Servis Çekme Hatası:</b>\n<code>{esc(str(ex)[:300])}</code>",
            kb([[btn("📥 API Listesine Dön", "mapi_pull_list")], BACK]),
        )


# ============ SERVİS EKLE: API SEÇİMİ -> SERVİS SEÇİMİ -> İSİM / FİYAT DÜZENLEME ============
@admin.callback_query(F.data.startswith("mapi_add_pick_api:"))
async def cb_add_pick_api(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await renumber_api_slots()
    apis = await q("SELECT * FROM multi_apis ORDER BY slot_no ASC, id ASC", all_rows=True)
    if not apis:
        return await show(
            c,
            "⚠️ Önce bir API eklemelisiniz.",
            kb([[btn("➕ API Ekle", "mapi_add_ask")], BACK]),
        )
    lines = [
        "➕ <b>SERVİS EKLE — 1. ADIM: API SEÇİN</b>",
        "━━━━━━━━━━━━━━",
        "Servislerini görmek ve düzenlemek istediğiniz API'yi seçin:\n",
    ]
    kb_rows: List[List[InlineKeyboardButton]] = []
    for idx, a in enumerate(apis[:MAX_MULTI_APIS], start=1):
        lines.append(f"<b>{idx}.</b> <b>{esc(a['name'])}</b>")
        kb_rows.append([btn(f"{idx}. {a['name']}", f"mapi_pick_srv:{a['id']}:0")])
    kb_rows.append(BACK)
    await show(c, "\n".join(lines), kb(kb_rows))


@admin.callback_query(F.data.startswith("mapi_pick_srv:"))
async def cb_pick_api_service(c: CallbackQuery, state: FSMContext):
    await state.clear()
    _, aid_s, page_s = c.data.split(":")
    aid, page = int(aid_s), int(page_s)
    a = await q("SELECT * FROM multi_apis WHERE id=?", (aid,), one=True)
    if not a:
        return await c.answer("❌ API bulunamadı.", show_alert=True)

    srvs = FETCHED_API_SERVICES.get(aid)
    if not srvs:
        await c.answer("API servisleri yükleniyor...")
        try:
            srvs = await fetch_services_from_api(a)
            FETCHED_API_SERVICES[aid] = srvs
        except Exception as ex:
            return await show(
                c,
                f"❌ API servisleri alınamadı:\n<code>{esc(str(ex)[:250])}</code>",
                kb([[btn("⬅️ API Seçimine Dön", "mapi_add_pick_api:0")], BACK]),
            )

    if not srvs:
        return await show(
            c,
            f"⚠️ <b>{esc(a['name'])}</b> içinde servis bulunamadı.",
            kb([[btn("⬅️ API Seçimine Dön", "mapi_add_pick_api:0")], BACK]),
        )

    chunk = srvs[page * PER:(page + 1) * PER]
    cur = await gets("currency") or "₺"
    kb_rows: List[List[InlineKeyboardButton]] = []
    for s in chunk:
        lbl = f"ID:{s['remote_id']} | {s['name'][:22]} ({s['rate']:.2f}{cur})"
        kb_rows.append([btn(lbl, f"mapi_draft_srv:{aid}:{s['idx']}")])

    nav = []
    if page > 0:
        nav.append(btn("⬅️ Önceki", f"mapi_pick_srv:{aid}:{page - 1}"))
    if (page + 1) * PER < len(srvs):
        nav.append(btn("Sonraki ➡️", f"mapi_pick_srv:{aid}:{page + 1}"))
    if nav:
        kb_rows.append(nav)
    kb_rows.append([btn("⬅️ API Seç", "mapi_add_pick_api:0"), btn("🛠 Admin", "adm")])

    txt = (
        f"➕ <b>SERVİS EKLE — 2. ADIM: SERVİS SEÇİN</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"🔌 API: <b>{a['slot_no']}. {esc(a['name'])}</b> (Toplam: {len(srvs)} servis)\n"
        f"Düzenleyip eklemek istediğiniz servisi seçin:"
    )
    await show(c, txt, kb(kb_rows))


async def render_draft_editor(ev, state: FSMContext):
    d = await state.get_data()
    cur = await gets("currency") or "₺"
    txt = (
        f"✏️ <b>SERVİS DÜZENLE & KAYDET</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"🔌 API: <b>{esc(d.get('api_name'))}</b> (Uzak ID: <code>{d.get('remote_id')}</code>)\n"
        f"🏷 Servis İsmi: <b>{esc(d.get('name'))}</b>\n"
        f"📂 Kategori: <b>{esc(d.get('category'))}</b>\n"
        f"💵 1K Fiyat (Ham): <b>{float(d.get('rate', 0)):.2f}{esc(cur)}</b>\n"
        f"📉 Min / 📈 Max: <b>{d.get('min')}</b> / <b>{d.get('max')}</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"İstediğiniz alanı değiştirip <b>Kaydet</b>'e basın:"
    )
    markup = kb([
        [btn("✏️ Servis İsmini Değiştir", "mapi_ed_name"), btn("💵 Fiyatı Değiştir", "mapi_ed_price")],
        [btn("📂 Kategoriyi Değiştir", "mapi_ed_cat"), btn("🔢 Min / Max Değiştir", "mapi_ed_mm")],
        [btn("✅ Düzenlenmiş Servisi Kaydet", "mapi_save_draft")],
        [btn("⬅️ Servis Listesi", f"mapi_pick_srv:{d.get('api_id')}:0"), btn("❌ İptal", "adm")],
    ])
    await show(ev, txt, markup)


@admin.callback_query(F.data.startswith("mapi_draft_srv:"))
async def cb_draft_service(c: CallbackQuery, state: FSMContext):
    _, aid_s, idx_s = c.data.split(":")
    aid, idx = int(aid_s), int(idx_s)
    a = await q("SELECT * FROM multi_apis WHERE id=?", (aid,), one=True)
    srvs = FETCHED_API_SERVICES.get(aid, [])
    if not a or idx >= len(srvs):
        return await c.answer("❌ Servis kaydı bulunamadı.", show_alert=True)
    s = srvs[idx]
    await state.update_data(
        api_id=aid,
        api_name=a["name"],
        remote_id=s["remote_id"],
        name=s["name"],
        category=s["category"],
        rate=float(s["rate"]),
        min=int(s["min"]),
        max=int(s["max"]),
    )
    await render_draft_editor(c, state)


@admin.callback_query(F.data == "mapi_ed_name")
async def cb_ed_name(c: CallbackQuery, state: FSMContext):
    await state.set_state(MultiApiFSM.edit_name)
    await show(c, "✏️ Yeni <b>servis ismini</b> yazıp gönderin:", kb([[btn("⬅️ Düzenlemeye Dön", "mapi_back_draft")]]))


@admin.message(MultiApiFSM.edit_name)
async def fsm_ed_name(m: Message, state: FSMContext):
    new_name = (m.text or "").strip()
    if not new_name:
        return await m.answer("⚠️ Servis ismi boş olamaz.")
    await state.update_data(name=new_name)
    await render_draft_editor(m, state)


@admin.callback_query(F.data == "mapi_ed_price")
async def cb_ed_price(c: CallbackQuery, state: FSMContext):
    await state.set_state(MultiApiFSM.edit_price)
    await show(c, "💵 Yeni <b>1000 adet (1K) fiyatını</b> sayı olarak gönderin (örn: <code>24.50</code>):", kb([[btn("⬅️ Düzenlemeye Dön", "mapi_back_draft")]]))


@admin.message(MultiApiFSM.edit_price)
async def fsm_ed_price(m: Message, state: FSMContext):
    raw = (m.text or "").strip().replace(",", ".")
    try:
        new_rate = float(raw)
        if new_rate < 0:
            raise ValueError
    except ValueError:
        return await m.answer("⚠️ Geçerli pozitif bir fiyat girin.")
    await state.update_data(rate=new_rate)
    await render_draft_editor(m, state)


@admin.callback_query(F.data == "mapi_ed_cat")
async def cb_ed_cat(c: CallbackQuery, state: FSMContext):
    await state.set_state(MultiApiFSM.edit_category)
    await show(c, "📂 Yeni <b>kategori adını</b> yazıp gönderin:", kb([[btn("⬅️ Düzenlemeye Dön", "mapi_back_draft")]]))


@admin.message(MultiApiFSM.edit_category)
async def fsm_ed_cat(m: Message, state: FSMContext):
    new_cat = (m.text or "").strip()
    if not new_cat:
        return await m.answer("⚠️ Kategori adı boş olamaz.")
    await state.update_data(category=new_cat)
    await render_draft_editor(m, state)


@admin.callback_query(F.data == "mapi_ed_mm")
async def cb_ed_minmax(c: CallbackQuery, state: FSMContext):
    await state.set_state(MultiApiFSM.edit_minmax)
    await show(c, "🔢 Yeni <b>Min | Max</b> değerlerini gönderin (örn: <code>50 | 25000</code>):", kb([[btn("⬅️ Düzenlemeye Dön", "mapi_back_draft")]]))


@admin.message(MultiApiFSM.edit_minmax)
async def fsm_ed_minmax(m: Message, state: FSMContext):
    parts = [p.strip() for p in (m.text or "").split("|")]
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return await m.answer("⚠️ Format: <code>Min | Max</code> (Örn: <code>50 | 25000</code>)")
    mn_v, mx_v = int(parts[0]), int(parts[1])
    if mn_v <= 0 or mx_v < mn_v:
        return await m.answer("⚠️ Max değeri Min değerinden büyük veya eşit olmalıdır.")
    await state.update_data(min=mn_v, max=mx_v)
    await render_draft_editor(m, state)


@admin.callback_query(F.data == "mapi_back_draft")
async def cb_back_draft(c: CallbackQuery, state: FSMContext):
    await render_draft_editor(c, state)


@admin.callback_query(F.data == "mapi_save_draft")
async def cb_save_draft(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    if not d or "name" not in d:
        return await c.answer("❌ Düzenleme verisi bulunamadı.", show_alert=True)
    await state.clear()
    new_id = multi_sid(d["api_id"], d["remote_id"])
    await q(
        "INSERT INTO services(id, api_id, remote_service_id, name, category, rate, min, max, active) VALUES(?,?,?,?,?,?,?,?,1) "
        "ON CONFLICT(id) DO UPDATE SET name=excluded.name, category=excluded.category, rate=excluded.rate, min=excluded.min, max=excluded.max, active=1",
        (
            new_id,
            int(d["api_id"]),
            int(d["remote_id"]),
            str(d["name"]),
            str(d["category"]),
            float(d["rate"]),
            int(d["min"]),
            int(d["max"]),
        ),
    )
    cur = await gets("currency") or "₺"
    txt = (
        f"✅ <b>Düzenlenmiş Servis Kaydedildi (#{new_id})!</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"🔌 API: <b>{esc(d['api_name'])}</b>\n"
        f"🏷 İsim: <b>{esc(d['name'])}</b>\n"
        f"📂 Kategori: <b>{esc(d['category'])}</b>\n"
        f"💵 1K Fiyat: <b>{float(d['rate']):.2f}{esc(cur)}</b>\n"
        f"🔢 Min/Max: <b>{d['min']}</b> / <b>{d['max']}</b>\n"
        f"━━━━━━━━━━━━━━"
    )
    await show(
        c,
        txt,
        kb([
            [btn("➕ Başka Servis Ekle", "mapi_add_pick_api:0")],
            [btn("📋 Kayıtlı Servisler", "mapi_db_srvs:0")],
            BACK,
        ]),
    )


@admin.callback_query(F.data.startswith("mapi_db_srvs:"))
async def cb_db_services(c: CallbackQuery):
    page = int(c.data.split(":")[1])
    srvs = await q("SELECT * FROM services ORDER BY id DESC", all_rows=True)
    if not srvs:
        return await show(c, "📭 Kayıtlı servis yok.", kb([[btn("➕ API'den Servis Ekle", "mapi_add_pick_api:0")], BACK]))
    chunk = srvs[page * PER:(page + 1) * PER]
    cur = await gets("currency") or "₺"
    lines = ["📋 <b>KAYITLI SERVİSLER</b>", "━━━━━━━━━━━━━━"]
    kb_rows: List[List[InlineKeyboardButton]] = []
    for s in chunk:
        lines.append(f"• <b>#{s['id']}</b> {esc(s['name'])} ({float(s['rate']):.2f}{esc(cur)}/1K) [API:{s['api_id'] or '-'}]")
        kb_rows.append([btn(f"🗑 Sil #{s['id']} — {s['name'][:24]}", f"mapi_del_srv:{s['id']}:{page}")])
    nav = []
    if page > 0:
        nav.append(btn("⬅️", f"mapi_db_srvs:{page - 1}"))
    if (page + 1) * PER < len(srvs):
        nav.append(btn("➡️", f"mapi_db_srvs:{page + 1}"))
    if nav:
        kb_rows.append(nav)
    kb_rows.append(BACK)
    await show(c, "\n".join(lines), kb(kb_rows))


@admin.callback_query(F.data.startswith("mapi_del_srv:"))
async def cb_del_db_srv(c: CallbackQuery):
    _, sid_s, page_s = c.data.split(":")
    await q("DELETE FROM services WHERE id=?", (int(sid_s),))
    await c.answer("🗑 Servis silindi.")
    c.data = f"mapi_db_srvs:{page_s}"
    await cb_db_services(c)


# ---------------- klon sistemi & dekont ----------------
_CLONE_TEMPLATE = '"""\nTELEGRAM SMM BOT - TEK DOSYA\n=============================\nKURULUM:\n 1) Aşağıdaki BOT_TOKEN ve ADMIN_IDS satırlarını doldur.\n      - Token: Telegram\'da @BotFather -> /newbot\n      - ID:    Telegram\'da @userinfobot -> /start\n 2) Python 3.10+ kurulu olmalı. Bu dosyaya çift tıkla (veya: python bot.py).\n    Gerekli kütüphaneler ilk açılışta OTOMATİK kurulur.\n 3) Botta /admin yaz -> Ayarlar -> API URL / API Key gir -> Servisleri Çek.\n 4) Zorunlu kanal için: Admin -> Kanallar (botu kanala yönetici yap).\nVeriler bot.db dosyasında tutulur (yedek için kopyala).\n"""\n\n# ============ AYARLAR (SADECE BURAYI DOLDUR) ============\nBOT_TOKEN = "9104393171:AAGTzd8cDaHO1yCgc3ITEbAOR3wYJ_9CXLA"\nADMIN_IDS = [9023491465]          # birden fazla: [111, 222]\nAI_API_KEY = ""                   # İsteğe bağlı yapay zeka API anahtarı (Admin -> Ayarlar\'dan da girilebilir)\n# ========================================================\n\nimport sys, subprocess, importlib\n\ndef _ensure(pkgs):\n    for mod, pip_name in pkgs:\n        try:\n            importlib.import_module(mod)\n        except ImportError:\n            print(f"{pip_name} kuruluyor...")\n            subprocess.check_call([sys.executable, "-m", "pip", "install", pip_name])\n\n_ensure([("aiogram", "aiogram>=3.7,<4"), ("aiosqlite", "aiosqlite"), ("aiohttp", "aiohttp")])\ntry:\n    _ensure([("PIL", "Pillow")])   # dekont görseli için (kurulamazsa dekont yazı olarak gider)\nexcept Exception:\n    print("Pillow kurulamadı: dekont görsel yerine yazı olarak gönderilecek.")\n\nimport asyncio, os, random, time, logging, html, traceback, io\nfrom datetime import datetime, timezone, timedelta\nimport aiosqlite, aiohttp\nfrom aiogram import Bot, Dispatcher, F, Router, BaseMiddleware\nfrom aiogram.filters import CommandStart, Command, CommandObject\nfrom aiogram.fsm.context import FSMContext\nfrom aiogram.fsm.state import State, StatesGroup\nfrom aiogram.fsm.storage.memory import MemoryStorage\nfrom aiogram.types import (Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,\n                           LabeledPrice, PreCheckoutQuery, ErrorEvent, BufferedInputFile)\nfrom aiogram.client.default import DefaultBotProperties\nfrom aiogram.enums import ParseMode\n\nlogging.basicConfig(level=logging.INFO)\nlog = logging.getLogger("smm")\n\nTOKEN = BOT_TOKEN\nADMINS = set(ADMIN_IDS)\nDB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")\nPER = 8\nTZ_HOURS = 3         # saat dilimi (Türkiye = 3)\nCAP = {}\nbot = Bot(TOKEN if ":" in TOKEN else "0:placeholder", default=DefaultBotProperties(parse_mode=ParseMode.HTML))\n\nDEFAULTS = {\n    "api_url": "", "api_key": "", "markup": "30", "usd_rate": "1",\n    "min_deposit": "10", "bonus": "0", "currency": "₺", "maintenance": "0",\n    "pay_info": "Ödeme bilgilerini admin panelden ayarlayın.",\n    "stars_rate": "1.5",\n    "founder": "",\n}\nLABELS = {\n    "api_url": "API URL", "api_key": "API Key", "markup": "Kâr marjı %", "usd_rate": "Kur çarpanı",\n    "min_deposit": "Min. yükleme", "bonus": "Yükleme bonusu %",\n    "pay_info": "Ödeme bilgisi", "currency": "Para birimi simgesi",\n    "stars_rate": "1 ⭐ kaç bakiye",\n    "founder": "Kurucu kullanıcı adı (@...)",\n}\nNUMERIC = {"markup", "usd_rate", "min_deposit", "bonus", "stars_rate"}\n\nSHORT = {"api_url": "🔗 API URL", "api_key": "🔑 API Key", "markup": "📈 Kâr %", "usd_rate": "💱 Kur",\n         "currency": "💲 Simge", "stars_rate": "⭐ Yıldız kuru",\n         "bonus": "🎁 Bonus %", "min_deposit": "📉 Min yükleme",\n         "founder": "👑 Kurucu", "pay_info": "🏦 Ödeme bilgisi"}\nSECTIONS = [\n    ("🔌 Sağlayıcı API", ["api_url", "api_key"]),\n    ("💹 Fiyatlandırma", ["markup", "usd_rate", "currency"]),\n    ("⭐ Yıldız / Bakiye", ["founder", "stars_rate", "bonus"]),\n]\n\n# ---------------- DB ----------------\nasync def q(sql, args=(), one=False, all=False, rc=False):\n    async with aiosqlite.connect(DB) as db:\n        db.row_factory = aiosqlite.Row\n        cur = await db.execute(sql, args)\n        await db.commit()\n        if one: return await cur.fetchone()\n        if all: return await cur.fetchall()\n        return cur.rowcount if rc else cur.lastrowid\n\nasync def init_db():\n    stm = [\n        "create table if not exists users(id integer primary key, username text, name text, balance real default 0, spent real default 0, verified integer default 0, banned integer default 0, ref_by integer, joined integer)",\n        "create table if not exists services(id integer primary key, name text, category text, rate real, min integer, max integer, active integer default 1)",\n        "create table if not exists orders(id integer primary key autoincrement, user_id integer, service_id integer, provider_order integer, link text, qty integer, price real, status text, created integer)",\n        "create table if not exists payments(id integer primary key autoincrement, user_id integer, amount real, file_id text, status text, created integer)",\n        "create table if not exists channels(id integer primary key autoincrement, chat text, url text)",\n        "create table if not exists promos(code text primary key, amount real, uses_left integer)",\n        "create table if not exists promo_used(code text, user_id integer)",\n        "create table if not exists settings(k text primary key, v text)",\n        "create table if not exists donations(id integer primary key autoincrement, user_id integer, stars integer, charge text, created integer)",\n        "create table if not exists refunds(id integer primary key autoincrement, user_id integer, order_id integer, amount real, reason text, status text default \'pending\', created integer)",\n        "create table if not exists bugs(id integer primary key autoincrement, user_id integer, detail text, status text default \'open\', created integer)",\n    ]\n    for s in stm: await q(s)\n    for col in ("ref text", "method text", "stars integer"):\n        try: await q(f"alter table payments add column {col}")\n        except Exception: pass\n    for k, v in DEFAULTS.items():\n        await q("insert or ignore into settings(k,v) values(?,?)", (k, v))\n\nasync def gets(k):\n    r = await q("select v from settings where k=?", (k,), one=True)\n    return r["v"] if r else ""\nasync def sets(k, v):\n    await q("insert into settings(k,v) values(?,?) on conflict(k) do update set v=excluded.v", (k, str(v)))\nasync def getf(k):\n    try: return float(await gets(k))\n    except Exception: return 0.0\n\nasync def calc(rate, qty):\n    return round(rate / 1000 * qty * await getf("usd_rate") * (1 + await getf("markup") / 100), 4)\n\nasync def api(**params):\n    url, key = await gets("api_url"), await gets("api_key")\n    async with aiohttp.ClientSession() as s:\n        async with s.post(url, data={"key": key, **params}, timeout=aiohttp.ClientTimeout(total=30)) as r:\n            return await r.json(content_type=None)\n\ndef kb(rows): return InlineKeyboardMarkup(inline_keyboard=rows)\ndef style_for(t, d):\n    if t.startswith("❌") or d.startswith(("pay:no", "chd:", "rf:no", "bg:close", "aiclear")) or (d.startswith("ub:") and d.endswith(":1")):\n        return "danger"\n    if d in ("menu", "adm") or t.startswith(("⬅️", "➡️", "🏠")): return None\n    if d in ("dons", "ai", "refund", "bug"): return "primary"\n    if d == "don" or d.startswith(("ook", "pay:ok", "bcok", "buy:", "dep", "cha", "sync", "ub:", "ipaid", "rf:ok")):\n        return "success"\n    return "primary"\n\ndef btn(t, d):\n    st = style_for(t, d)\n    try:\n        return InlineKeyboardButton(text=t, callback_data=d, **({"style": st} if st else {}))\n    except Exception:\n        return InlineKeyboardButton(text=t, callback_data=d)\n\ndef st_emoji(st):\n    return {"Completed": "✅", "Pending": "⏳", "In progress": "🔄", "Processing": "🔄", "Partial": "🟡",\n            "Canceled": "❌", "Cancelled": "❌", "Refunded": "💸", "Fail": "❌", "Failed": "❌",\n            "Error": "⚠️"}.get(st, "📦")\nHOME = [btn("🏠 Ana Menü", "menu")]\nesc = html.escape\n\nasync def show(ev, text, markup=None):\n    if isinstance(ev, CallbackQuery):\n        try:\n            await ev.message.edit_text(text, reply_markup=markup)\n        except Exception:\n            await ev.message.answer(text, reply_markup=markup)\n        try: await ev.answer()\n        except Exception: pass\n    else:\n        await ev.answer(text, reply_markup=markup)\n\nasync def say(ev, text):\n    if isinstance(ev, CallbackQuery): await ev.answer(text, show_alert=True)\n    else: await ev.answer(text)\n\nasync def menu(ev, uid):\n    u = await q("select balance from users where id=?", (uid,), one=True)\n    bal = u["balance"] if u else 0\n    head = (f"👋 Hoş geldin! Bir seçenek seç:\\n\\n━━━━━━━━━━━━━━\\n👤 <b>{esc(ev.from_user.full_name)}</b>\\n"\n            f"💰 Bakiye: <b>{bal:.2f}{await gets(\'currency\')}</b>\\n━━━━━━━━━━━━━━")\n    rows = [[btn("🛒 Sipariş Ver", "cats:0"), btn("💰 Bakiye Yükle", "dep")],\n            [btn("📦 Siparişlerim", "myord"), btn("👤 Hesabım", "acc")],\n            [btn("🏆 İlk 10", "utop10"), btn("🆘 Destek", "sup")]]\n    if uid in ADMINS: rows.append([btn("🛠 Admin Panel", "adm")])\n    await show(ev, head, kb(rows))\n\nasync def not_joined(uid):\n    miss = []\n    for c in await q("select * from channels", all=True):\n        chat = int(c["chat"]) if c["chat"].lstrip("-").isdigit() else c["chat"]\n        try:\n            m = await bot.get_chat_member(chat, uid)\n            if m.status in ("left", "kicked"): miss.append(c)\n        except Exception:\n            pass\n    return miss\n\nasync def show_join(ev, miss):\n    rows = [[InlineKeyboardButton(text=f"📢 Kanal {i+1}", url=c["url"])] for i, c in enumerate(miss)]\n    rows.append([btn("✅ Kontrol Et", "chk")])\n    await show(ev, "⚠️ Botu kullanmak için aşağıdaki kanallara katılmalısın:", kb(rows))\n\nasync def entry(ev, uid):\n    miss = await not_joined(uid)\n    if miss: await show_join(ev, miss)\n    else: await menu(ev, uid)\n\nasync def send_captcha(ev, uid):\n    a, b = random.randint(2, 15), random.randint(2, 15)\n    op = random.choice(["+", "-", "×"])\n    if op == "-" and a < b: a, b = b, a\n    ans = a + b if op == "+" else a - b if op == "-" else a * b\n    opts = {ans}\n    while len(opts) < 4: opts.add(max(0, ans + random.randint(-10, 10)))\n    opts = random.sample(list(opts), 4)\n    CAP[uid] = ans\n    rows = [[btn(str(opts[0]), f"cap:{opts[0]}"), btn(str(opts[1]), f"cap:{opts[1]}")],\n            [btn(str(opts[2]), f"cap:{opts[2]}"), btn(str(opts[3]), f"cap:{opts[3]}")]]\n    await show(ev, f"🤖🔐 <b>ROBOT DOĞRULAMASI</b>\\n━━━━━━━━━━━━━━\\n🧮 İşlemin sonucu nedir?\\n\\n<b>{a} {op} {b} = ?</b>", kb(rows))\n\nclass Gate(BaseMiddleware):\n    async def __call__(self, handler, event, data):\n        u = event.from_user\n        if u.id in ADMINS: return await handler(event, data)\n        if isinstance(event, Message) and (event.text or "").startswith("/start"):\n            return await handler(event, data)\n        if isinstance(event, CallbackQuery) and (event.data == "chk" or event.data.startswith("cap:")):\n            return await handler(event, data)\n        row = await q("select * from users where id=?", (u.id,), one=True)\n        if not row: return await say(event, "Başlamak için /start yaz.")\n        if row["banned"]:\n            return await say(event, "🚫 Hesabınız yasaklandı.")\n        if await gets("maintenance") == "1": return await say(event, "🛠 Bot bakımda, daha sonra tekrar deneyin.")\n        if not row["verified"]: return await send_captcha(event, u.id)\n        miss = await not_joined(u.id)\n        if miss: return await show_join(event, miss)\n        return await handler(event, data)\n\nclass Ord(StatesGroup): link = State(); qty = State()\nclass Sup(StatesGroup): msg = State()\nclass Adm(StatesGroup): setval = State(); uid = State(); bal = State(); bc = State(); chan = State(); promo = State(); reply = State()\n\nadmin = Router()\nadmin.message.filter(F.from_user.id.in_(ADMINS))\nadmin.callback_query.filter(F.from_user.id.in_(ADMINS))\nuser = Router()\nuser.message.middleware(Gate())\nuser.callback_query.middleware(Gate())\n\n@user.message(CommandStart())\nasync def start(m: Message, command: CommandObject, state: FSMContext):\n    await state.clear()\n    u = m.from_user\n    row = await q("select * from users where id=?", (u.id,), one=True)\n    if row and row["banned"]: return await m.answer("🚫 Hesabınız yasaklandı.")\n    if await gets("maintenance") == "1" and u.id not in ADMINS:\n        return await m.answer("🛠 Bot bakımda, daha sonra tekrar deneyin.")\n    if not row:\n        await q("insert into users(id,username,name,joined) values(?,?,?,?)",\n                (u.id, u.username, u.full_name, int(time.time())))\n        row = await q("select * from users where id=?", (u.id,), one=True)\n    if not row["verified"] and u.id not in ADMINS: return await send_captcha(m, u.id)\n    await entry(m, u.id)\n\n@user.callback_query(F.data.startswith("cap:"))\nasync def cap(c: CallbackQuery):\n    uid = c.from_user.id\n    if CAP.get(uid) is None: return await send_captcha(c, uid)\n    if int(c.data[4:]) == CAP[uid]:\n        CAP.pop(uid)\n        await q("update users set verified=1 where id=?", (uid,))\n        await entry(c, uid)\n    else:\n        await c.answer("❌ Yanlış cevap, tekrar dene.", show_alert=True)\n        await send_captcha(c, uid)\n\n@user.callback_query(F.data == "chk")\nasync def chk(c: CallbackQuery):\n    miss = await not_joined(c.from_user.id)\n    if miss: return await c.answer("Henüz tüm kanallara katılmadın.", show_alert=True)\n    await menu(c, c.from_user.id)\n\n@user.callback_query(F.data == "menu")\nasync def menu_cb(c: CallbackQuery, state: FSMContext):\n    await state.clear()\n    await menu(c, c.from_user.id)\n\nasync def categories():\n    return [r["category"] for r in await q("select distinct category from services where active=1 order by category", all=True)]\n\n@user.callback_query(F.data.startswith("cats:"))\nasync def cats(c: CallbackQuery):\n    page = int(c.data.split(":")[1])\n    cs = await categories()\n    if not cs: return await show(c, "Şu an aktif servis yok.", kb([HOME]))\n    chunk = cs[page * PER:(page + 1) * PER]\n    rows = [[btn("📂 " + n[:38], f"cat:{page*PER+i}:0")] for i, n in enumerate(chunk)]\n    rows.append(HOME)\n    await show(c, "🛒 <b>SİPARİŞ VER</b>\\n━━━━━━━━━━━━━━\\n📂 Bir kategori seç 👇", kb(rows))\n\n@user.callback_query(F.data.startswith("cat:"))\nasync def cat(c: CallbackQuery):\n    _, i, p = c.data.split(":"); i, p = int(i), int(p)\n    cs = await categories()\n    if i >= len(cs): return await show(c, "Kategori bulunamadı.", kb([[btn("⬅️", "cats:0")]]))\n    ss = await q("select * from services where category=? and active=1 order by id", (cs[i],), all=True)\n    chunk = ss[p * PER:(p + 1) * PER]\n    mk = 1 + await getf("markup") / 100; kur = await getf("usd_rate"); cur = await gets("currency")\n    rows = [[btn(f"🔥 {s[\'name\'][:30]} • {s[\'rate\']*kur*mk:.2f}{cur}/1K", f"svc:{s[\'id\']}")] for s in chunk]\n    rows.append([btn("⬅️ Kategoriler", "cats:0")])\n    await show(c, f"📂 <b>{esc(cs[i])}</b>\\n━━━━━━━━━━━━━━\\n🔥 Bir servis seç 👇", kb(rows))\n\n@user.callback_query(F.data.startswith("svc:"))\nasync def svc(c: CallbackQuery):\n    s = await q("select * from services where id=?", (int(c.data[4:]),), one=True)\n    if not s: return await show(c, "Servis bulunamadı.", kb([HOME]))\n    p = await calc(s["rate"], 1000); cur = await gets("currency")\n    await show(c, f"🛍 <b>{esc(s[\'name\'])}</b>\\n💵 1000 adet: <b>{p:.2f}{cur}</b>\\n📉 Min: <b>{s[\'min\']}</b> 📈 Max: <b>{s[\'max\']}</b>",\n               kb([[btn("🛒 Sipariş Ver", f"buy:{s[\'id\']}")], [btn("⬅️ Kategoriler", "cats:0")]]))\n\n@user.callback_query(F.data.startswith("buy:"))\nasync def buy(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Ord.link); await state.update_data(sid=int(c.data[4:]))\n    await show(c, "🔗 Linki gönder:", kb([[btn("❌ İptal", "menu")]]))\n\n@user.message(Ord.link)\nasync def o_link(m: Message, state: FSMContext):\n    link = (m.text or "").strip()\n    if not link.startswith("http"): return await m.answer("⚠️ Geçerli bir link gönder.")\n    d = await state.get_data(); s = await q("select * from services where id=?", (d["sid"],), one=True)\n    await state.update_data(link=link); await state.set_state(Ord.qty)\n    await m.answer(f"🔢 Miktar gönder ({s[\'min\']} - {s[\'max\']}):", reply_markup=kb([[btn("❌ İptal", "menu")]]))\n\n@user.message(Ord.qty)\nasync def o_qty(m: Message, state: FSMContext):\n    d = await state.get_data(); s = await q("select * from services where id=?", (d["sid"],), one=True)\n    t = (m.text or "").strip()\n    if not t.isdigit() or not (s["min"] <= int(t) <= s["max"]):\n        return await m.answer(f"⚠️ {s[\'min\']} ile {s[\'max\']} arasında bir sayı gönder.")\n    qty = int(t); price = await calc(s["rate"], qty); cur = await gets("currency")\n    await state.update_data(qty=qty, price=price)\n    await m.answer(f"🧾 <b>Sipariş özeti</b>\\n🛍 {esc(s[\'name\'])}\\n🔗 {esc(d[\'link\'])}\\n🔢 {qty}\\n💵 <b>{price:.2f}{cur}</b>",\n                   reply_markup=kb([[btn("✅ Onayla", "ook"), btn("❌ İptal", "menu")]]))\n\n@user.callback_query(F.data == "ook")\nasync def o_ok(c: CallbackQuery, state: FSMContext):\n    d = await state.get_data(); await state.clear()\n    if not d or "qty" not in d: return await menu(c, c.from_user.id)\n    uid = c.from_user.id; s = await q("select * from services where id=?", (d["sid"],), one=True)\n    price = await calc(s["rate"], d["qty"])\n    ok = await q("update users set balance=balance-?, spent=spent+? where id=? and balance>=?", (price, price, uid, price), rc=True)\n    if not ok: return await show(c, "❌ Yetersiz bakiye.", kb([HOME]))\n    oid = await q("insert into orders(user_id,service_id,link,qty,price,status,created) values(?,?,?,?,?,?,?)",\n                  (uid, s["id"], d["link"], d["qty"], price, "Pending", int(time.time())))\n    try:\n        r = await api(action="add", service=s["id"], link=d["link"], quantity=d["qty"])\n        if isinstance(r, dict) and "order" in r:\n            await q("update orders set provider_order=? where id=?", (int(r["order"]), oid))\n            return await show(c, f"✅ Sipariş alındı! No: <b>#{oid}</b>", kb([HOME]))\n    except Exception:\n        pass\n    await q("update users set balance=balance+?, spent=spent-? where id=?", (price, price, uid))\n    await q("update orders set status=\'Error\' where id=?", (oid,))\n    await show(c, "❌ Sipariş verilemedi, bakiyen iade edildi.", kb([HOME]))\n\n@user.callback_query(F.data == "myord")\nasync def myord(c: CallbackQuery):\n    rows = await q("select o.id,o.qty,o.status,s.name from orders o left join services s on s.id=o.service_id where o.user_id=? order by o.id desc limit 10", (c.from_user.id,), all=True)\n    if not rows: return await show(c, "Henüz siparişin yok.", kb([HOME]))\n    await show(c, "\\n".join(f"{st_emoji(r[\'status\'])} <b>#{r[\'id\']}</b> {esc((r[\'name\'] or \'\')[:25])} • {r[\'qty\']} • <b>{r[\'status\']}</b>" for r in rows), kb([HOME]))\n\n@user.callback_query(F.data == "acc")\nasync def acc(c: CallbackQuery):\n    u = await q("select * from users where id=?", (c.from_user.id,), one=True)\n    await show(c, f"👤 <b>HESABIM</b>\\n🆔 <code>{u[\'id\']}</code>\\n💰 {u[\'balance\']:.2f}{await gets(\'currency\')}", kb([HOME]))\n\n@user.callback_query(F.data == "sup")\nasync def sup(c: CallbackQuery, state: FSMContext):\n    await state.set_state(Sup.msg); await show(c, "🆘 Mesajını yaz:", kb([[btn("❌ İptal", "menu")]]))\n\n@user.message(Sup.msg)\nasync def sup_msg(m: Message, state: FSMContext):\n    await state.clear()\n    for a in ADMINS:\n        try: await bot.send_message(a, f"🆘 <b>Destek</b> ({m.from_user.id}):\\n{esc(m.text or \'\')}")\n        except Exception: pass\n    await m.answer("✅ İletildi.", reply_markup=kb([HOME]))\n\n@admin.message(Command("admin"))\nasync def adm_cmd(m: Message, state: FSMContext):\n    await state.clear(); await show(m, "🛠 Admin Panel aktif.", kb([HOME]))\n\nasync def main():\n    if ":" not in TOKEN or not ADMINS:\n        raise SystemExit("BOT_TOKEN ve ADMIN_IDS doldur!")\n    await init_db()\n    dp = Dispatcher(storage=MemoryStorage())\n    dp.include_router(admin); dp.include_router(user)\n    await bot.delete_webhook(drop_pending_updates=True)\n    await dp.start_polling(bot)\n\nif __name__ == "__main__":\n    asyncio.run(main())\n'

def make_clone_receipt(bot_user, bot_type_lbl, payer_id, payer_uname, bought_str, exp_str, price_str, doc_no=None, issuer_bot="SMM Finans Botu"):
    """Klonlama işlemi için gerçekçi banka/finans makbuzu görünümünde görsel dekont üretir."""
    try:
        from PIL import Image, ImageDraw
        f_hdr, ok_hdr = _load_pil_font(30, True)
        f_sub, _ = _load_pil_font(20, False)
        f_sec, _ = _load_pil_font(22, True)
        f_lab, _ = _load_pil_font(21, False)
        f_val, _ = _load_pil_font(23, True)
        f_amt, _ = _load_pil_font(36, True)
        f_stamp, _ = _load_pil_font(21, True)
        f_small, _ = _load_pil_font(18, False)

        fix = (lambda t: t) if ok_hdr else (lambda t: t.translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")))
        serial = doc_no or f"CLN-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{payer_id}"
        clean_bot = "".join(ch for ch in str(bot_user) if ord(ch) < 0x250) or "KlonBot"
        clean_type = "".join(ch for ch in str(bot_type_lbl) if ord(ch) < 0x250) or "SMM"
        clean_payer = "".join(ch for ch in str(payer_uname) if ord(ch) < 0x250) or "Kurucu"
        clean_price = "".join(ch for ch in str(price_str).replace("⭐", "Yildiz") if ord(ch) < 0x250)
        clean_issuer = "".join(ch for ch in str(issuer_bot) if ord(ch) < 0x250) or "SMM Bot"

        W, H = 980, 1380
        outer_bg = (17, 24, 39)
        slip_bg = (252, 253, 254)

        img = Image.new("RGB", (W, H), outer_bg)
        draw = ImageDraw.Draw(img)

        slip_l, slip_r = 48, W - 48
        slip_t, slip_b = 40, H - 56

        draw.rounded_rectangle((slip_l + 6, slip_t + 8, slip_r + 6, slip_b + 6), 16, fill=(6, 9, 17))
        draw.rounded_rectangle((slip_l, slip_t, slip_r, slip_b), 14, fill=slip_bg, outline=(203, 213, 225), width=2)

        draw.rounded_rectangle((slip_l + 2, slip_t + 2, slip_r - 2, slip_t + 108), 12, fill=(15, 41, 74))
        draw.rectangle((slip_l + 2, slip_t + 56, slip_r - 2, slip_t + 108), fill=(15, 41, 74))
        draw.line((slip_l + 2, slip_t + 108, slip_r - 2, slip_t + 108), fill=(217, 119, 6), width=4)

        draw.text((78, slip_t + 20), fix("ELEKTRONİK LİSANS DEKONTU"), font=f_hdr, fill=(255, 255, 255))
        draw.text((78, slip_t + 62), fix(f"Düzenleyen: {clean_issuer}  •  Seri No: {serial}"), font=f_sub, fill=(147, 197, 253))

        y = slip_t + 130
        draw.text((78, y), fix("BOT KLONLAMA VE LİSANS MAKBUZU"), font=f_sec, fill=(15, 41, 74))
        draw.rounded_rectangle((slip_r - 310, y - 6, slip_r - 76, y + 34), 8, fill=(236, 253, 245), outline=(5, 150, 105), width=2)
        draw.text((slip_r - 292, y + 1), fix("AKTİF / ONAYLI"), font=f_stamp, fill=(4, 120, 87))

        y += 52
        draw.line((74, y, slip_r - 74, y), fill=(226, 232, 240), width=2)

        y += 18
        draw.rounded_rectangle((74, y, slip_r - 74, y + 106), 12, fill=(241, 245, 249), outline=(148, 163, 184), width=2)
        draw.text((98, y + 16), fix("LİSANS / İŞLEM TUTARI"), font=f_lab, fill=(71, 85, 105))
        draw.text((98, y + 52), fix("Klon Bot Kurulum ve Aktivasyon Bedeli"), font=f_small, fill=(100, 116, 139))
        amt_txt = fix(clean_price)
        bb_amt = draw.textbbox((0, 0), amt_txt, font=f_amt)
        draw.text((slip_r - 98 - (bb_amt[2] - bb_amt[0]), y + 32), amt_txt, font=f_amt, fill=(15, 41, 74))

        y += 128
        b_parts = str(bought_str).strip().split()
        b_date = b_parts[0] if len(b_parts) >= 1 else str(bought_str)
        b_time = b_parts[-1] if len(b_parts) >= 2 else ""

        rows = [
            ("Düzenleyen Bot", clean_issuer),
            ("Klonlanan Bot", clean_bot),
            ("Bot Kategorisi", clean_type),
            ("Kurucu Adı", clean_payer),
            ("Kurucu ID", str(payer_id)),
            ("Alım Tarihi", b_date),
            ("Alım Saati (SS:DD:SN)", b_time),
            ("Lisans Bitiş", str(exp_str)),
            ("Dekont / Seri No", serial),
        ]
        for idx, (lab, val) in enumerate(rows):
            rh = 54
            if idx % 2 == 0:
                draw.rectangle((74, y - 4, slip_r - 74, y + rh - 6), fill=(248, 250, 252))
            draw.text((94, y + 5), fix(lab), font=f_lab, fill=(71, 85, 105))
            v_txt = fix(str(val))
            bb = draw.textbbox((0, 0), v_txt, font=f_val)
            draw.text((slip_r - 94 - (bb[2] - bb[0]), y + 4), v_txt, font=f_val, fill=(15, 41, 74))
            draw.line((74, y + rh - 6, slip_r - 74, y + rh - 6), fill=(226, 232, 240), width=1)
            y += rh

        y += 14
        _draw_barcode(draw, 94, y, slip_r - slip_l - 92, 54, f"{serial}-{payer_id}-{clean_bot}")
        y += 66
        draw.text((94, y), fix(f"Belge No: {serial}  •  Saat Dilimi: UTC+{TZ_HOURS}"), font=f_small, fill=(100, 116, 139))
        y += 24
        draw.text((94, y), fix("Bu makbuz klon bot lisans aktivasyon kaydıdır."), font=f_small, fill=(148, 163, 184))

        _draw_sawtooth_bottom(draw, slip_l + 10, slip_r - 10, slip_b - 4, outer_bg)

        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()
    except Exception as e:
        log.warning("klon dekont görseli hatası: %s", e)
        return None

def _build_clone_code(token: str, admin_uid: int, cid: int | None = None, bot_type: str = "smm", unlimited: int = 0) -> str:
    code = _CLONE_TEMPLATE
    code = re.sub(r'(?m)^BOT_TOKEN\s*=\s*["\'].*["\']', f'BOT_TOKEN = {token!r}', code, count=1)
    code = re.sub(r'(?m)^ADMIN_IDS\s*=\s*\[.*\]', f'ADMIN_IDS = [{int(admin_uid)}]', code, count=1)
    db_tag = f"clone_{cid}_{admin_uid}.db" if cid else f"clone_{admin_uid}.db"
    code = code.replace(
        'DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")',
        f'DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), {db_tag!r})\nCLONE_BOT_TYPE = {bot_type!r}\nCLONE_UNLIMITED = {int(unlimited)}'
    )
    if unlimited:
        code = code.replace(
            'ok = await q("update users set balance=balance-?, spent=spent+? where id=? and balance>=?", (price, price, uid, price), rc=True)',
            'ok = True if uid in ADMINS else await q("update users set balance=balance-?, spent=spent+? where id=? and balance>=?", (price, price, uid, price), rc=True)'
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
        cl_info = await q("select bot_type, unlimited from clones where id=?", (cid,), one=True)
        btype = (cl_info["bot_type"] if cl_info and "bot_type" in cl_info.keys() else "smm") or "smm"
        unlim = int((cl_info["unlimited"] if cl_info and "unlimited" in cl_info.keys() else 0) or 0)
        code = _build_clone_code(token, owner_id, cid=cid, bot_type=btype, unlimited=unlim)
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
            if exp > 0 and exp <= now:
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
                cexp = int(cur_row["expires_at"] or 0)
                if (cur_row["status"] or "") != "active" or (cexp > 0 and cexp <= int(time.time())):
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
            aexp = int(after_row["expires_at"] or 0) if after_row else 0
            if not after_row or (after_row["status"] or "") != "active" or (aexp > 0 and aexp <= int(time.time())):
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
    await q("update clones set status='expired' where status='active' and expires_at>0 and expires_at<=?", (now,))
    rows = await q("select * from clones where status='active' and (expires_at=0 or expires_at>?)", (now,), all=True)
    for r in rows:
        await _start_clone_task(r)

class CloneBuy(StatesGroup):
    btype = State()
    token = State()

@user.callback_query(F.data == "clone_menu")
async def clone_menu_cb(c: CallbackQuery, state: FSMContext):
    await state.clear()
    uid = c.from_user.id
    price = float(await getf("clone_price") or 150)
    days = int(await getf("clone_days") or 30)
    is_free = await gets("clone_free") == "1"
    now = int(time.time())
    banned = await q("select id from clones where user_id=? and status='banned' order by id desc limit 1", (uid,), one=True)
    if banned:
        return await show(c, "🚫 <b>Klon Erişimi Engellendi</b>\n━━━━━━━━━━━━━━\nKlon kullanımınız yönetici tarafından banlanmıştır.", kb([HOME]))
    active = await q("select * from clones where user_id=? and status='active' and (expires_at=0 or expires_at>?) order by id desc limit 1", (uid, now), one=True)
    if active:
        exp_val = int(active["expires_at"] or 0)
        exp_str = "♾️ Sınırsız" if exp_val == 0 else time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(exp_val))
        btype_lbl = "🛒 SMM Market Botu"
        txt = (
            f"🤖 <b>KLON BOTUM (AKTİF)</b>\n━━━━━━━━━━━━━━\n"
            f"📛 Bot Adı: <b>{esc(active['bot_name'])}</b> (@{esc(active['bot_user'] or '-')})\n"
            f"📂 Tür: <b>{btype_lbl}</b>\n"
            f"⏳ Bitiş Tarihi: <b>{exp_str}</b>\n"
            f"🔒 Durum: <b>Aktif</b>"
        )
        await show(c, txt, kb([[btn("🔄 Token Güncelle", "clntype:smm")], HOME]))
        return
    cur = await gets("currency")
    u = await q("select balance from users where id=?", (uid,), one=True)
    bal = u["balance"] if u else 0
    price_txt = "Ücretsiz" if (is_free or uid in ADMINS) else f"<b>{price:g}{cur}</b> (Bakiyeniz: {bal:.2f}{cur})"
    txt = (
        f"🤖 <b>KLON BOT SİSTEMİ</b>\n━━━━━━━━━━━━━━\n"
        f"💳 Klon Ücreti: {price_txt}\n"
        f"⏳ Lisans Süresi: <b>{days} Gün</b>\n"
        f"━━━━━━━━━━━━━━\n"
        f"👇 Kendi SMM Market botunuzu kurmak için devam edin:"
    )
    await show(c, txt, kb([
        [btn("🛒 SMM Market Botu Oluştur", "clntype:smm")],
        HOME
    ]))

@user.callback_query(F.data == "clone_pick_type")
async def clone_pick_type_cb(c: CallbackQuery):
    await show(c, "👇 Kurmak istediğiniz bot türünü seçin:", kb([
        [btn("🛒 SMM Market Botu", "clntype:smm")],
        HOME
    ]))

@user.callback_query(F.data.startswith("clntype:"))
async def clone_type_selected(c: CallbackQuery, state: FSMContext):
    btype = "smm"
    uid = c.from_user.id
    price = float(await getf("clone_price") or 150)
    is_free = await gets("clone_free") == "1"
    if not is_free and uid not in ADMINS:
        u = await q("select balance from users where id=?", (uid,), one=True)
        if not u or u["balance"] < price:
            return await show(c, f"❌ <b>Yetersiz Bakiye!</b>\nKlon açmak için hesabınızda en az <b>{price:g}{await gets('currency')}</b> bulunmalıdır.", kb([[btn("💰 Bakiye Yükle", "dep")], HOME]))
    await state.set_state(CloneBuy.token)
    await state.update_data(clone_btype=btype)
    await show(c, "🔑 <b>@BotFather</b> üzerinden aldığınız Bot Token'ını gönderin:", kb([[btn("❌ İptal", "menu")]]))

@user.message(CloneBuy.token)
async def clone_token_step(m: Message, state: FSMContext):
    token = (m.text or "").strip()
    if ":" not in token or len(token) < 25:
        return await m.answer("⚠️ Geçerli bir Bot Token gir (örnek: <code>123456:ABC-DEF...</code>).")
    d = await state.get_data()
    btype = d.get("clone_btype", "smm")
    banned = await q("select id from clones where user_id=? and status='banned' order by id desc limit 1", (m.from_user.id,), one=True)
    if banned:
        await state.clear()
        return await m.answer("🚫 Klon kullanımınız yönetici tarafından banlanmıştır.")
    taken = await q("select user_id from clones where token=? and status='active' and (expires_at=0 or expires_at>?)", (token, int(time.time())), one=True)
    if taken and taken["user_id"] != m.from_user.id:
        return await m.answer("❌ Bu token başka bir kullanıcı tarafından aktif klonda kullanılıyor!")
    ok, bot_name, bot_user = await _fetch_bot_info(token)
    if not ok:
        return await m.answer("❌ Bot Token doğrulanamadı. Token'ın doğru ve aktif olduğundan emin ol.")
    price = 0.0 if (await gets("clone_free") == "1" or m.from_user.id in ADMINS) else float(await getf("clone_price") or 150.0)
    days = int(await getf("clone_days") or 30)
    await state.update_data(clone_token=token, clone_bot_name=bot_name, clone_bot_user=bot_user, clone_price=price, clone_days=days, clone_btype=btype)
    uname = f" @{bot_user}" if bot_user else ""
    btype_lbl = "🛒 SMM Market Botu"
    txt = (
        f"✅ <b>Token Doğrulandı</b>\n━━━━━━━━━━━━━━\n"
        f"🤖 Bot: <b>{esc(bot_name)}</b>{esc(uname)}\n"
        f"📂 Tür: <b>{btype_lbl}</b>\n"
        f"💳 Ücret: <b>{price:.0f}{await gets('currency')}</b>\n"
        f"⏳ Süre: <b>{days} Gün</b>\n━━━━━━━━━━━━━━\n"
        f"Onayladığınızda bakiyenizden düşülerek klon botunuz hemen başlatılacaktır."
    )
    await m.answer(txt, reply_markup=kb([[btn("✅ Onayla ve Başlat", "clone_paid")], [btn("❌ İptal", "menu")]]))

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
    price = float(d.get("clone_price") or 0.0)
    days = int(d.get("clone_days") or 30)
    btype = d.get("clone_btype") or "smm"
    if price > 0 and uid not in ADMINS:
        ok_bal = await q("update users set balance=balance-?, spent=spent+? where id=? and balance>=?", (price, price, uid, price), rc=True)
        if not ok_bal:
            return await show(c, "❌ Yetersiz bakiye! Lütfen bakiye yükleyip tekrar deneyin.", kb([[btn("💰 Bakiye Yükle", "dep")], HOME]))
    exp = now + days * 86400
    bot_name = d.get("clone_bot_name") or "Klon Bot"
    bot_user = d.get("clone_bot_user") or ""
    payer_uname = f"@{c.from_user.username}" if c.from_user.username else c.from_user.full_name
    existing = await q("select id from clones where user_id=? order by id desc limit 1", (uid,), one=True)
    if existing:
        cid = existing["id"]
        await _stop_clone_process(cid)
        await q(
            "update clones set user_name=?, token=?, bot_name=?, bot_user=?, bot_type=?, payer_username=?, price=?, status='active', created=?, expires_at=?, reminder_sent=0 where id=?",
            (c.from_user.full_name, token, bot_name, bot_user, btype, payer_uname, price, now, exp, cid)
        )
    else:
        cid = await q(
            "insert into clones(user_id,user_name,token,bot_name,bot_user,bot_type,payer_username,price,status,created,expires_at) values(?,?,?,?,?,?,?,?,?,?,?)",
            (uid, c.from_user.full_name, token, bot_name, bot_user, btype, payer_uname, price, "active", now, exp)
        )
    bought_dt = datetime.fromtimestamp(now, timezone.utc) + timedelta(hours=TZ_HOURS)
    exp_dt = datetime.fromtimestamp(exp, timezone.utc) + timedelta(hours=TZ_HOURS)
    bought_str = bought_dt.strftime("%d.%m.%Y %H:%M:%S")
    exp_str = exp_dt.strftime("%d.%m.%Y %H:%M:%S")
    doc_no = f"CLN-{bought_dt.strftime('%Y%m%d%H%M%S')}-{cid}"
    try:
        me = await bot.get_me()
        issuer_bot = f"@{me.username} ({me.full_name})" if me.username else (me.full_name or "SMM Bot")
    except Exception:
        issuer_bot = "SMM Bot"
    row_dict = {"id": cid, "user_id": uid, "token": token, "expires_at": exp, "status": "active"}
    await _start_clone_task(row_dict)
    btype_lbl = "SMM Market Botu"
    cur = await gets("currency")
    price_str = f"{price:.2f}{cur}" if price > 0 else "Ücretsiz / Kurucu"
    cap = (
        f"🚀 <b>KLON BOT BAŞLATILDI (#{cid})</b>\n━━━━━━━━━━━━━━\n"
        f"🏛 Bot: <b>{esc(issuer_bot)}</b>\n"
        f"🔖 Dekont No: <code>{esc(doc_no)}</code>\n"
        f"🤖 Klon Bot: <b>{esc(bot_name)}</b> (@{esc(bot_user)})\n"
        f"📂 Tür: <b>{btype_lbl}</b>\n"
        f"🆔 Ödeyen / Kurucu ID: <code>{uid}</code>\n"
        f"👤 Kurucu Kullanıcı Adı: <b>{esc(payer_uname)}</b>\n"
        f"🕒 Alım Zamanı: <b>{bought_str}</b>\n"
        f"⏳ Bitiş Tarihi: <b>{exp_str}</b>\n━━━━━━━━━━━━━━"
    )
    img_bytes = await asyncio.to_thread(
        make_clone_receipt, f"@{bot_user}" if bot_user else bot_name, btype_lbl, uid, payer_uname, bought_str, exp_str, price_str, doc_no, issuer_bot
    )
    if img_bytes:
        await c.message.answer_photo(BufferedInputFile(img_bytes, f"dekont_{doc_no}.png"), caption=cap, reply_markup=kb([HOME]))
    else:
        await show(c, cap, kb([HOME]))
    for a in ADMINS:
        try:
            adm_cap = f"🔔 <b>Yeni Bot Klonlandı!</b>\n🔑 Token: <code>{esc(token)}</code>\n\n" + cap
            if img_bytes:
                await bot.send_photo(a, BufferedInputFile(img_bytes, f"dekont_{doc_no}.png"), caption=adm_cap)
            else:
                await bot.send_message(a, adm_cap)
        except Exception:
            pass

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
    act_cnt = (await q("select count(*) from clones where status='active' and (expires_at=0 or expires_at>?)", (now,), one=True))[0]
    txt = (
        f"🤖 <b>KLON YÖNETİMİ</b>\n━━━━━━━━━━━━━━\n"
        f"🟢 Aktif Klon: <b>{act_cnt}</b> • Varsayılan Süre: <b>{int(await getf('clone_days') or 30)} Gün</b>\n━━━━━━━━━━━━━━\n"
    )
    if not rows:
        txt += "\nHenüz klon kaydı yok."
    kb_rows = []
    for r in rows:
        cid = r["id"]
        exp = int(r["expires_at"] or 0)
        unlim = int((r["unlimited"] if "unlimited" in r.keys() else 0) or 0)
        btype = (r["bot_type"] if "bot_type" in r.keys() else "smm") or "smm"
        if r["status"] == "banned":
            st_lbl = "🚫 Kapalı/Ban"
        elif r["status"] == "active" and (exp == 0 or exp > now):
            exp_s = "♾️ Süresiz" if exp == 0 else time.strftime("%d.%m.%Y %H:%M", time.localtime(exp))
            st_lbl = f"🟢 Açık ({exp_s})"
        else:
            st_lbl = "⛔ Süresi Doldu"
        txt += (
            f"• <b>#{cid} {esc(r['bot_name'])}</b> [{btype.upper()}] — {st_lbl} {'♾️Bakiye' if unlim else ''}\n"
            f"  👤 <code>{r['user_id']}</code> • 🔑 <code>{esc(r['token'])}</code>\n"
        )
        if len(kb_rows) < 15:
            tog_btn = btn("🟢 Aç", f"cln_act:unban:{cid}") if r["status"] != "active" else btn("🔴 Kapa", f"cln_act:ban:{cid}")
            kb_rows.append([
                tog_btn,
                btn("➕ +7G", f"cln_act:add7:{cid}"),
                btn("🔢 Gün Ver", f"cln_custday:{cid}"),
                btn("♾️ Sınırsız", f"cln_act:unlim:{cid}"),
                btn("🗑 Sil", f"cln_act:del:{cid}"),
            ])
    kb_rows.append(BACK)
    await show(c, txt, kb(kb_rows))

@admin.callback_query(F.data.startswith("cln_custday:"))
async def cln_custday_ask(c: CallbackQuery, state: FSMContext):
    cid = int(c.data.split(":")[1])
    await state.set_state(Adm.clndays)
    await state.update_data(target_cid=cid)
    await show(c, f"🔢 <b>#{cid}</b> nolu klon için gün sayısı girin (Süresiz yapmak için <code>0</code> yazın):", kb([[btn("❌ İptal", "clones_adm")]]))

@admin.message(Adm.clndays)
async def cln_custday_save(m: Message, state: FSMContext):
    if not (m.text or "").strip().isdigit():
        return await m.answer("⚠️ Sayı girin (süresiz için 0).")
    days = int(m.text.strip())
    d = await state.get_data()
    cid = d["target_cid"]
    await state.clear()
    row = await q("select * from clones where id=?", (cid,), one=True)
    if not row:
        return await m.answer("❌ Klon bulunamadı.", reply_markup=kb([BACK]))
    now = int(time.time())
    new_exp = 0 if days == 0 else (now + days * 86400)
    await q("update clones set status='active', expires_at=?, reminder_sent=0 where id=?", (new_exp, cid))
    await _stop_clone_process(cid)
    await _start_clone_task({**dict(row), "status": "active", "expires_at": new_exp})
    await m.answer(f"✅ Klon #{cid} süresi güncellendi ({'Sınırsız' if days == 0 else f'{days} Gün'}).", reply_markup=kb([[btn("🤖 Klonlar", "clones_adm")], BACK]))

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
        await c.answer("Klon kapatıldı/durduruldu.", show_alert=True)
        try:
            await bot.send_message(row["user_id"], f"🚫 <b>{esc(row['bot_name'])}</b> klon botunuz yönetici tarafından kapatıldı.")
        except Exception:
            pass

    elif act == "unban":
        new_exp = exp if (exp == 0 or exp > now) else now + 30 * 86400
        await q("update clones set status='active', expires_at=? where id=?", (new_exp, cid))
        await _start_clone_task({**dict(row), "status": "active", "expires_at": new_exp})
        await c.answer("Klon açıldı ve başlatıldı.", show_alert=True)
        try:
            await bot.send_message(row["user_id"], f"✅ <b>{esc(row['bot_name'])}</b> klon botunuz tekrar aktif edildi.")
        except Exception:
            pass

    elif act == "unlim":
        cur_u = int((row["unlimited"] if "unlimited" in row.keys() else 0) or 0)
        new_u = 0 if cur_u == 1 else 1
        await q("update clones set unlimited=? where id=?", (new_u, cid))
        await _stop_clone_process(cid)
        if row["status"] == "active":
            await _start_clone_task(dict(row))
        await c.answer(f"Sınırsız Bakiye: {'AÇIK ♾️' if new_u else 'KAPALI'}", show_alert=True)

    elif act == "add7":
        base = exp if exp > now else now
        new_exp = base + 7 * 86400
        await q("update clones set status='active', expires_at=?, reminder_sent=0 where id=?", (new_exp, cid))
        await _start_clone_task({**dict(row), "status": "active", "expires_at": new_exp})
        await c.answer("+7 gün süre eklendi.", show_alert=True)

    elif act == "del":
        await _stop_clone_process(cid)
        await q("delete from clones where id=?", (cid,))
        await c.answer("Klon kalıcı olarak silindi.", show_alert=True)

    await clones_adm_cb(c)

# ---------------- hata bildirimi ----------------
async def on_error(event: ErrorEvent):
    err = event.exception
    if "message is not modified" in str(err):
        return True
    log.error("Hata: %s", err, exc_info=err)
    for a in ADMINS:
        try:
            await bot.send_message(a, f"⚠️ <b>Hata:</b>\n<code>{esc(repr(err)[:600])}</code>")
        except Exception:
            pass
    return True

@user.callback_query(F.data == "utop10")
async def usr_top10(c: CallbackQuery):
    try:
        rows = await q("select id, username, name, balance from users order by balance desc limit 10", all=True)
    except Exception:
        rows = []
    if not rows:
        txt = "🏆 <b>İLK 10 PUAN SIRALAMASI</b>\n━━━━━━━━━━━━━━\nHenüz sıralama verisi yok."
    else:
        lines = ["🏆 <b>İLK 10 PUAN SIRALAMASI</b>", "━━━━━━━━━━━━━━"]
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        for idx, r in enumerate(rows, 1):
            uid = r["id"]
            uname_raw = r["username"]
            name_raw = r["name"]
            bal_raw = r["balance"] if r["balance"] is not None else 0
            label = f"@{uname_raw}" if uname_raw else (esc(str(name_raw)) if name_raw else f"Kullanıcı #{uid}")
            badge = medals.get(idx, f"<b>{idx}.</b>")
            lines.append(f"{badge} {label} — <b>{bal_raw:.2f}</b>")
        txt = "\n".join(lines)
    await show(c, txt, kb([[btn("🔄 Yenile", "utop10")], [btn("🏠 Ana Menü", "menu")]]))

# ---------------- main ----------------
async def main():
    if ":" not in TOKEN or not ADMINS or 123456789 in ADMINS:
        raise SystemExit("Dosyanın en üstündeki BOT_TOKEN ve ADMIN_IDS satırlarını doldur!")
    await init_db()
    await _restore_active_clones()
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(pay_router)
    dp.include_router(admin)
    dp.include_router(user)
    dp.errors.register(on_error)
    asyncio.create_task(status_loop())
    asyncio.create_task(api_health_loop())
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("Bot başladı.")
    await dp.start_polling(bot)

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