"""
VORTEX Panel v2 — ملف واحد متكامل
ضع TELEGRAM_TOKEN في متغيرات البيئة (لا في الكود).
"""
import asyncio
import logging
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Awaitable, Callable
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import pyotp
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder, CallbackQueryHandler, CommandHandler,
    ContextTypes, MessageHandler, filters,
)

try:
    from playwright.async_api import async_playwright, Page
    PLAYWRIGHT_AVAILABLE = True
except Exception:
    PLAYWRIGHT_AVAILABLE = False

try:
    from playwright_stealth import Stealth
    STEALTH_AVAILABLE = True
except Exception:
    STEALTH_AVAILABLE = False

# ==================== CONFIG ====================
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "8808657645:AAHqwe_WuwS-sKjAOmeonIleZl1poDpac9I").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "8887530950"))
DB_PATH = os.getenv("DB_PATH", "/data/vortex_panel.db")
PORT = int(os.getenv("PORT", "10000"))
HEADLESS = os.getenv("HEADLESS", "true").lower() != "false"
DEPLOY_TIMEOUT = int(os.getenv("DEPLOY_TIMEOUT", "180"))

DEFAULTS = {
    "container_image": os.getenv("DEFAULT_IMAGE", "dx02/aio_v2ray"),
    "service_name": os.getenv("DEFAULT_SERVICE", "vortex"),
    "region": os.getenv("DEFAULT_REGION", "us-east1"),
    "cpu": os.getenv("DEFAULT_CPU", "2"),
    "memory": os.getenv("DEFAULT_MEMORY", "2Gi"),
    "ws_path": os.getenv("DEFAULT_PATH", "/vlws"),
    "uuid": os.getenv("DEFAULT_UUID", "45ec4090-752b-11f1-b739-205c6d5f5d78"),
    "project_id": "",
    "last_url": os.getenv("DEFAULT_RUN_URL", ""),
}

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO, stream=sys.stdout,
)
logger = logging.getLogger("VORTEX")

os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)


# ==================== DB ====================
@contextmanager
def db_conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db():
    with db_conn() as c:
        cur = c.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                banned INTEGER DEFAULT 0,
                last_seen TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cur.execute("CREATE TABLE IF NOT EXISTS channels (channel_id TEXT PRIMARY KEY)")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                container_image TEXT NOT NULL, service_name TEXT NOT NULL,
                region TEXT NOT NULL, cpu TEXT NOT NULL, memory TEXT NOT NULL,
                ws_path TEXT NOT NULL, uuid TEXT NOT NULL,
                project_id TEXT NOT NULL, last_url TEXT NOT NULL
            )
        """)
        cur.execute("""
            INSERT OR IGNORE INTO settings
            (id, container_image, service_name, region, cpu, memory,
             ws_path, uuid, project_id, last_url)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            DEFAULTS["container_image"], DEFAULTS["service_name"],
            DEFAULTS["region"], DEFAULTS["cpu"], DEFAULTS["memory"],
            DEFAULTS["ws_path"], DEFAULTS["uuid"],
            DEFAULTS["project_id"], DEFAULTS["last_url"],
        ))


def get_settings() -> dict:
    with db_conn() as c:
        row = c.execute("""
            SELECT container_image, service_name, region, cpu, memory,
                   ws_path, uuid, project_id, last_url
            FROM settings WHERE id = 1
        """).fetchone()
    keys = ["container_image", "service_name", "region", "cpu", "memory",
            "ws_path", "uuid", "project_id", "last_url"]
    return dict(zip(keys, row))


ALLOWED_SETTINGS = {
    "container_image", "service_name", "region", "cpu", "memory",
    "ws_path", "uuid", "project_id", "last_url",
}


def update_setting(field: str, value: str):
    if field not in ALLOWED_SETTINGS:
        raise ValueError(f"Invalid setting: {field}")
    with db_conn() as c:
        c.execute(f"UPDATE settings SET {field} = ? WHERE id = 1", (value.strip(),))


