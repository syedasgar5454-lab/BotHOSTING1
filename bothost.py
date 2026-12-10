#!/usr/bin/env python3
# BotHost - Telegram bot hosting bot
# Install: pip install python-telegram-bot==20.7
# Run:     python bothost.py

import os, sys, time, sqlite3, subprocess, signal, re, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler,
                          MessageHandler, ContextTypes, filters)

TOKEN = os.environ.get("TOKEN", "9235066656:AAHgy6_su4fJP-yQYSDpRUZ4K2ujbiV6-ak")
ADMIN_ID = int(os.environ.get("7097654045", "7097654045"))  # apni Telegram numeric ID
TRIAL_HOURS = 5               # free trial
REFER_BONUS_HOURS = 24        # har refer par bonus
MAX_BOTS = 3                  # ek user ke max bots
MAX_SIZE = 2 * 1024 * 1024    # 2 MB
BOTS_DIR = "user_bots"
os.makedirs(BOTS_DIR, exist_ok=True)

# Rules: in cheezon wali file block hogi
BAD_PATTERNS = [
    r"rm\s+-rf", r"shutil\.rmtree", r"os\.system", r"subprocess",
    r"eval\(", r"exec\(", r"__import__", r"socket\.", r"/etc/passwd",
    r"ddos", r"spam", r"\bmadarchod\b", r"\bbhosdi", r"\bchutiya\b",
]

db = sqlite3.connect("bothost.db", check_same_thread=False)
db.execute("""CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, expiry REAL, ref_by INTEGER, refs INTEGER DEFAULT 0, channel TEXT)""")
db.execute("""CREATE TABLE IF NOT EXISTS bots(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, file TEXT, pid INTEGER, blocked INTEGER DEFAULT 0)""")
db.commit()


def get_user(uid):
    return db.execute("SELECT expiry, refs, channel FROM users WHERE id=?", (uid,)).fetchone()


def left_text(expiry):
    s = int(expiry - time.time())
    if s <= 0:
        return "Expired"
    return f"{s // 3600}h {(s % 3600) // 60}m left"


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def menu(uid=None):
    rows = [
        [InlineKeyboardButton("🤖 My Bots", callback_data="mybots"),
         InlineKeyboardButton("➕ Deploy Bot", callback_data="deploy")],
        [InlineKeyboardButton("🎁 Refer & Earn", callback_data="refer"),
         InlineKeyboardButton("🆔 My ID", callback_data="myid")],
        [InlineKeyboardButton("➕ Add Channel", callback_data="channel")],
        [InlineKeyboardButton("🤖 Ask AI", callback_data="ai")],
        [InlineKeyboardButton("💎 Subscription", callback_data="sub")],
    ]
    if uid == ADMIN_ID:
        rows.append([InlineKeyboardButton("👑 Admin Panel", callback_data="admin")])
    return InlineKeyboardMarkup(rows)


def admin_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Stats", callback_data="a_stats"),
         InlineKeyboardButton("👥 Users", callback_data="a_users")],
        [InlineKeyboardButton("💎 Plan do", callback_data="a_grant"),
         InlineKeyboardButton("📢 Broadcast", callback_data="a_bcast")],
        [InlineKeyboardButton("🤖 Running Bots", callback_data="a_bots")],
    ])


def apply_grant(uid, days):
    u = get_user(uid)
    base = max(u[0], time.time()) if u else time.time()
    db.execute("INSERT OR IGNORE INTO users(id, expiry) VALUES(?,?)", (uid, base))
    db.execute("UPDATE users SET expiry=? WHERE id=?", (base + days * 86400, uid))
    db.commit()


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not get_user(uid):
        ref = None
        if ctx.args and ctx.args[0].isdigit() and int(ctx.args[0]) != uid:
            ref = int(ctx.args[0])
        db.execute("INSERT INTO users(id, expiry, ref_by) VALUES(?,?,?)",
                   (uid, time.time() + TRIAL_HOURS * 3600, ref))
        if ref and get_user(ref):
            db.execute("UPDATE users SET expiry=expiry+?, refs=refs+1 WHERE id=?",
                       (REFER_BONUS_HOURS * 3600, ref))
            try:
                await ctx.bot.send_message(ref, f"🎉 Naya refer mila! +{REFER_BONUS_HOURS}h bonus.")
            except Exception:
                pass
        db.commit()
    expiry = get_user(uid)[0]
    await update.effective_message.reply_text(
        f"Welcome to BotHost!\nHost your Telegram bots 24x7.\n\n"
        f"Plan: {'Free trial' if expiry > time.time() else 'Expired'}, {left_text(expiry)}\n"
        f"Your ID: {uid}", reply_markup=menu(uid))


