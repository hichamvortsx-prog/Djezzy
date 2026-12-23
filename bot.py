"""
╔══════════════════════════════════════════════════════════════╗
║  🚀 DJEZZY VORTEX BOT - عرض 6 جيقا 24 ساعة (GIFTWALKWIN6GDAY) ║
╚══════════════════════════════════════════════════════════════╝
"""

import json
import logging
import os
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
import telebot
from telebot import apihelper, types

# ═══════════════════════════════════════════════════════════════
#  ⚙️ التكوين
# ═══════════════════════════════════════════════════════════════
BOT_TOKEN = "9099526453:AAGEuFphnL2CnBdfpCOfu6j7gfnleVqenyk"
ADMIN_IDS = [8887530950]
BOT_NAME = "DJEZZY VORTEX BOT"

CHANNEL_URL = "https://t.me/vortex_sx"
GROUP_URL = "https://t.me/sn_snm"
LOGS_CHANNEL_USERNAME = "@vortex_sx"
DEFAULT_CHANNELS = ["@vortex_sx", "@sn_snm"]

# إعدادات API جيزي (OTP + توكن + رصيد + تفعيل)
CLIENT_ID = "87pIExRhxBb3_wGsA5eSEfyATloa"
CLIENT_SECRET = "uf82p68Bgisp8Yg1Uz8Pf6_v1XYa"
BASE_URL = "https://apim.djezzy.dz/mobile-api"

# مدة صلاحية رمز OTP (10 دقائق)
OTP_TTL_SECONDS = 600

# ═══════════════════════════════════════════════════════════════
#  🌐 البروكسيات المدمجة
# ═══════════════════════════════════════════════════════════════
SEED_PROXIES_RAW = """
130.127.204.197:8080
161.35.70.249:80
159.203.61.169:3128
34.105.252.3:3128
134.209.29.120:3128
209.97.150.167:3128
103.237.102.191:11111
198.199.86.11:3128
130.110.103.245:3128
176.111.37.5:39811
176.111.37.216:39811
23.94.68.53:3128
138.68.60.8:3128
172.237.41.254:9999
139.59.1.14:8080
45.189.57.114:3129
139.162.78.109:8080
128.199.202.122:8080
4.144.146.21:80
119.188.131.55:17981
120.232.115.57:17981
120.232.115.170:17981
27.185.218.213:17981
116.196.150.180:17981
103.147.134.137:8080
37.187.109.70:10111
201.7.31.122:8080
46.122.16.54:8080
181.176.68.118:8443
177.234.217.82:999
103.199.117.121:7777
161.22.33.169:999
103.171.194.52:83
154.59.56.74:999
175.138.75.83:8080
103.160.202.174:3125
186.33.55.74:999
79.98.32.87:8080
110.34.1.178:7777
186.96.111.214:999
103.126.87.125:8090
221.217.54.146:9000
103.46.11.160:8080
160.176.25.141:8080
158.101.99.182:1081
125.27.241.98:8080
38.7.20.200:999
45.198.10.39:9191
36.66.121.131:8080
177.234.217.45:999
103.80.214.177:8080
177.234.217.85:999
102.203.101.103:8080
181.66.252.65:999
45.172.223.185:999
103.144.18.70:3128
109.224.242.38:8080
160.19.16.66:8080
104.168.134.178:3128
103.147.134.177:18080
75.119.129.192:3128
46.100.44.35:8080
154.57.208.127:8080
198.244.254.77:3128
101.255.45.46:8080
104.194.146.9:80
38.252.215.194:999
38.58.117.201:8080
138.121.113.12:8787
116.204.166.148:8080
157.15.62.74:8080
116.204.166.204:8080
110.74.195.34:25
86.110.236.27:8080
180.180.217.52:8080
103.136.82.252:83
38.191.211.253:999
"""

# ═══════════════════════════════════════════════════════════════
#  📁 الملفات والمجلدات
# ═══════════════════════════════════════════════════════════════
REGISTERED_FILE = "registered_numbers.json"
SETTINGS_FILE = "settings.json"
CHANNELS_FILE = "channels.json"
USERS_FILE = "users.json"
PROXIES_FILE = "proxies.txt"
CONFIGS_DIR = "configs"
os.makedirs(CONFIGS_DIR, exist_ok=True)


def load_json(f, d):
    if os.path.exists(f):
        try:
            with open(f, "r", encoding="utf-8") as fp:
                return json.load(fp)
        except Exception:
            return d
    return d


def save_json(f, data):
    try:
        with open(f, "w", encoding="utf-8") as fp:
            json.dump(data, fp, ensure_ascii=False, indent=2)
    except Exception:
        pass


def load_channels():
    chs = load_json(CHANNELS_FILE, None)
    if chs is None:
        save_json(CHANNELS_FILE, DEFAULT_CHANNELS)
        return DEFAULT_CHANNELS.copy()
    return chs


def save_channels(chs):
    save_json(CHANNELS_FILE, chs)


def load_users():
    return load_json(USERS_FILE, [])


def save_users(users):
    save_json(USERS_FILE, users)