def touch_user(user):
    username = f"@{user.username}" if user.username else ""
    with db_conn() as c:
        c.execute("""
            INSERT INTO users (user_id, username, first_name, banned, last_seen)
            VALUES (?, ?, ?, 0, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_seen = CURRENT_TIMESTAMP
        """, (user.id, username, user.first_name or ""))


def is_banned(user_id: int) -> bool:
    with db_conn() as c:
        row = c.execute("SELECT banned FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return bool(row and row[0] == 1)


def set_ban(user_id: int, banned: int):
    with db_conn() as c:
        c.execute("""
            INSERT INTO users (user_id, banned) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET banned = excluded.banned
        """, (user_id, banned))


def get_active_users() -> list[tuple]:
    with db_conn() as c:
        return c.execute(
            "SELECT user_id, username, first_name FROM users WHERE banned = 0"
        ).fetchall()


def get_stats() -> tuple[int, int, int]:
    with db_conn() as c:
        total = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        banned = c.execute("SELECT COUNT(*) FROM users WHERE banned = 1").fetchone()[0]
        chans = c.execute("SELECT COUNT(*) FROM channels").fetchone()[0]
    return total, banned, chans


def add_channel(ch: str):
    with db_conn() as c:
        c.execute("INSERT OR IGNORE INTO channels (channel_id) VALUES (?)", (ch.strip(),))


def del_channel(ch: str):
    with db_conn() as c:
        c.execute("DELETE FROM channels WHERE channel_id = ?", (ch.strip(),))


def get_channels() -> list[str]:
    with db_conn() as c:
        return [r[0] for r in c.execute("SELECT channel_id FROM channels").fetchall()]


# ==================== HEALTH SERVER ====================
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"OK")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        return


def start_health_server():
    def _serve():
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
            logger.info("Health on :%s", PORT)
            srv.serve_forever()
        except Exception as e:
            logger.error("Health error: %s", e)
    Thread(target=_serve, daemon=True).start()


# ==================== HELPERS ====================
def extract_project_id(url: str) -> str:
    decoded = unquote(url)
    m = re.search(r"project=([a-zA-Z0-9\-]+)", decoded)
    if m:
        return m.group(1)
    qs = parse_qs(urlparse(decoded).query)
    return qs.get("project", [""])[0]


def extract_email_from_sso(url: str) -> str:
    decoded = unquote(unquote(url))
    m = re.search(
        r"(?:Email|email)=([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})",
        decoded,
    )
    return m.group(1) if m else ""


def extract_region_from_text(text: str) -> str:
    m = re.search(
        r"\b((?:us|europe|asia|northamerica|southamerica|australia|me)-[a-z]+\d+)\b",
        text.lower(),
    )
    return m.group(1) if m else ""


def build_gcloud_cmd(cfg: dict) -> str:
    mem = cfg["memory"]
    if mem.endswith("G") and not mem.endswith("Gi"):
        mem = mem[:-1] + "Gi"
    cmd = (
        f"gcloud run deploy {cfg['service_name']} "
        f"--image={cfg['container_image']} "
        f"--region={cfg['region']} "
        f"--cpu={cfg['cpu']} "
        f"--memory={mem} "
        f"--allow-unauthenticated "
        f"--set-env-vars=PATH={cfg['ws_path']},UUID={cfg['uuid']}"
    )
    if cfg["project_id"]:
        cmd += f" --project={cfg['project_id']}"
    return cmd


# ==================== AUTOMATION ====================
Notify = Callable[[str], Awaitable[None]]


@dataclass
class DeployResult:
    ok: bool
    url: str = ""
    error: str = ""
    project_id: str = ""
    region: str = ""


async def _fill_any(page: Page, selectors: list[str], value: str) -> bool:
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                await loc.fill(value)
                return True
        except Exception:
            continue
    return False


async def _click_any(page: Page, selectors: list[str], timeout: int = 5000) -> bool:
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                await loc.click(timeout=timeout)
                return True
        except Exception:
            continue
    return False