def scan(path):
    with open(path, "r", errors="ignore") as f:
        code = f.read().lower()
    for p in BAD_PATTERNS:
        if re.search(p, code):
            return False
    return True


async def buttons(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    d = q.data
    user = get_user(uid)
    if not user:
        await q.message.reply_text("Pehle /start dabao.")
        return

    if d.startswith("a") and d in ("admin", "a_stats", "a_users", "a_grant", "a_bcast", "a_bots"):
        if uid != ADMIN_ID:
            return
        if d == "admin":
            await q.message.reply_text("👑 Admin Panel", reply_markup=admin_menu())
        elif d == "a_stats":
            total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            active = db.execute("SELECT COUNT(*) FROM users WHERE expiry>?", (time.time(),)).fetchone()[0]
            nbots = db.execute("SELECT COUNT(*) FROM bots").fetchone()[0]
            running = sum(1 for (p,) in db.execute("SELECT pid FROM bots WHERE pid IS NOT NULL").fetchall() if alive(p))
            await q.message.reply_text(
                f"📊 Stats\n\nTotal users: {total}\nActive plan: {active}\n"
                f"Total bots: {nbots}\nRunning bots: {running}")
        elif d == "a_users":
            rows = db.execute("SELECT id, expiry, refs FROM users ORDER BY expiry DESC LIMIT 30").fetchall()
            txt = "👥 Users (top 30)\n\n" + "\n".join(
                f"{i} | {left_text(e)} | refs {r}" for i, e, r in rows)
            await q.message.reply_text(txt or "Koi user nahi.")
        elif d == "a_grant":
            ctx.user_data["await"] = "a_grant"
            await q.message.reply_text("Aise bhejo: user_id din\nJaise: 7097654045 30")
        elif d == "a_bcast":
            ctx.user_data["await"] = "a_bcast"
            await q.message.reply_text("Sabko bhejne wala message likho:")
        elif d == "a_bots":
            rows = db.execute("SELECT id, user_id, file, pid FROM bots WHERE pid IS NOT NULL").fetchall()
            lines = [f"#{b} user {u} {os.path.basename(f)}" for b, u, f, p in rows if alive(p)]
            await q.message.reply_text("🤖 Running bots\n\n" + ("\n".join(lines) or "Koi nahi."))
        return

    if d == "mybots":
        rows = db.execute("SELECT id, file, pid FROM bots WHERE user_id=?", (uid,)).fetchall()
        if not rows:
            await q.message.reply_text("Koi bot nahi hai. ➕ Deploy Bot dabao.")
            return
        for bid, f, pid in rows:
            status = "🟢 Running" if pid and alive(pid) else "🔴 Stopped"
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("▶️ Start", callback_data=f"run_{bid}"),
                InlineKeyboardButton("⏹ Stop", callback_data=f"stop_{bid}"),
                InlineKeyboardButton("🗑 Delete", callback_data=f"del_{bid}")]])
            await q.message.reply_text(f"{os.path.basename(f)}\n{status}", reply_markup=kb)

    elif d == "deploy":
        if user[0] < time.time():
            await q.message.reply_text("⛔ Plan khatam. 💎 Subscription lo.")
            return
        n = db.execute("SELECT COUNT(*) FROM bots WHERE user_id=?", (uid,)).fetchone()[0]
        if n >= MAX_BOTS:
            await q.message.reply_text(f"Max {MAX_BOTS} bots allowed.")
            return
        ctx.user_data["await"] = "deploy"
        await q.message.reply_text("📤 Apni .py file document ke roop mein bhejo.")

    elif d == "refer":
        me = await ctx.bot.get_me()
        await q.message.reply_text(
            f"🎁 Refer & Earn\nHar refer par +{REFER_BONUS_HOURS}h free.\n"
            f"Total refers: {user[1]}\n\nLink:\nhttps://t.me/{me.username}?start={uid}")

    elif d == "myid":
        await q.message.reply_text(f"🆔 Your ID: {uid}\nPlan: {left_text(user[0])}")

    elif d == "channel":
        ctx.user_data["await"] = "channel"
        await q.message.reply_text("Apna channel username bhejo (jaise @mychannel).")

    elif d == "ai":
        await q.message.reply_text("🤖 Ask AI jaldi aa raha hai. (Yahan baad mein AI API jod sakte ho.)")

    elif d == "sub":
        await q.message.reply_text(
            "💎 Subscription\n\n• 7 din\n• 30 din\n\nKharidne ke liye admin se contact karo.")

    elif d.startswith(("run_", "stop_", "del_")):
        act, bid = d.split("_")
        row = db.execute("SELECT file, pid FROM bots WHERE id=? AND user_id=?", (bid, uid)).fetchone()
        if not row:
            return
        f, pid = row
        if act in ("stop", "del") and pid and alive(pid):
            os.kill(pid, signal.SIGTERM)
        if act == "run":
            if user[0] < time.time():
                await q.message.reply_text("⛔ Plan khatam.")
                return
            if pid and alive(pid):
                await q.message.reply_text("Already running.")
                return
            p = subprocess.Popen([sys.executable, f], cwd=os.path.dirname(f),
                                 stdout=open(f + ".log", "a"), stderr=subprocess.STDOUT)
            db.execute("UPDATE bots SET pid=? WHERE id=?", (p.pid, bid))
            db.commit()
            await q.message.reply_text("▶️ Bot start ho gaya.")
            ctx.application.create_task(watch_bot(ctx, int(bid)))
        elif act == "stop":
            db.execute("UPDATE bots SET pid=NULL WHERE id=?", (bid,))
            await q.message.reply_text("⏹ Bot band kar diya.")
        else:
            db.execute("DELETE FROM bots WHERE id=?", (bid,))
            if os.path.exists(f):
                os.remove(f)
            await q.message.reply_text("🗑 Delete ho gaya.")
        db.commit()


