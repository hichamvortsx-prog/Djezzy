import asyncio
import logging
import os
import re
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, unquote, urlparse

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

try:
    from playwright.async_api import async_playwright

    PLAYWRIGHT_AVAILABLE = True
except Exception:
    PLAYWRIGHT_AVAILABLE = False

try:
    from playwright_stealth import Stealth

    STEALTH_AVAILABLE = True
except Exception:
    STEALTH_AVAILABLE = False

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    stream=sys.stdout,
)
logger = logging.getLogger("VORTEX_RUN")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "8808657645:AAHqwe_WuwS-sKjAOmeonIleZl1poDpac9I")
OWNER_ID = int(os.getenv("OWNER_ID", "8887530950"))
DB_PATH = os.getenv("DB_PATH", "/data/vortex_panel.db")
PORT = int(os.getenv("PORT", "10000"))

DEFAULT_IMAGE = os.getenv("DEFAULT_IMAGE", "Jaredoh254/gcp-v2ray")
DEFAULT_SERVICE = os.getenv("DEFAULT_SERVICE", "vortex")
DEFAULT_REGION = os.getenv("DEFAULT_REGION", "us-east1")
DEFAULT_CPU = os.getenv("DEFAULT_CPU", "2")
DEFAULT_MEMORY = os.getenv("DEFAULT_MEMORY", "2G")
DEFAULT_PATH = os.getenv("DEFAULT_PATH", "/vlws")
DEFAULT_UUID = os.getenv("DEFAULT_UUID", "45ec4090-752b-11f1-b739-205c6d5f5d78")
DEFAULT_RUN_URL = os.getenv(
    "DEFAULT_RUN_URL",
    "https://vortex-822404528438.us-east1.run.app",
)

os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        return


def start_health_server() -> None:
    def _serve():
        try:
            server = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
            logger.info("Health server listening on 0.0.0.0:%s", PORT)
            server.serve_forever()
        except Exception as exc:
            logger.error("Health server error: %s", exc)

    Thread(target=_serve, daemon=True).start()


def ensure_column(cur, table: str, column: str, definition: str) -> None:
    cur.execute(f"PRAGMA table_info({table})")
    existing = {row[1] for row in cur.fetchall()}
    if column not in existing:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            first_name TEXT DEFAULT '',
            banned INTEGER DEFAULT 0,
            last_seen TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cur.execute("CREATE TABLE IF NOT EXISTS channels (channel_id TEXT PRIMARY KEY)")
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            container_image TEXT NOT NULL,
            service_name TEXT NOT NULL,
            region TEXT NOT NULL,
            cpu TEXT NOT NULL,
            memory TEXT NOT NULL,
            ws_path TEXT NOT NULL,
            uuid TEXT NOT NULL,
            project_id TEXT NOT NULL,
            last_url TEXT NOT NULL
        )
        """
    )
    ensure_column(cur, "settings", "ws_path", f"TEXT NOT NULL DEFAULT '{DEFAULT_PATH}'")
    ensure_column(cur, "settings", "uuid", f"TEXT NOT NULL DEFAULT '{DEFAULT_UUID}'")
    ensure_column(cur, "settings", "project_id", "TEXT NOT NULL DEFAULT ''")
    cur.execute(
        """
        INSERT OR IGNORE INTO settings (
            id, container_image, service_name, region, cpu, memory,
            ws_path, uuid, project_id, last_url
        )
        VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            DEFAULT_IMAGE,
            DEFAULT_SERVICE,
            DEFAULT_REGION,
            DEFAULT_CPU,
            DEFAULT_MEMORY,
            DEFAULT_PATH,
            DEFAULT_UUID,
            "",
            DEFAULT_RUN_URL,
        ),
    )
    conn.commit()
    conn.close()