async def _handle_google_auth(page: Page, email: str, password: str, totp: str) -> str:
    for _ in range(8):
        url = page.url.lower()
        try:
            body = (await page.inner_text("body", timeout=5000)).lower()
        except Exception:
            body = ""

        if any(m in url or m in body for m in [
            "token has expired", "link has expired", "invalid token", "session expired",
        ]):
            return "expired"

        if "console.cloud.google.com" in url:
            return "ok"

        if "wrong password" in body:
            return "invalid_credentials"

        if email and await _fill_any(page, [
            "input[type='email']", "input[name='identifier']", "input#identifierId",
        ], email):
            await _click_any(page, [
                "#identifierNext", "button:has-text('Next')",
                "button:has-text('التالي')", "button[type='submit']",
            ])
            await asyncio.sleep(3)
            continue

        if password and await _fill_any(page, [
            "input[type='password']", "input[name='Passwd']",
        ], password):
            await _click_any(page, [
                "#passwordNext", "button:has-text('Next')",
                "button:has-text('التالي')", "button[type='submit']",
            ])
            await asyncio.sleep(4)
            continue

        if totp and await _fill_any(page, [
            "input[name='totpPin']", "input[type='tel']",
        ], pyotp.TOTP(totp).now()):
            await _click_any(page, [
                "#totpNext", "button:has-text('Next')",
                "button[type='submit']",
            ])
            await asyncio.sleep(3)
            continue

        if await _click_any(page, [
            "button:has-text('Get started')", "button:has-text('Continue')",
            "button:has-text('I understand')", "button:has-text('Confirm')",
            "button:has-text('Agree and continue')",
        ]):
            await asyncio.sleep(3)
            continue

        if "signin/challenge" in url or "verify it's you" in body:
            if totp:
                continue
            return "challenge"

        await asyncio.sleep(2)

    if "console.cloud.google.com" in page.url.lower():
        return "ok"
    if "signin/challenge" in page.url.lower():
        return "challenge"
    return "expired"


async def _configure_cloud_run(page: Page, cfg: dict, log: Notify):
    ok = await _fill_any(page, [
        "input[aria-label*='Container image' i]",
        "input[placeholder*='container image' i]",
        "input[placeholder*='gcr.io' i]",
    ], cfg["container_image"])
    if not ok:
        await log("⚠️ حقل الحاوية غير موجود.")

    await asyncio.sleep(1)

    ok2 = await _fill_any(page, [
        "input[aria-label*='Service name' i]",
        "input[aria-label*='اسم الخدمة' i]",
        "input[name='serviceName']",
    ], cfg["service_name"])
    if not ok2:
        try:
            inputs = page.locator("input[type='text']")
            if await inputs.count() > 1:
                await inputs.nth(1).fill(cfg["service_name"])
        except Exception:
            pass

    await _click_any(page, [
        "label:has-text('Allow public access')",
        "label:has-text('Allow unauthenticated')",
        "label:has-text('السماح بالوصول العام')",
    ], timeout=4000)

    await _click_any(page, [
        "button:has-text('Edit advanced configuration')",
        "[role='tab']:has-text('Containers')",
        "button:has-text('Advanced settings')",
    ], timeout=5000)
    await asyncio.sleep(2)

    try:
        mem = page.locator("[aria-label*='Memory' i]").first
        if await mem.count() > 0:
            await mem.click(timeout=3000)
            opt = page.locator(f"[role='option']:has-text('{cfg['memory']}')").first
            if await opt.count() > 0:
                await opt.click(timeout=3000)
    except Exception:
        pass

    try:
        cpu = page.locator("[aria-label*='CPU' i]").first
        if await cpu.count() > 0:
            await cpu.click(timeout=3000)
            opt = page.locator(f"[role='option']:has-text('{cfg['cpu']}')").first
            if await opt.count() > 0:
                await opt.click(timeout=3000)
    except Exception:
        pass

    for k, v in [("PATH", cfg["ws_path"]), ("UUID", cfg["uuid"])]:
        try:
            added = await _click_any(page, [
                "button:has-text('Add variable')",
                "button:has-text('إضافة متغير')",
            ], timeout=4000)
            if not added:
                break
            await asyncio.sleep(1)
            names = page.locator("input[aria-label*='Name' i]")
            vals = page.locator("input[aria-label*='Value' i]")
            n = await names.count()
            if n > 0:
                await names.nth(n - 1).fill(k)
                await vals.nth(n - 1).fill(v)
        except Exception as exc:
            logger.warning("Env %s failed: %s", k, exc)