def run_bot(uid, path):
    p = subprocess.Popen([sys.executable, path], cwd=os.path.dirname(path),
                         stdout=open(path + ".log", "a"), stderr=subprocess.STDOUT)
    cur = db.execute("INSERT INTO bots(user_id, file, pid) VALUES(?,?,?)", (uid, path, p.pid))
    db.commit()
    return cur.lastrowid


async def watch_bot(ctx: ContextTypes.DEFAULT_TYPE, bid):
    # Crash hone par error dikhao aur (agar file rules nahi todti) restart button do.
    row = db.execute("SELECT user_id, file, pid FROM bots WHERE id=?", (bid,)).fetchone()
    if not row:
        return
    uid, path, pid = row
    while alive(pid):
        await __import__("asyncio").sleep(5)
        row = db.execute("SELECT pid FROM bots WHERE id=?", (bid,)).fetchone()
        if not row or row[0] != pid:
            return  # user ne khud stop/delete/restart kiya
    if not scan(path):
        return  # blocked file: koi auto-restart nahi
    db.execute("UPDATE bots SET pid=NULL WHERE id=?", (bid,))
    db.commit()
    log_path = path + ".log"
    tail = ""
    if os.path.exists(log_path):
        with open(log_path, "r", errors="ignore") as f:
            tail = f.read()[-500:]
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Auto-restart", callback_data=f"run_{bid}")]])
    try:
        await ctx.bot.send_message(
            uid,
            f"⚠️ Aapka bot \"{os.path.basename(path)}\" error ki wajah se band ho gaya.\n\n"
            f"Error:\n{tail}\n\n👇 Neeche button se restart kar sakte ho.",
            reply_markup=kb)
    except Exception:
        pass