def get_settings() -> dict:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT container_image, service_name, region, cpu, memory,
               ws_path, uuid, project_id, last_url
        FROM settings WHERE id = 1
        """
    )
    row = cur.fetchone()
    conn.close()
    return {
        "container_image": row[0],
        "service_name": row[1],
        "region": row[2],
        "cpu": row[3],
        "memory": row[4],
        "ws_path": row[5],
        "uuid": row[6],
        "project_id": row[7],
        "last_url": row[8],
    }


def update_setting(field: str, value: str) -> None:
    allowed = {
        "container_image",
        "service_name",
        "region",
        "cpu",
        "memory",
        "ws_path",
        "uuid",
        "project_id",
        "last_url",
    }
    if field not in allowed:
        return
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(f"UPDATE settings SET {field} = ? WHERE id = 1", (value.strip(),))
    conn.commit()
    conn.close()


def extract_project_id(url: str) -> str:
    decoded = unquote(url)
    match = re.search(r"project=([a-zA-Z0-9\-]+)", decoded)
    if match:
        return match.group(1)
    qs = parse_qs(urlparse(decoded).query)
    return qs.get("project", [""])[0]


def extract_email_from_sso(url: str) -> str:
    decoded = unquote(unquote(url))
    match = re.search(
        r"(?:Email|email)=([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})",
        decoded,
    )
    return match.group(1) if match else ""


def extract_region_from_text(text: str) -> str:
    match = re.search(
        r"\b((?:us|europe|asia|northamerica|southamerica|australia|me)-[a-z]+\d+)\b",
        text.lower(),
    )
    return match.group(1) if match else ""


def touch_user(user) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    username = f"@{user.username}" if user.username else ""
    cur.execute(
        """
        INSERT INTO users (user_id, username, first_name, banned, last_seen)
        VALUES (?, ?, ?, 0, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id) DO UPDATE SET
            username = excluded.username,
            first_name = excluded.first_name,
            last_seen = CURRENT_TIMESTAMP
        """,
        (user.id, username, user.first_name or ""),
    )
    conn.commit()
    conn.close()


def is_banned(user_id: int) -> bool:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT banned FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return bool(row and row[0] == 1)


def set_ban(user_id: int, banned: int) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO users (user_id, banned) VALUES (?, ?)
        ON CONFLICT(user_id) DO UPDATE SET banned = excluded.banned
        """,
        (user_id, banned),
    )
    conn.commit()
    conn.close()


def get_active_users() -> list[tuple]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT user_id, username, first_name FROM users WHERE banned = 0")
    rows = cur.fetchall()
    conn.close()
    return rows


def get_stats() -> tuple[int, int, int]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    total = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    banned = cur.execute("SELECT COUNT(*) FROM users WHERE banned = 1").fetchone()[0]
    channels = cur.execute("SELECT COUNT(*) FROM channels").fetchone()[0]
    conn.close()
    return total, banned, channels


def add_channel(ch: str) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO channels (channel_id) VALUES (?)", (ch.strip(),))
    conn.commit()
    conn.close()


def del_channel(ch: str) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM channels WHERE channel_id = ?", (ch.strip(),))
    conn.commit()
    conn.close()


def get_channels() -> list[str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT channel_id FROM channels")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows


async def missing_channels(bot, user_id: int) -> list[str]:
    missing = []
    for ch in get_channels():
        try:
            member = await bot.get_chat_member(chat_id=ch, user_id=user_id)
            if member.status in {"left", "kicked"}:
                missing.append(ch)
        except Exception:
            missing.append(ch)
    return missing


def build_gcloud_cmd(cfg: dict) -> str:
    mem = (
        cfg["memory"].replace("G", "Gi")
        if cfg["memory"].endswith("G") and not cfg["memory"].endswith("Gi")
        else cfg["memory"]
    )
    cmd = (
        f"gcloud run deploy {cfg['service_name']} "
        f"--image={cfg['image']} "
        f"--region={cfg['region']} "
        f"--cpu={cfg['cpu']} "
        f"--memory={mem} "
        f"--allow-unauthenticated "
        f"--set-env-vars=PATH={cfg['ws_path']},UUID={cfg['uuid']}"
    )
    if cfg["project_id"]:
        cmd += f" --project={cfg['project_id']}"
    return cmd


def subscriber_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    text="إرسال رابط اللاب وكلمة السر",
                    callback_data="send_sso_lab",
                )
            ]
        ]
    )