async def _wait_for_run_url(page: Page, timeout: int) -> str:
    deadline = asyncio.get_event_loop().time() + timeout
    pat = re.compile(r"https://[a-zA-Z0-9\-]+\.[a-zA-Z0-9\-\.]+\.run\.app")

    while asyncio.get_event_loop().time() < deadline:
        await asyncio.sleep(4)
        m = pat.search(page.url)
        if m:
            return m.group(0)
        try:
            link = page.locator('a[href*="run.app"]').first
            if await link.count() > 0:
                href = await link.get_attribute("href")
                if href and ".run.app" in href:
                    mm = pat.search(href)
                    if mm:
                        return mm.group(0)
        except Exception:
            pass
        try:
            body = await page.inner_text("body", timeout=5000)
            m = pat.search(body)
            if m:
                return m.group(0)
        except Exception:
            pass
    return ""


async def _verify_url(url: str, timeout: int = 20) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as cli:
            r = await cli.get(url)
            return r.status_code < 500
    except Exception:
        return False


async def run_deploy(sso_url: str, password: str, totp: str,
                     cfg: dict, log: Notify) -> DeployResult:
    if not PLAYWRIGHT_AVAILABLE:
        return DeployResult(False, error="Playwright غير مثبت.")

    email = extract_email_from_sso(sso_url)

    async with async_playwright() as p:
        browser = None
        try:
            await log("🌐 تشغيل المتصفح...")
            browser = await p.chromium.launch(
                headless=HEADLESS,
                args=[
                    "--no-sandbox", "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-gpu",
                ],
            )
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/126.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1366, "height": 900},
                locale="en-US",
            )
            page = await context.new_page()
            page.set_default_timeout(60000)

            if STEALTH_AVAILABLE:
                try:
                    await Stealth().apply_stealth_async(page)
                except Exception:
                    pass

            await log("🔗 فتح رابط SSO...")
            await page.goto(sso_url, wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(3)

            await log("🔐 إتمام تسجيل الدخول...")
            auth = await _handle_google_auth(page, email, password, totp)
            logger.info("auth=%s url=%s", auth, page.url)

            if auth == "expired":
                return DeployResult(False, error="اللاب منتهي الصلاحية")
            if auth == "invalid_credentials":
                return DeployResult(False, error="كلمة المرور غير صحيحة")
            if auth == "challenge":
                return DeployResult(False, error="الحساب يطلب تحققاً إضافياً (2FA).")
            if auth != "ok":
                return DeployResult(False, error="فشل تسجيل الدخول.")

            project_id = (
                extract_project_id(page.url)
                or extract_project_id(sso_url)
                or cfg.get("project_id", "")
            )
            if project_id:
                await log(f"📁 المشروع: {project_id}")

            await log("☁️ فتح صفحة إنشاء الخدمة...")
            create_url = "https://console.cloud.google.com/run/create"
            if project_id:
                create_url += f"?project={project_id}"
            await page.goto(create_url, wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(6)

            if "accounts.google.com" in page.url.lower() or "signin" in page.url.lower():
                await log("🔁 إعادة تسجيل الدخول...")
                reauth = await _handle_google_auth(page, email, password, totp)
                if reauth != "ok":
                    return DeployResult(False, error="فشل إعادة تسجيل الدخول.")
                await page.goto(create_url, wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(6)

            region = ""
            try:
                body = await page.inner_text("body")
                region = extract_region_from_text(body)
            except Exception:
                pass

            await log("📝 تعبئة النموذج...")
            await _configure_cloud_run(page, cfg, log)
            await asyncio.sleep(1)

            await log("🚀 بدء النشر...")
            clicked = await _click_any(page, [
                "button:has-text('Create')",
                "button:has-text('Deploy')",
                "button:has-text('إنشاء')",
            ], timeout=8000)
            if not clicked:
                return DeployResult(
                    False, error="زر الإنشاء غير موجود.",
                    project_id=project_id, region=region,
                )

            await log("⏳ انتظار الرابط...")
            final_url = await _wait_for_run_url(page, DEPLOY_TIMEOUT)

            if not final_url:
                return DeployResult(
                    False, error=f"انتهت المهلة. الصفحة: {page.url}",
                    project_id=project_id, region=region,
                )

            await log("🔍 التحقق من الرابط...")
            if not await _verify_url(final_url):
                return DeployResult(
                    False,
                    error="الخدمة أُنشئت لكن الرابط لا يستجيب بعد.",
                    url=final_url, project_id=project_id, region=region,
                )

            return DeployResult(
                True, url=final_url,
                project_id=project_id, region=region,
            )

        except Exception as exc:
            logger.exception("deploy error")
            return DeployResult(False, error=f"خطأ: {exc}")
        finally:
            if browser:
                try:
                    await browser.close()
                except Exception:
                    pass


# ==================== TELEGRAM ====================
_user_locks: dict[int, asyncio.Lock] = {}


def _lock_for(uid: int) -> asyncio.Lock:
    if uid not in _user_locks:
        _user_locks[uid] = asyncio.Lock()
    return _user_locks[uid]


def subscriber_kb():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🚀 إرسال رابط اللاب وكلمة السر", callback_data="send_sso_lab"),
    ]])