def add_user(uid, username, first_name):
    users = load_users()
    updated = False
    for u in users:
        if str(u.get("id")) == str(uid):
            u["username"] = username or u.get("username", "")
            u["first_name"] = first_name or u.get("first_name", "")
            updated = True
            break
    if not updated:
        users.append({
            "id": uid,
            "username": username or "",
            "first_name": first_name or "",
            "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
    save_users(users)


def save_registered(data):
    nums = load_json(REGISTERED_FILE, [])
    nums.append(data)
    if len(nums) > 2000:
        nums = nums[-2000:]
    save_json(REGISTERED_FILE, nums)


def init_seed_proxies():
    if not os.path.exists(PROXIES_FILE):
        lines = [ln.strip() for ln in SEED_PROXIES_RAW.splitlines() if ln.strip()]
        with open(PROXIES_FILE, "w", encoding="utf-8") as fp:
            fp.write("\n".join(lines) + "\n")


def load_proxies():
    init_seed_proxies()
    items = []
    seen = set()
    try:
        with open(PROXIES_FILE, "r", encoding="utf-8", errors="ignore") as fp:
            for ln in fp:
                p = ln.strip()
                if p and not p.startswith("#") and p not in seen:
                    seen.add(p)
                    items.append(p)
    except Exception:
        pass
    return items


def append_proxies(new_lines):
    existing = load_proxies()
    seen = set(existing)
    added = 0
    for ln in new_lines:
        p = ln.strip()
        if not p or p.startswith("#"):
            continue
        if "://" not in p and not re.match(r"^\d{1,3}(?:\.\d{1,3}){3}:\d{2,5}$", p):
            continue
        if p not in seen:
            seen.add(p)
            existing.append(p)
            added += 1
    with open(PROXIES_FILE, "w", encoding="utf-8") as fp:
        fp.write("\n".join(existing) + ("\n" if existing else ""))
    return added


# ═══════════════════════════════════════════════════════════════
#  🔌 Telegram Setup
# ═══════════════════════════════════════════════════════════════
def check_telegram():
    try:
        socket.create_connection(("api.telegram.org", 443), timeout=3).close()
        return True
    except Exception:
        return False


if not check_telegram():
    for ip in ["149.154.167.220", "149.154.167.197", "149.154.175.50", "91.108.56.130"]:
        try:
            socket.create_connection((ip, 443), timeout=3).close()
            apihelper.API_URL = f"https://{ip}/bot{{0}}/{{1}}"
            apihelper.FILE_URL = f"https://{ip}/file/bot{{0}}/{{1}}"
            break
        except Exception:
            continue

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML", threaded=True)
executor = ThreadPoolExecutor(max_workers=20)

logging.basicConfig(format="%(asctime)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

otp_cache = {}
token_cache = {}
balance_cache = {}
user_sessions = {}
user_numbers = {}
user_proxies = {}
proxy_lock = threading.Lock()
proxy_cursor = 0
processing_users = set()

pending_admin_action = {}

_settings = load_json(SETTINGS_FILE, {"maintenance": False, "bot_running": True})
maintenance_mode = _settings.get("maintenance", False)
bot_running = _settings.get("bot_running", True)

# ═══════════════════════════════════════════════════════════════
#  📊 العرض الوحيد: 6 جيقا 24 ساعة
# ═══════════════════════════════════════════════════════════════
OFFER_CODE_6GB = "GIFTWALKWIN6GDAY"
SINGLE_OFFER = {
    "id": "offer_6gb",
    "name": "🔥 6 جيقا 24 ساعة",
    "code": OFFER_CODE_6GB,
    "amount": "6 جيقا",
    "price_text": "حسب الرصيد",
    "description": "6 جيقا صالحة لمدة 24 ساعة كاملة",
    "button_text": "🎁 تفعيل 6 جيقا (24 ساعة)",
}

HEADERS = {
    "User-Agent": "MobileApp/3.0.7",
    "Accept": "application/json",
    "Content-Type": "application/json",
    "accept-language": "fr",
}

# ═══════════════════════════════════════════════════════════════
#  🛠️ دوال مساعدة
# ═══════════════════════════════════════════════════════════════
def is_owner(uid):
    return uid in ADMIN_IDS


def is_private(m):
    try:
        return m.chat.type == "private"
    except Exception:
        return False


def format_num(p):
    p = re.sub(r"\D", "", str(p))
    if p.startswith("0"):
        return "213" + p[1:]
    if not p.startswith("213"):
        return "213" + p
    return p


def format_phone(p):
    if p.startswith("0"):
        return p
    if p.startswith("213"):
        return "0" + p[3:]
    return p


def mask_phone(p):
    return p[:4] + "xxxx" + p[-2:] if len(p) >= 10 else p


def normalize_proxy(p):
    p = p.strip()
    if not p:
        return None
    return p if "://" in p else f"http://{p}"


def get_user_proxy(uid):
    global proxy_cursor
    if uid in user_proxies:
        return user_proxies[uid]
    px_list = load_proxies()
    if not px_list:
        return None
    with proxy_lock:
        raw = px_list[proxy_cursor % len(px_list)]
        proxy_cursor += 1
    url = normalize_proxy(raw)
    proxies = {"http": url, "https": url}
    user_proxies[uid] = proxies
    return proxies


def mk_btn(text, callback_data=None, url=None, style=None):
    try:
        if url:
            return types.InlineKeyboardButton(text, url=url, style=style) if style else types.InlineKeyboardButton(text, url=url)
        return types.InlineKeyboardButton(text, callback_data=callback_data, style=style) if style else types.InlineKeyboardButton(text, callback_data=callback_data)
    except TypeError:
        if url:
            return types.InlineKeyboardButton(text, url=url)
        return types.InlineKeyboardButton(text, callback_data=callback_data)


def edit_or_send(cid, mid, text, mk=None):
    if mid:
        try:
            bot.edit_message_text(text, cid, mid, parse_mode="HTML", reply_markup=mk)
            return
        except Exception:
            pass
    bot.send_message(cid, text, parse_mode="HTML", reply_markup=mk)


# ═══════════════════════════════════════════════════════════════
#  🔒 فحص الاشتراك الإجباري
# ═══════════════════════════════════════════════════════════════
def check_sub(uid, ch):
    try:
        m = bot.get_chat_member(ch, uid)
        return m.status in ["member", "administrator", "creator"]
    except Exception:
        return False


def get_unjoined_channels(uid):
    if is_owner(uid):
        return []
    return [ch for ch in load_channels() if not check_sub(uid, ch)]


def check_all_subs(uid):
    return len(get_unjoined_channels(uid)) == 0


def get_sub_markup_for_user(uid):
    unjoined = get_unjoined_channels(uid)
    if not unjoined:
        return None
    mk = types.InlineKeyboardMarkup(row_width=1)
    for ch in unjoined:
        link = f"https://t.me/{ch.lstrip('@')}" if ch.startswith("@") else f"https://t.me/c/{str(ch).replace('-100', '')}"
        mk.add(mk_btn(f"📢 اشتراك {ch}", url=link, style="primary"))
    mk.add(mk_btn("✅ تحقق من الاشتراك", callback_data="check_sub", style="success"))
    return mk


# ═══════════════════════════════════════════════════════════════
#  🌐 API جيزي (OTP + توكن + رصيد + تفعيل 6 جيقا)
# ═══════════════════════════════════════════════════════════════
def make_request(method, url, max_attempts=3, proxies=None, **kwargs):
    kwargs.setdefault("timeout", 12)
    for attempt in range(max_attempts):
        try:
            active_px = proxies if attempt < 2 else None
            r = requests.request(method, url, proxies=active_px, **kwargs)
            if r.status_code == 429:
                time.sleep(1 + attempt)
                continue
            return r
        except Exception:
            time.sleep(1)
    return None


def req_otp(msisdn, proxies=None):
    url = f"{BASE_URL}/oauth2/registration"
    params = {"msisdn": msisdn, "client_id": CLIENT_ID, "scope": "smsotp"}
    payload = {"consent-agreement": [{"marketing-notifications": False}], "is-consent": True}
    last_error = "network_error"
    for attempt in range(3):
        try:
            active_px = proxies if attempt < 2 else None
            r = requests.post(url, params=params, json=payload, headers=HEADERS, proxies=active_px, timeout=15)
            if r.status_code == 429:
                last_error = "rate_limit_429"
                time.sleep(1 + attempt)
                continue
            if r.status_code in [200, 201, 202]:
                body = r.json() if r.text else {}
                if isinstance(body, dict):
                    err = str(body.get("error", "")).lower()
                    msg = str(body.get("message", "")).lower()
                    status = str(body.get("status", "")).lower()
                    if status in ["failed", "error", "failure", "ko", "false"]:
                        return False, "send_failed"
                    if "not known" in msg or "not registered" in msg or "not found" in msg:
                        return False, "not_djezzy"
                    if "invalid" in msg and ("number" in msg or "msisdn" in msg):
                        return False, "invalid_number"
                    if "too many" in msg or "limit" in msg or "blocked" in msg:
                        return False, "rate_limit_429"
                    if err and err not in ["", "none", "null", "false"]:
                        return False, "send_failed"
                otp_cache[msisdn] = time.time() + OTP_TTL_SECONDS
                return True, "success"
            if r.status_code == 400:
                try:
                    msg = r.json().get("message", "").lower()
                    if "not known" in msg:
                        return False, "not_djezzy"
                except Exception:
                    pass
                return False, "invalid_number"
            if r.status_code in [403, 404]:
                return False, "not_djezzy"
            last_error = f"HTTP_{r.status_code}"
            time.sleep(1)
        except requests.exceptions.Timeout:
            last_error = "timeout"
            time.sleep(1)
        except requests.exceptions.ConnectionError:
            last_error = "network_error"
            time.sleep(1)
        except Exception as e:
            last_error = f"error_{str(e)[:25]}"
            time.sleep(1)
    return False, last_error


def is_otp_valid(msisdn):
    exp = otp_cache.get(msisdn)
    if not exp:
        return False
    return time.time() <= exp


def login_otp(mobile, otp, proxies=None):
    key = f"{mobile}_{otp}"
    if key in token_cache:
        return token_cache[key]
    payload = {
        "otp": otp,
        "mobileNumber": mobile,
        "scope": "djezzyAppV2",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "mobile",
    }
    hdrs = {"User-Agent": "MobileApp/3.0.7", "Content-Type": "application/x-www-form-urlencoded"}
    r = make_request("POST", f"{BASE_URL}/oauth2/token", data=payload, headers=hdrs, proxies=proxies, max_attempts=3)
    if r and r.status_code == 200:
        token = f"Bearer {r.json().get('access_token')}"
        token_cache[key] = token
        return token
    return None


def get_balance(token, phone, proxies=None):
    if phone in balance_cache:
        return balance_cache[phone]
    try:
        h = {**HEADERS, "authorization": token}
        r = make_request("GET", f"{BASE_URL}/api/v1/subscribers/main-balance/{phone}", headers=h, proxies=proxies, max_attempts=2)
        data = {"main": None, "subscription_name": "غير معروف"}
        if r and r.status_code == 200:
            md = r.json()
            data["main"] = md
            try:
                ci = md["data"]["customerInformations"]
                name_obj = ci.get("subscriptionType", {}).get("name", {})
                data["subscription_name"] = name_obj.get("ar", name_obj.get("fr", "غير معروف"))
            except Exception:
                pass
        balance_cache[phone] = data
        return data
    except Exception:
        return None


def activate_6gb(token, phone, code, proxies=None):
    h = {**HEADERS, "authorization": token}
    url = f"{BASE_URL}/api/v1/services/walk/activate-reward/{phone}"
    r = make_request("POST", url, json={"packageCode": code}, headers=h, proxies=proxies, max_attempts=3)
    if r:
        logger.info(f"ACTIVATE {phone}: {r.status_code} - {r.text[:200]}")
    return bool(r and r.status_code in [200, 201, 202, 409])


def format_balance(bd):
    if not bd:
        return "<b>❌ فشل جلب الرصيد</b>"
    main = "0.00 دج"
    if bd.get("main"):
        try:
            main = f"{bd['main']['data']['mainBalance']:.2f} دج"
        except Exception:
            pass
    return f"<b>💰 الرصيد: {main}</b>"


# ═══════════════════════════════════════════════════════════════
#  🎨 القوائم والأزرار الشفافة المتحركة
# ═══════════════════════════════════════════════════════════════
def main_menu_markup(uid):
    mk = types.InlineKeyboardMarkup(row_width=2)
    mk.add(
        mk_btn("📱 تفعيل 6 جيقا", callback_data="start_activate", style="success"),
        mk_btn("💰 رصيدي", callback_data="check_balance", style="primary"),
    )
    mk.add(
        mk_btn("📢 القناة", url=CHANNEL_URL, style="primary"),
        mk_btn("👥 المجموعة", url=GROUP_URL, style="primary"),
    )
    if is_owner(uid):
        mk.add(mk_btn("⚙️ لوحة تحكم الأدمن", callback_data="admin_panel", style="danger"))
    return mk


def show_single_offer_menu(cid, dp, sub_name):
    mk = types.InlineKeyboardMarkup(row_width=1)
    mk.add(
        mk_btn("🎁 تفعيل 6 جيقا 24 ساعة", callback_data="confirm_6gb", style="success"),
        mk_btn("💰 رصيدي", callback_data="check_balance", style="primary"),
        mk_btn("🏠 القائمة الرئيسية", callback_data="back_main", style="danger"),
    )
    txt = (
        f"<b>📱 {mask_phone(dp)}</b>\n"
        f"<b>📶 {sub_name}</b>\n\n"
        f"<b>✨ يمكنك تفعيل عرض 6 جيقا (24 ساعة) الآن:</b>"
    )
    bot.send_message(cid, txt, reply_markup=mk)


# ═══════════════════════════════════════════════════════════════
#  🚀 الأوامر الأساسية
# ═══════════════════════════════════════════════════════════════
@bot.message_handler(commands=["admin", "panel", "control"], func=is_private)
def cmd_admin(m):
    if not is_owner(m.from_user.id):
        return
    show_admin(m.chat.id)


@bot.message_handler(commands=["start"], func=is_private)
def cmd_start(m):
    cid = m.chat.id
    if cid in processing_users:
        return
    processing_users.add(cid)
    try:
        pending_admin_action.pop(cid, None)
        add_user(m.from_user.id, m.from_user.username, m.from_user.first_name)

        if not bot_running and not is_owner(m.from_user.id):
            bot.send_message(cid, "<b>🔴 البوت متوقف حاليًا.</b>")
            return

        if maintenance_mode and not is_owner(m.from_user.id):
            bot.send_message(cid, "<b>🔧 البوت في الصيانة حاليًا.</b>")
            return

        if not check_all_subs(m.from_user.id):
            bot.reply_to(
                m,
                "<b>🔒 اشترك في القنوات الرسمية أولًا:</b>",
                reply_markup=get_sub_markup_for_user(m.from_user.id),
            )
            return

        name = m.from_user.first_name or "المستخدم"
        txt = (
            f"<b>✨ أهلاً بك {name} في {BOT_NAME}</b>\n\n"
            f"• مدة صلاحية رمز OTP: <b>10 دقائق</b>\n"
            f"• العرض المتاح: <b>6 جيقا / 24 ساعة</b>"
        )
        bot.send_message(cid, txt, reply_markup=main_menu_markup(cid))
    finally:
        processing_users.discard(cid)


def begin_phone_flow(cid):
    user_sessions.pop(cid, None)
    user_numbers.pop(cid, None)
    msg = bot.send_message(cid, "<b>📲 أرسل رقم هاتفك جيزي (مثال: 07XXXXXXXX):</b>")
    bot.register_next_step_handler(msg, handle_phone)


# ═══════════════════════════════════════════════════════════════
#  📞 معالجة الرقم والرمز (صلاحية 10 دقائق)
# ═══════════════════════════════════════════════════════════════
def handle_phone(m):
    cid = m.chat.id
    if not is_private(m):
        return
    text = (m.text or "").strip()
    if text.startswith("/"):
        if text == "/start":
            cmd_start(m)
        elif text in ["/admin", "/panel", "/control"]:
            cmd_admin(m)
        return

    if cid in pending_admin_action or cid in processing_users:
        return
    processing_users.add(cid)
    try:
        if not text.isdigit() or len(text) < 10:
            bot.send_message(cid, "<b>❌ رقم غير صحيح، أعد المحاولة:</b>", reply_markup=main_menu_markup(cid))
            return

        fp = format_num(text)
        dp = format_phone(text)
        px = get_user_proxy(cid)
        user_numbers[cid] = {"formatted": fp, "display": dp, "proxies": px}

        status = bot.send_message(cid, "<b>📲 جاري إرسال رمز التحقق...</b>")
        mk = types.InlineKeyboardMarkup(row_width=2)
        mk.add(
            mk_btn("🔄 إعادة إرسال", callback_data="resend_otp", style="primary"),
            mk_btn("❌ إلغاء", callback_data="cancel_op", style="danger"),
        )

        fut = executor.submit(req_otp, fp, px)
        try:
            ok, err = fut.result(timeout=60)
        except Exception:
            ok, err = False, "timeout"

        if not ok:
            errs = {
                "not_djezzy": "<b>❌ هذا الرقم ليس من شبكة جيزي.</b>",
                "rate_limit_429": "<b>⛔ تم حظر الطلبات مؤقتًا (429).</b>",
                "network_error": "<b>⚠️ مشكلة في الاتصال.</b>",
                "invalid_number": "<b>❌ رقم غير صالح.</b>",
                "timeout": "<b>⏱️ انتهى وقت الاتصال.</b>",
            }
            bot.edit_message_text(errs.get(err, f"<b>❌ فشل الإرسال:</b> <code>{err}</code>"), cid, status.message_id, reply_markup=mk)
            return

        bot.edit_message_text(
            "<b>✅ تم إرسال رمز التحقق!</b>\n"
            "⏳ صلاحية الرمز: <b>10 دقائق</b>\n\n"
            "<b>📨 أدخل رمز OTP الآن:</b>",
            cid,
            status.message_id,
            reply_markup=mk,
        )
        bot.register_next_step_handler(status, process_otp)
    finally:
        processing_users.discard(cid)


def process_otp(m):
    cid = m.chat.id
    if not is_private(m):
        return
    text = (m.text or "").strip()
    if text.startswith("/"):
        if text == "/start":
            cmd_start(m)
        elif text in ["/admin", "/panel", "/control"]:
            cmd_admin(m)
        return

    if cid in processing_users:
        return
    processing_users.add(cid)
    try:
        pd = user_numbers.get(cid)
        if not pd:
            bot.send_message(cid, "<b>❌ انتهت الجلسة، اضغط على تفعيل 6 جيقا.</b>", reply_markup=main_menu_markup(cid))
            return

        if not is_otp_valid(pd["formatted"]):
            bot.send_message(cid, "<b>⌛ انتهت صلاحية رمز OTP (10 دقائق). أعد الإرسال.</b>", reply_markup=main_menu_markup(cid))
            return

        if not text.isdigit() or len(text) < 4:
            bot.send_message(cid, "<b>❌ الرمز غير صحيح، أعد إدخاله:</b>")
            bot.register_next_step_handler(m, process_otp)
            return

        px = pd.get("proxies") or get_user_proxy(cid)
        sm = bot.send_message(cid, "<b>🔄 جاري التحقق...</b>")
        token = login_otp(pd["formatted"], text, proxies=px)
        try:
            bot.delete_message(cid, sm.message_id)
        except Exception:
            pass

        if not token:
            bot.send_message(cid, "<b>❌ الرمز خاطئ أو منتهي.</b>", reply_markup=main_menu_markup(cid))
            return

        user_sessions[cid] = {
            "phone": pd["formatted"],
            "display_phone": pd["display"],
            "token": token,
            "proxies": px,
        }
        user_numbers.pop(cid, None)

        bd = get_balance(token, pd["formatted"], proxies=px)
        sub_name = bd.get("subscription_name", "غير معروف") if bd else "غير معروف"
        show_single_offer_menu(cid, pd["display"], sub_name)
    finally:
        processing_users.discard(cid)


# ═══════════════════════════════════════════════════════════════
#  🎛️ معالجة الأزرار الشفافة
# ═══════════════════════════════════════════════════════════════
@bot.callback_query_handler(func=lambda c: True)
def cb(call):
    cid = call.from_user.id
    data = call.data
    mid = call.message.message_id

    if call.message.chat.type != "private":
        bot.answer_callback_query(call.id, "🔒 البوت يعمل في الخاص فقط.", show_alert=True)
        return

    if data == "check_sub":
        if check_all_subs(cid):
            bot.answer_callback_query(call.id, "✅ تم التحقق من الاشتراك!")
            try:
                bot.delete_message(cid, mid)
            except Exception:
                pass
            cmd_start(call.message)
        else:
            bot.answer_callback_query(call.id, "❌ لم تشترك في جميع القنوات.", show_alert=True)
        return

    if data == "start_activate":
        bot.answer_callback_query(call.id)
        begin_phone_flow(cid)
        return

    if data == "back_main":
        bot.answer_callback_query(call.id)
        edit_or_send(cid, mid, f"<b>✨ {BOT_NAME}</b>\nاختر من الأزرار أدناه:", main_menu_markup(cid))
        return

    if data == "cancel_op":
        user_numbers.pop(cid, None)
        user_proxies.pop(cid, None)
        bot.answer_callback_query(call.id, "❌ تم الإلغاء")
        edit_or_send(cid, mid, f"<b>✨ {BOT_NAME}</b>", main_menu_markup(cid))
        return

    if data == "resend_otp":
        pd = user_numbers.get(cid)
        if not pd:
            bot.answer_callback_query(call.id, "❌ لا يوجد رقم قيد التسجيل.", show_alert=True)
            return
        bot.answer_callback_query(call.id, "🔄 جاري إعادة الإرسال...")
        fut = executor.submit(req_otp, pd["formatted"], pd.get("proxies"))
        try:
            ok, err = fut.result(timeout=60)
        except Exception:
            ok, err = False, "timeout"
        bot.answer_callback_query(call.id, "✅ تم الإرسال (10 دقائق)" if ok else f"❌ {err}", show_alert=not ok)
        return

    if data == "check_balance":
        sess = user_sessions.get(cid)
        if not sess:
            bot.answer_callback_query(call.id, "❌ سجل دخولك أولًا عبر تفعيل 6 جيقا.", show_alert=True)
            return
        bot.answer_callback_query(call.id, "🔄 جاري جلب الرصيد...")
        bd = get_balance(sess["token"], sess["phone"], proxies=sess.get("proxies"))
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🔙 رجوع", callback_data="back_main", style="danger"))
        edit_or_send(cid, mid, format_balance(bd), mk)
        return

    if data == "confirm_6gb":
        sess = user_sessions.get(cid)
        if not sess:
            bot.answer_callback_query(call.id, "❌ انتهت الجلسة.", show_alert=True)
            return
        edit_or_send(cid, mid, "<b>🔄 جاري تفعيل عرض 6 جيقا...</b>")
        ok = activate_6gb(sess["token"], sess["phone"], SINGLE_OFFER["code"], proxies=sess.get("proxies"))
        if ok:
            result_msg = "<b>🎉 تم تفعيل 6 جيقا بنجاح!</b>\n⏰ صالحة لمدة 24 ساعة."
            save_registered({
                "user_id": cid,
                "phone": sess["display_phone"],
                "offer": SINGLE_OFFER["name"],
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            try:
                bot.send_message(LOGS_CHANNEL_USERNAME, f"⚡ تفعيل ناجح لـ <code>{mask_phone(sess['display_phone'])}</code>")
            except Exception:
                pass
        else:
            result_msg = "<b>❌ فشل تفعيل العرض.</b>"
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🏠 القائمة الرئيسية", callback_data="back_main", style="primary"))
        edit_or_send(cid, mid, result_msg, mk)
        bot.answer_callback_query(call.id)
        return

    if is_owner(cid) and (data == "admin_panel" or data.startswith("adm_")):
        handle_admin_cb(call)


# ═══════════════════════════════════════════════════════════════
#  ⚙️ لوحة تحكم الأدمن الكاملة
# ═══════════════════════════════════════════════════════════════
def show_admin(cid, mid=None):
    users = load_users()
    regs = load_json(REGISTERED_FILE, [])
    pxs = load_proxies()
    chs = load_channels()
    cfgs = sorted(os.listdir(CONFIGS_DIR))

    mk = types.InlineKeyboardMarkup(row_width=2)
    mk.add(
        mk_btn(f"{'🟢 البوت يعمل' if bot_running else '🔴 البوت متوقف'}", callback_data="adm_toggle_bot", style="primary"),
        mk_btn(f"{'🔴 صيانة مفعلة' if maintenance_mode else '🟢 صيانة مغلقة'}", callback_data="adm_toggle_maint", style="primary"),
    )
    mk.add(
        mk_btn(f"🌐 إضافة بروكسيات ({len(pxs)})", callback_data="adm_add_proxies", style="success"),
        mk_btn(f"📁 ملفات الكونفيج ({len(cfgs)})", callback_data="adm_configs_menu", style="success"),
    )
    mk.add(
        mk_btn(f"📢 القنوات ({len(chs)})", callback_data="adm_channels_menu", style="primary"),
        mk_btn("📣 إذاعة عامة", callback_data="adm_broadcast", style="primary"),
    )
    mk.add(
        mk_btn("📊 إحصائيات شاملة", callback_data="adm_stats", style="success"),
        mk_btn("👥 المشتركين (ID/User)", callback_data="adm_users_list", style="primary"),
    )
    mk.add(
        mk_btn("📢 القناة", url=CHANNEL_URL),
        mk_btn("👥 المجموعة", url=GROUP_URL),
    )
    mk.add(mk_btn("🔙 رجوع", callback_data="back_main", style="danger"))

    txt = (
        f"<b>⚙️ لوحة تحكم {BOT_NAME}</b>\n\n"
        f"• المشتركون: <code>{len(users)}</code> | التفعيلات: <code>{len(regs)}</code>\n"
        f"• البروكسيات: <code>{len(pxs)}</code> | الكونفيج: <code>{len(cfgs)}</code>"
    )
    edit_or_send(cid, mid, txt, mk)


def handle_admin_cb(call):
    global bot_running, maintenance_mode
    cid = call.from_user.id
    mid = call.message.message_id
    data = call.data

    if data == "admin_panel":
        bot.answer_callback_query(call.id)
        show_admin(cid, mid)
        return

    if data == "adm_toggle_bot":
        bot_running = not bot_running
        s = load_json(SETTINGS_FILE, {"maintenance": False, "bot_running": True})
        s["bot_running"] = bot_running
        save_json(SETTINGS_FILE, s)
        bot.answer_callback_query(call.id, "تم التحديث")
        show_admin(cid, mid)
        return

    if data == "adm_toggle_maint":
        maintenance_mode = not maintenance_mode
        s = load_json(SETTINGS_FILE, {"maintenance": False, "bot_running": True})
        s["maintenance"] = maintenance_mode
        save_json(SETTINGS_FILE, s)
        bot.answer_callback_query(call.id, "تم التحديث")
        show_admin(cid, mid)
        return

    if data == "adm_add_proxies":
        pending_admin_action[cid] = "add_proxies"
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🔙 إلغاء", callback_data="admin_panel", style="danger"))
        edit_or_send(cid, mid, "<b>🌐 أرسل البروكسيات (نص أو ملف .txt):</b>", mk)
        bot.answer_callback_query(call.id)
        return

    if data == "adm_configs_menu":
        cfgs = sorted(os.listdir(CONFIGS_DIR))
        mk = types.InlineKeyboardMarkup(row_width=1)
        mk.add(mk_btn("➕ إضافة ملف كونفيج", callback_data="adm_cfg_add", style="success"))
        for idx, fn in enumerate(cfgs):
            mk.add(mk_btn(f"🗑️ حذف {fn}", callback_data=f"adm_cfg_del_{idx}", style="danger"))
        mk.add(mk_btn("🔙 رجوع", callback_data="admin_panel", style="primary"))
        edit_or_send(cid, mid, f"<b>📁 ملفات الكونفيج ({len(cfgs)}):</b>", mk)
        bot.answer_callback_query(call.id)
        return

    if data == "adm_cfg_add":
        pending_admin_action[cid] = "add_config"
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🔙 إلغاء", callback_data="adm_configs_menu", style="danger"))
        edit_or_send(cid, mid, "<b>📄 أرسل ملف الكونفيج (مستند .json / .txt):</b>", mk)
        bot.answer_callback_query(call.id)
        return

    if data.startswith("adm_cfg_del_"):
        idx = int(data.replace("adm_cfg_del_", ""))
        cfgs = sorted(os.listdir(CONFIGS_DIR))
        if 0 <= idx < len(cfgs):
            os.remove(os.path.join(CONFIGS_DIR, cfgs[idx]))
            bot.answer_callback_query(call.id, f"تم حذف {cfgs[idx]}")
        call.data = "adm_configs_menu"
        handle_admin_cb(call)
        return

    if data == "adm_channels_menu":
        chs = load_channels()
        mk = types.InlineKeyboardMarkup(row_width=1)
        mk.add(mk_btn("➕ إضافة قناة", callback_data="adm_ch_add", style="success"))
        for idx, ch in enumerate(chs):
            mk.add(mk_btn(f"❌ حذف {ch}", callback_data=f"adm_ch_del_{idx}", style="danger"))
        mk.add(mk_btn("🔙 رجوع", callback_data="admin_panel", style="primary"))
        edit_or_send(cid, mid, "<b>📢 قنوات الاشتراك الإجباري:</b>", mk)
        bot.answer_callback_query(call.id)
        return

    if data == "adm_ch_add":
        pending_admin_action[cid] = "add_channel"
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🔙 إلغاء", callback_data="adm_channels_menu", style="danger"))
        edit_or_send(cid, mid, "<b>📢 أرسل معرف القناة (مثال: @channel):</b>", mk)
        bot.answer_callback_query(call.id)
        return

    if data.startswith("adm_ch_del_"):
        idx = int(data.replace("adm_ch_del_", ""))
        chs = load_channels()
        if 0 <= idx < len(chs):
            chs.pop(idx)
            save_channels(chs)
            bot.answer_callback_query(call.id, "تم الحذف")
        call.data = "adm_channels_menu"
        handle_admin_cb(call)
        return

    if data == "adm_broadcast":
        pending_admin_action[cid] = "broadcast"
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🔙 إلغاء", callback_data="admin_panel", style="danger"))
        edit_or_send(cid, mid, "<b>📣 أرسل نص الإذاعة:</b>", mk)
        bot.answer_callback_query(call.id)
        return

    if data == "adm_stats":
        users = load_users()
        regs = load_json(REGISTERED_FILE, [])
        txt = (
            f"<b>📊 إحصائيات {BOT_NAME}</b>\n\n"
            f"• حالة البوت: <b>{'يعمل' if bot_running else 'متوقف'}</b>\n"
            f"• الصيانة: <b>{'مفعلة' if maintenance_mode else 'مغلقة'}</b>\n"
            f"• القناة: {CHANNEL_URL}\n"
            f"• المجموعة: {GROUP_URL}\n"
            f"• عدد المشتركين: <code>{len(users)}</code>\n"
            f"• عدد التفعيلات: <code>{len(regs)}</code>\n"
            f"• عدد البروكسيات: <code>{len(load_proxies())}</code>"
        )
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🔙 رجوع", callback_data="admin_panel", style="primary"))
        edit_or_send(cid, mid, txt, mk)
        bot.answer_callback_query(call.id)
        return

    if data == "adm_users_list":
        users = load_users()[-30:]
        lines = [
            f"• <code>{u.get('id')}</code> | @{u.get('username') or 'بدون'} | {u.get('first_name') or ''}"
            for u in users
        ]
        txt = "<b>👥 آخر المشتركين:</b>\n" + ("\n".join(lines) if lines else "لا يوجد.")
        mk = types.InlineKeyboardMarkup()
        mk.add(mk_btn("🔙 رجوع", callback_data="admin_panel", style="primary"))
        edit_or_send(cid, mid, txt, mk)
        bot.answer_callback_query(call.id)


@bot.message_handler(content_types=["document"], func=is_private)
def handle_admin_doc(m):
    cid = m.from_user.id
    if not is_owner(cid):
        return
    action = pending_admin_action.get(cid)
    if action == "add_proxies":
        pending_admin_action.pop(cid, None)
        info = bot.get_file(m.document.file_id)
        raw = bot.download_file(info.file_path).decode("utf-8", errors="ignore")
        added = append_proxies(raw.splitlines())
        bot.reply_to(m, f"✅ تمت إضافة <b>{added}</b> بروكسي جديد.", reply_markup=main_menu_markup(cid))
    elif action == "add_config":
        pending_admin_action.pop(cid, None)
        fname = os.path.basename(m.document.file_name or f"cfg_{int(time.time())}.json")
        info = bot.get_file(m.document.file_id)
        data = bot.download_file(info.file_path)
        with open(os.path.join(CONFIGS_DIR, fname), "wb") as fp:
            fp.write(data)
        bot.reply_to(m, f"✅ تم حفظ الكونفيج <code>{fname}</code>.", reply_markup=main_menu_markup(cid))


@bot.message_handler(func=lambda m: is_private(m) and m.from_user.id in pending_admin_action)
def handle_admin_text(m):
    cid = m.from_user.id
    action = pending_admin_action.pop(cid, None)
    text = (m.text or "").strip()
    if action == "add_proxies":
        added = append_proxies(text.splitlines())
        bot.reply_to(m, f"✅ تمت إضافة <b>{added}</b> بروكسي جديد.", reply_markup=main_menu_markup(cid))
    elif action == "add_channel":
        ch = text if text.startswith("@") else f"@{text}"
        chs = load_channels()
        if ch not in chs:
            chs.append(ch)
            save_channels(chs)
        bot.reply_to(m, f"✅ تمت إضافة القناة <code>{ch}</code>.", reply_markup=main_menu_markup(cid))
    elif action == "broadcast":
        users = load_users()
        sent = fail = 0
        for u in users:
            try:
                bot.send_message(u["id"], text, parse_mode="HTML")
                sent += 1
                time.sleep(0.05)
            except Exception:
                fail += 1
        bot.reply_to(m, f"✅ الإذاعة: نجح <code>{sent}</code> | فشل <code>{fail}</code>", reply_markup=main_menu_markup(cid))


# ═══════════════════════════════════════════════════════════════
#  🚀 التشغيل
# ═══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    init_seed_proxies()
    logger.info(f"{BOT_NAME} starting...")
    while True:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=60)
        except Exception as e:
            logger.error(f"Polling error: {e}")
            time.sleep(5)