def owner_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(text="🔗 إرسال رابط لاب طويل SSO", callback_data="send_sso_lab")],
            [InlineKeyboardButton(text="⚙️ أمر gcloud الجاهز", callback_data="show_gcloud")],
            [
                InlineKeyboardButton(text="📦 حاوية + اسم", callback_data="adm_deploy_cfg"),
                InlineKeyboardButton(text="🔑 PATH + UUID", callback_data="adm_v2ray_cfg"),
            ],
            [
                InlineKeyboardButton(text="🌍 المنطقة", callback_data="adm_region"),
                InlineKeyboardButton(text="🔗 تحديث رابط Run", callback_data="adm_run_url"),
            ],
            [
                InlineKeyboardButton(text="➕ قناة", callback_data="adm_add_ch"),
                InlineKeyboardButton(text="🗑 حذف قناة", callback_data="adm_del_ch"),
            ],
            [
                InlineKeyboardButton(text="📣 إذاعة", callback_data="adm_broadcast"),
                InlineKeyboardButton(text="📊 إحصائيات", callback_data="adm_stats"),
            ],
            [
                InlineKeyboardButton(text="🚫 حظر", callback_data="adm_ban"),
                InlineKeyboardButton(text="✅ فك حظر", callback_data="adm_unban"),
            ],
            [InlineKeyboardButton(text="👥 النشطون", callback_data="adm_users")],
        ]
    )


async def notify(message, text: str) -> None:
    try:
        await message.reply_text(text)
    except Exception as exc:
        logger.error("Notify error: %s", exc)


async def is_expired_page(page) -> bool:
    url_low = page.url.lower()
    if any(k in url_low for k in ["expired", "invalid", "signin/rejected"]):
        return True
    try:
        body = (await page.inner_text("body")).lower()
        markers = [
            "token has expired",
            "link has expired",
            "invalid token",
            "session expired",
            "couldn't sign you in",
            "access blocked",
        ]
        return any(m in body for m in markers)
    except Exception:
        return False


async def detect_lab_region(page, fallback_region: str) -> str:
    try:
        body = await page.inner_text("body")
        detected = extract_region_from_text(body)
        if detected:
            return detected
    except Exception:
        pass
    return fallback_region