def owner_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔗 إرسال رابط SSO", callback_data="send_sso_lab")],
        [InlineKeyboardButton("⚙️ أمر gcloud", callback_data="show_gcloud")],
        [
            InlineKeyboardButton("📦 حاوية + اسم", callback_data="cfg_deploy"),
            InlineKeyboardButton("🔑 PATH + UUID", callback_data="cfg_v2ray"),
        ],
        [
            InlineKeyboardButton("🌍 المنطقة", callback_data="cfg_region"),
            InlineKeyboardButton("🔗 رابط Run", callback_data="cfg_run"),
        ],
        [
            InlineKeyboardButton("➕ قناة", callback_data="ch_add"),
            InlineKeyboardButton("🗑 حذف قناة", callback_data="ch_del"),
        ],
        [
            InlineKeyboardButton("📣 إذاعة", callback_data="broadcast"),
            InlineKeyboardButton("📊 إحصائيات", callback_data="stats"),
        ],
        [
            InlineKeyboardButton("🚫 حظر", callback_data="ban"),
            InlineKeyboardButton("✅ فك حظر", callback_data="unban"),
        ],
        [InlineKeyboardButton("👥 النشطون", callback_data="users")],
    ])


async def missing_channels(bot, user_id: int) -> list[str]:
    missing = []
    for ch in get_channels():
        try:
            m = await bot.get_chat_member(chat_id=ch, user_id=user_id)
            if m.status in {"left", "kicked"}:
                missing.append(ch)
        except Exception:
            missing.append(ch)
    return missing