async def on_file(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if ctx.user_data.get("await") != "deploy":
        return
    doc = update.message.document
    if not doc.file_name.endswith(".py") or doc.file_size > MAX_SIZE:
        await update.message.reply_text("Sirf .py file (max 2MB) bhejo.")
        return
    msg = await update.message.reply_text("⏳ Checking and deploying...")
    udir = os.path.join(BOTS_DIR, str(uid))
    os.makedirs(udir, exist_ok=True)
    path = os.path.join(udir, f"{int(time.time())}_{os.path.basename(doc.file_name)}")
    await (await doc.get_file()).download_to_drive(path)
    if not scan(path):
        os.remove(path)
        await msg.edit_text("⛔ Ye file hamare rules todti hai (abusive/spam/malicious). Block ho gayi.")
        return
    bid = run_bot(uid, path)
    ctx.user_data["await"] = None
    await msg.edit_text("✅ Bot deploy ho gaya! 🤖 My Bots mein dekho.")
    ctx.application.create_task(watch_bot(ctx, bid))


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    mode = ctx.user_data.get("await")
    if uid == ADMIN_ID and mode == "a_grant":
        try:
            t_uid, days = update.message.text.split()
            apply_grant(int(t_uid), float(days))
            ctx.user_data["await"] = None
            await update.message.reply_text("✅ Plan de diya.")
            await ctx.bot.send_message(int(t_uid), f"💎 Aapko {float(days):g} din ka plan mila!")
        except Exception:
            await update.message.reply_text("Galat format. Aise bhejo: 7097654045 30")
        return
    if uid == ADMIN_ID and mode == "a_bcast":
        ctx.user_data["await"] = None
        n = 0
        for (u,) in db.execute("SELECT id FROM users").fetchall():
            try:
                await ctx.bot.send_message(u, update.message.text)
                n += 1
            except Exception:
                pass
        await update.message.reply_text(f"📢 Sent: {n}")
        return
    if ctx.user_data.get("await") == "channel":
        ch = update.message.text.strip()
        db.execute("UPDATE users SET channel=? WHERE id=?", (ch, update.effective_user.id))
        db.commit()
        ctx.user_data["await"] = None
        await update.message.reply_text(f"✅ Channel save: {ch}")


# ---------- Admin ----------
async def grant(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/grant <user_id> <days>"""
    if update.effective_user.id != ADMIN_ID:
        return
    uid, days = int(ctx.args[0]), float(ctx.args[1])
    u = get_user(uid)
    base = max(u[0], time.time()) if u else time.time()
    db.execute("INSERT OR IGNORE INTO users(id, expiry) VALUES(?,?)", (uid, base))
    db.execute("UPDATE users SET expiry=? WHERE id=?", (base + days * 86400, uid))
    db.commit()
    await update.message.reply_text("✅ Plan de diya.")
    await ctx.bot.send_message(uid, f"💎 Aapko {days:g} din ka plan mila!")


async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text("👑 Admin Panel", reply_markup=admin_menu())


async def broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/broadcast <message>"""
    if update.effective_user.id != ADMIN_ID:
        return
    text = " ".join(ctx.args)
    n = 0
    for (uid,) in db.execute("SELECT id FROM users").fetchall():
        try:
            await ctx.bot.send_message(uid, text)
            n += 1
        except Exception:
            pass
    await update.message.reply_text(f"Sent: {n}")


def kill_expired(app_ctx=None):
    for bid, uid, pid in db.execute(
            "SELECT b.id, b.user_id, b.pid FROM bots b JOIN users u ON u.id=b.user_id "
            "WHERE u.expiry < ? AND b.pid IS NOT NULL", (time.time(),)).fetchall():
        if alive(pid):
            os.kill(pid, signal.SIGTERM)
        db.execute("UPDATE bots SET pid=NULL WHERE id=?", (bid,))
    db.commit()


async def expiry_job(ctx: ContextTypes.DEFAULT_TYPE):
    kill_expired()


class Ping(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"BotHost is alive")
    def log_message(self, *a):
        pass


def keep_alive():
    # Render free web service ke liye: port par HTTP jawab deta hai
    port = int(os.environ.get("PORT", "10000"))
    HTTPServer(("0.0.0.0", port), Ping).serve_forever()


def main():
    threading.Thread(target=keep_alive, daemon=True).start()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("grant", grant))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.Document.ALL, on_file))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.job_queue.run_repeating(expiry_job, interval=300, first=30)
    print("BotHost running...")
    app.run_polling()


if __name__ == "__main__":
    main()