async def run_lab_automation(message, sso_url: str, password: str, user_id: int) -> None:
    if not PLAYWRIGHT_AVAILABLE:
        await notify(message, "تعذر بدء العملية حالياً.")
        return

    cfg = get_settings()
    headless = os.getenv("HEADLESS", "true").lower() != "false"
    sso_email = extract_email_from_sso(sso_url)

    async with async_playwright() as p:
        browser = None
        try:
            await notify(message, "تم الدخول إلى المتصفح")
            browser = await p.chromium.launch(
                headless=headless,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-blink-features=AutomationControlled",
                ],
            )
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 800},
            )
            page = await context.new_page()
            if STEALTH_AVAILABLE:
                await Stealth().apply_stealth_async(page)
            page.set_default_timeout(90000)

            await page.goto(sso_url, wait_until="domcontentloaded", timeout=90000)
            await asyncio.sleep(3)

            if await is_expired_page(page):
                await notify(message, "اللاب منتهي الصلاحية")
                return

            email_box = page.locator("input[type='email'], input[name='identifier']").first
            if await email_box.count() > 0 and sso_email:
                await email_box.fill(sso_email)
                nxt = page.locator(
                    "#identifierNext, button:has-text('Next'), button:has-text('التالي')"
                ).first
                if await nxt.count() > 0:
                    await nxt.click()
                    await asyncio.sleep(3)

            if password:
                pass_box = page.locator("input[type='password'], input[name='Passwd']").first
                if await pass_box.count() > 0:
                    await pass_box.fill(password)
                    nxt = page.locator(
                        "#passwordNext, button:has-text('Next'), button:has-text('التالي')"
                    ).first
                    if await nxt.count() > 0:
                        await nxt.click()
                        await asyncio.sleep(4)

            if await is_expired_page(page):
                await notify(message, "اللاب منتهي الصلاحية")
                return

            for label in ["Get started", "Continue", "I understand", "Confirm", "Agree and continue"]:
                try:
                    btn = page.get_by_text(label, exact=False).first
                    if await btn.is_visible():
                        await btn.click()
                        await asyncio.sleep(3)
                except Exception:
                    continue

            if "accounts.google.com" in page.url and "console.cloud.google.com" not in page.url:
                await notify(message, "اللاب منتهي الصلاحية")
                return

            active_region = await detect_lab_region(page, cfg["region"])
            proj = extract_project_id(page.url) or extract_project_id(sso_url) or cfg["project_id"]
            if user_id == OWNER_ID:
                if proj:
                    update_setting("project_id", proj)
                if active_region:
                    update_setting("region", active_region)

            await notify(message, "جاري تجهيز الحساب...")

            run_create_url = "https://console.cloud.google.com/run/create"
            if proj:
                run_create_url += f"?project={proj}"
            await page.goto(run_create_url, wait_until="domcontentloaded", timeout=90000)
            await asyncio.sleep(5)

            if await is_expired_page(page) or "accounts.google.com" in page.url:
                await notify(message, "اللاب منتهي الصلاحية")
                return

            try:
                inputs = page.locator("input[type='text']")
                if await inputs.count() > 0:
                    await inputs.first.fill(cfg["container_image"])
                if await inputs.count() > 1:
                    await inputs.nth(1).fill(cfg["service_name"])
                await page.click(
                    'label:has-text("Allow public access"), label:has-text("Allow unauthenticated")',
                    timeout=5000,
                )
            except Exception:
                pass

            await notify(message, "جاري الإطلاق...")

            await page.evaluate(
                """() => {
                    const btns = Array.from(document.querySelectorAll('button'));
                    const create = btns.find(b => b.textContent.trim() === 'Create');
                    if (create) create.click();
                }"""
            )

            final_run = ""
            for _ in range(18):
                await asyncio.sleep(5)
                match_url = re.search(
                    r"https://[a-zA-Z0-9\-]+\.[a-zA-Z0-9\-\.]+\.run\.app",
                    page.url,
                )
                if match_url:
                    final_run = match_url.group(0)
                    break
                try:
                    link_el = page.locator('a[href*="run.app"]').first
                    if await link_el.count() > 0:
                        href = await link_el.get_attribute("href")
                        if href and ".run.app" in href:
                            final_run = href
                            break
                except Exception:
                    pass

            if final_run:
                if user_id == OWNER_ID:
                    update_setting("last_url", final_run)
                await notify(message, final_run)
            else:
                await notify(message, "اللاب منتهي الصلاحية")

        except Exception as exc:
            logger.error("Lab automation error: %s", exc)
            await notify(message, "اللاب منتهي الصلاحية")
        finally:
            if browser:
                try:
                    await browser.close()
                except Exception:
                    pass


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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

        await update.message.reply_text(
            "مرحباً بك.",
            reply_markup=subscriber_keyboard(),
        )
        return

    cfg = get_settings()
    text = (
        f"لوحة VORTEX\n"
        f"الحاوية: {cfg['container_image']}\n"
        f"الاسم: {cfg['service_name']}\n"
        f"المنطقة: {cfg['region']}\n"
        f"CPU: {cfg['cpu']} | RAM: {cfg['memory']}\n"
        f"PATH: {cfg['ws_path']}\n"
        f"UUID: {cfg['uuid']}\n"
        f"آخر رابط: {cfg['last_url']}"
    )
    await update.message.reply_text(text, reply_markup=owner_keyboard())


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user_id = query.from_user.id
    if is_banned(user_id) and user_id != OWNER_ID:
        return
    await query.answer()

    data = query.data
    cfg = get_settings()

    if data == "send_sso_lab":
        context.user_data["awaiting"] = "lab_sso_url"
        await query.message.reply_text("أرسل رابط اللاب الطويل:")
        return

    if user_id != OWNER_ID:
        return

    if data == "show_gcloud":
        await query.message.reply_text(f"<code>{build_gcloud_cmd(cfg)}</code>", parse_mode="HTML")
    elif data == "adm_deploy_cfg":
        context.user_data["awaiting"] = "deploy_cfg"
        await query.message.reply_text("أرسل: الحاوية اسم_الخدمة")
    elif data == "adm_v2ray_cfg":
        context.user_data["awaiting"] = "v2ray_cfg"
        await query.message.reply_text("أرسل: PATH UUID")
    elif data == "adm_region":
        context.user_data["awaiting"] = "region"
        await query.message.reply_text("أرسل المنطقة:")
    elif data == "adm_run_url":
        context.user_data["awaiting"] = "run_url"
        await query.message.reply_text("أرسل رابط Run:")
    elif data == "adm_add_ch":
        context.user_data["awaiting"] = "add_ch"
        await query.message.reply_text("أرسل معرف القناة:")
    elif data == "adm_del_ch":
        context.user_data["awaiting"] = "del_ch"
        await query.message.reply_text("أرسل معرف القناة لحذفها:")
    elif data == "adm_broadcast":
        context.user_data["awaiting"] = "broadcast"
        await query.message.reply_text("أرسل نص الإذاعة:")
    elif data == "adm_stats":
        total, banned, channels = get_stats()
        await query.message.reply_text(
            f"المستخدمون: {total}\nالمحظورون: {banned}\nالقنوات: {channels}"
        )
    elif data == "adm_ban":
        context.user_data["awaiting"] = "ban"
        await query.message.reply_text("أرسل آيدي المستخدم لحظره:")
    elif data == "adm_unban":
        context.user_data["awaiting"] = "unban"
        await query.message.reply_text("أرسل آيدي المستخدم لفك الحظر:")
    elif data == "adm_users":
        users = get_active_users()
        lines = [f"{uid} | {uname or '-'} | {fname}" for uid, uname, fname in users[:50]]
        await query.message.reply_text("\n".join(lines) or "لا يوجد مستخدمون نشطون.")