async def run_and_report(message, sso_url: str, password: str, totp: str, uid: int):
    lock = _lock_for(uid)
    if lock.locked():
        await message.reply_text("⚠️ لديك عملية نشر جارية.")
        return

    async with lock:
        cfg = get_settings()

        async def log(text: str):
            try:
                await message.reply_text(text)
            except Exception:
                pass

        await log("✅ تم استلام الرابط، بدء العملية...")
        result = await run_deploy(sso_url, password, totp, cfg, log)

        if uid == OWNER_ID:
            try:
                if result.project_id:
                    update_setting("project_id", result.project_id)
                if result.region:
                    update_setting("region", result.region)
                if result.url:
                    update_setting("last_url", result.url)
            except Exception:
                pass

        if result.ok:
            await log(f"🎉 تم النشر:\n{result.url}")
        elif result.url:
            await log(f"⚠️ {result.error}\nالرابط:\n{result.url}")
        else:
            await log(f"❌ {result.error}")


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if is_banned(user.id) and user.id != OWNER_ID:
        return
    touch_user(user)

    if user.id != OWNER_ID:
        missing = await missing_channels(context.bot, user.id)
        if missing:
            await update.message.reply_text(
                "اشترك أولاً:\n" + "\n".join(f"- {c}" for c in missing)
            )
            return
        await update.message.reply_text("مرحباً بك 👋", reply_markup=subscriber_kb())
        return

    cfg = get_settings()
    text = (
        "🎛 لوحة VORTEX\n"
        f"📦 الحاوية: {cfg['container_image']}\n"
        f"🏷 الاسم: {cfg['service_name']}\n"
        f"🌍 المنطقة: {cfg['region']}\n"
        f"⚙️ CPU: {cfg['cpu']} | RAM: {cfg['memory']}\n"
        f"🔑 PATH: {cfg['ws_path']}\n"
        f"🆔 UUID: {cfg['uuid']}\n"
        f"🔗 آخر رابط: {cfg['last_url'] or '-'}"
    )
    await update.message.reply_text(text, reply_markup=owner_kb())


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    if is_banned(uid) and uid != OWNER_ID:
        return
    await q.answer()

    data = q.data
    cfg = get_settings()

    if data == "send_sso_lab":
        context.user_data["awaiting"] = "sso_url"
        await q.message.reply_text(
            "أرسل الرابط ثم كلمة السر في سطرين، ويمكن إضافة TOTP secret كسطر ثالث."
        )
        return

    if uid != OWNER_ID:
        return

    if data == "show_gcloud":
        await q.message.reply_text(f"<code>{build_gcloud_cmd(cfg)}</code>",
                                   parse_mode="HTML")
    elif data == "cfg_deploy":
        context.user_data["awaiting"] = "deploy_cfg"
        await q.message.reply_text("أرسل: الحاوية اسم_الخدمة")
    elif data == "cfg_v2ray":
        context.user_data["awaiting"] = "v2ray_cfg"
        await q.message.reply_text("أرسل: PATH UUID")
    elif data == "cfg_region":
        context.user_data["awaiting"] = "region"
        await q.message.reply_text("أرسل المنطقة:")
    elif data == "cfg_run":
        context.user_data["awaiting"] = "run_url"
        await q.message.reply_text("أرسل رابط Run:")
    elif data == "ch_add":
        context.user_data["awaiting"] = "add_ch"
        await q.message.reply_text("معرف القناة:")
    elif data == "ch_del":
        context.user_data["awaiting"] = "del_ch"
        await q.message.reply_text("معرف القناة:")
    elif data == "broadcast":
        context.user_data["awaiting"] = "broadcast"
        await q.message.reply_text("نص الإذاعة:")
    elif data == "stats":
        t, b, c = get_stats()
        await q.message.reply_text(
            f"👥 المستخدمون: {t}\n🚫 المحظورون: {b}\n📢 القنوات: {c}"
        )
    elif data == "ban":
        context.user_data["awaiting"] = "ban"
        await q.message.reply_text("آيدي المستخدم:")
    elif data == "unban":
        context.user_data["awaiting"] = "unban"
        await q.message.reply_text("آيدي المستخدم:")
    elif data == "users":
        users = get_active_users()
        lines = [f"{u} | {n or '-'} | {f}" for u, n, f in users[:50]]
        await q.message.reply_text("\n".join(lines) or "لا يوجد.")