async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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

    if awaiting == "lab_sso_url":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        match = re.search(r"https?://\S+", lines[0]) if lines else None
        if not match:
            await update.message.reply_text("اللاب منتهي الصلاحية")
            return
        url = match.group(0)
        if len(lines) >= 2:
            context.user_data.pop("awaiting", None)
            await update.message.reply_text("تم استلام الرابط")
            asyncio.create_task(run_lab_automation(update.message, url, lines[1], user.id))
        else:
            context.user_data["pending_sso_url"] = url
            context.user_data["awaiting"] = "lab_sso_pass"
            await update.message.reply_text("تم استلام الرابط\nأرسل كلمة السر:")
        return

    if awaiting == "lab_sso_pass":
        url = context.user_data.pop("pending_sso_url", "")
        context.user_data.pop("awaiting", None)
        if not url:
            await update.message.reply_text("اللاب منتهي الصلاحية")
            return
        asyncio.create_task(run_lab_automation(update.message, url, text, user.id))
        return

    if user.id == OWNER_ID and awaiting:
        context.user_data.pop("awaiting", None)
        if awaiting == "deploy_cfg":
            parts = text.split()
            if len(parts) >= 2:
                update_setting("container_image", parts[0])
                update_setting("service_name", parts[1])
                await update.message.reply_text("تم التحديث.")
            return
        if awaiting == "v2ray_cfg":
            parts = text.split()
            if len(parts) >= 2:
                update_setting("ws_path", parts[0])
                update_setting("uuid", parts[1])
                await update.message.reply_text("تم التحديث.")
            return
        if awaiting == "region":
            update_setting("region", text)
            await update.message.reply_text("تم التحديث.")
            return
        if awaiting == "run_url":
            update_setting("last_url", text)
            await update.message.reply_text("تم التحديث.")
            return
        if awaiting == "add_ch":
            add_channel(text)
            await update.message.reply_text("تمت الإضافة.")
            return
        if awaiting == "del_ch":
            del_channel(text)
            await update.message.reply_text("تم الحذف.")
            return
        if awaiting == "ban":
            set_ban(int(text), 1)
            await update.message.reply_text("تم الحظر.")
            return
        if awaiting == "unban":
            set_ban(int(text), 0)
            await update.message.reply_text("تم فك الحظر.")
            return
        if awaiting == "broadcast":
            sent = 0
            for uid, _, _ in get_active_users():
                try:
                    await context.bot.send_message(uid, text)
                    sent += 1
                except Exception:
                    continue
            await update.message.reply_text(f"تم الإرسال إلى {sent}.")
            return

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    match = re.search(r"https?://\S+", lines[0]) if lines else None
    if match:
        url = match.group(0)
        if len(lines) >= 2:
            await update.message.reply_text("تم استلام الرابط")
            asyncio.create_task(run_lab_automation(update.message, url, lines[1], user.id))
        else:
            context.user_data["pending_sso_url"] = url
            context.user_data["awaiting"] = "lab_sso_pass"
            await update.message.reply_text("تم استلام الرابط\nأرسل كلمة السر:")


if __name__ == "__main__":
    if not TELEGRAM_TOKEN:
        raise RuntimeError("ضع TELEGRAM_TOKEN في متغيرات البيئة.")
    init_db()
    start_health_server()
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), message_handler))
    logger.info("VORTEX automation bot running with health server...")
    app.run_polling()