async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if is_banned(user.id) and user.id != OWNER_ID:
        return
    touch_user(user)

    if user.id != OWNER_ID:
        missing = await missing_channels(context.bot, user.id)
        if missing:
            await update.message.reply_text(
                "اشترك أولاً:\n" + "\n".join(f"- {c}" for c in missing)
            )
            return

    text = (update.message.text or "").strip()
    awaiting = context.user_data.get("awaiting")

    if awaiting == "sso_url":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines or not lines[0].startswith("http"):
            await update.message.reply_text("الرابط غير صالح.")
            return
        url = lines[0]
        if len(lines) >= 2:
            password = lines[1]
            totp = lines[2] if len(lines) >= 3 else ""
            context.user_data.pop("awaiting", None)
            asyncio.create_task(
                run_and_report(update.message, url, password, totp, user.id)
            )
        else:
            context.user_data["pending_url"] = url
            context.user_data["awaiting"] = "sso_pass"
            await update.message.reply_text("أرسل كلمة السر:")
        return

    if awaiting == "sso_pass":
        url = context.user_data.pop("pending_url", "")
        context.user_data.pop("awaiting", None)
        if not url:
            await update.message.reply_text("لا يوجد رابط معلّق.")
            return
        asyncio.create_task(run_and_report(update.message, url, text, "", user.id))
        return

    if user.id == OWNER_ID and awaiting:
        context.user_data.pop("awaiting", None)
        try:
            if awaiting == "deploy_cfg":
                p = text.split()
                if len(p) >= 2:
                    update_setting("container_image", p[0])
                    update_setting("service_name", p[1])
                    await update.message.reply_text("✅ تم.")
            elif awaiting == "v2ray_cfg":
                p = text.split()
                if len(p) >= 2:
                    update_setting("ws_path", p[0])
                    update_setting("uuid", p[1])
                    await update.message.reply_text("✅ تم.")
            elif awaiting == "region":
                update_setting("region", text)
                await update.message.reply_text("✅ تم.")
            elif awaiting == "run_url":
                update_setting("last_url", text)
                await update.message.reply_text("✅ تم.")
            elif awaiting == "add_ch":
                add_channel(text)
                await update.message.reply_text("✅ تم.")
            elif awaiting == "del_ch":
                del_channel(text)
                await update.message.reply_text("✅ تم.")
            elif awaiting == "ban":
                set_ban(int(text), 1)
                await update.message.reply_text("✅ تم.")
            elif awaiting == "unban":
                set_ban(int(text), 0)
                await update.message.reply_text("✅ تم.")
            elif awaiting == "broadcast":
                sent = 0
                for uid2, _, _ in get_active_users():
                    try:
                        await context.bot.send_message(uid2, text)
                        sent += 1
                    except Exception:
                        continue
                await update.message.reply_text(f"✅ أُرسل إلى {sent}.")
        except Exception as exc:
            await update.message.reply_text(f"❌ خطأ: {exc}")
        return

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines and lines[0].startswith("http"):
        url = lines[0]
        if len(lines) >= 2:
            password = lines[1]
            totp = lines[2] if len(lines) >= 3 else ""
            asyncio.create_task(
                run_and_report(update.message, url, password, totp, user.id)
            )
        else:
            context.user_data["pending_url"] = url
            context.user_data["awaiting"] = "sso_pass"
            await update.message.reply_text("أرسل كلمة السر:")


# ==================== MAIN ====================
def main():
    if not TELEGRAM_TOKEN:
        raise RuntimeError("TELEGRAM_TOKEN مفقود في متغيرات البيئة.")
    if TELEGRAM_TOKEN.startswith("8808657645:"):
        logger.warning("⚠️ تستخدم التوكن المكشوف! قم بعمل /revoke في BotFather فوراً.")

    init_db()
    start_health_server()

    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), message_handler))
    logger.info("VORTEX v2 started")
    app.run_polling()


if __name__ == "__main__":
    main()
