#!/usr/bin/env python3
"""Friend Compatibility App.

Standard-library-only HTTP server + SQLite.
Statements are parsed in the browser and are never sent to this server.
The server only receives the profile fields a person chooses to share:
nickname, optional city, region, languages, and interest IDs.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
MAX_BODY = 64 * 1024
SESSION_DAYS = 30
PASSWORD_ITERATIONS = 310_000

INTERESTS = [
    ("climbing", "Climbing"), ("ramen", "Ramen"), ("live-music", "Live music"),
    ("board-games", "Board games"), ("books", "Books"), ("travel", "Travel"),
    ("coffee", "Coffee"), ("cycling", "Cycling"), ("running", "Running"),
    ("yoga", "Yoga"), ("photography", "Photography"), ("cinema", "Cinema"),
    ("video-games", "Video games"), ("cooking", "Cooking"), ("baking", "Baking"),
    ("gardening", "Gardening"), ("hiking", "Hiking"), ("swimming", "Swimming"),
    ("surfing", "Surfing"), ("skiing", "Skiing & snowboarding"), ("tennis", "Tennis"),
    ("soccer", "Soccer"), ("art", "Art"), ("museums", "Museums"),
    ("dancing", "Dancing"), ("crafts", "Crafts"), ("dogs", "Dogs"),
    ("camping", "Camping"), ("fishing", "Fishing"), ("theatre", "Theatre"),
]
INTEREST_IDS = {i for i, _ in INTERESTS}
REGIONS = [
    "North America", "South America", "Europe", "Africa", "Middle East",
    "Asia", "Oceania",
]
LANGUAGES = [
    "English", "Spanish", "French", "German", "Portuguese", "Italian",
    "Dutch", "Polish", "Swedish", "Norwegian", "Danish", "Finnish",
    "Japanese", "Korean", "Mandarin", "Cantonese", "Hindi", "Urdu",
    "Bengali", "Tamil", "Arabic", "Turkish", "Hebrew", "Persian",
    "Russian", "Ukrainian", "Greek", "Czech", "Hungarian", "Romanian",
    "Thai", "Vietnamese", "Indonesian", "Malay", "Tagalog", "Swahili",
]
REPORT_REASONS = {
    "spam", "harassment", "hate", "sexual-content", "scam",
    "underage", "impersonation", "other",
}
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")

# 24 clearly-labelled demo people.  auto_yes means they say hi back at once;
# demo people never send chat replies.
DEMO_PEOPLE = [
    # nickname, city (with country), region, languages, interests, auto_yes
    ("Maya", "Kyoto, Japan", "Asia", ["Japanese", "English"], ["ramen", "books", "photography", "hiking", "coffee"], True),
    ("Liam", "Dublin, Ireland", "Europe", ["English"], ["live-music", "board-games", "cycling", "coffee"], False),
    ("Sofia", "Lisbon, Portugal", "Europe", ["Portuguese", "English", "Spanish"], ["surfing", "coffee", "books", "travel", "photography"], True),
    ("Noah", "Toronto, Canada", "North America", ["English", "French"], ["climbing", "board-games", "video-games", "camping"], False),
    ("Amara", "Lagos, Nigeria", "Africa", ["English"], ["dancing", "live-music", "books", "cooking"], True),
    ("Lucas", "Berlin, Germany", "Europe", ["German", "English"], ["cycling", "cinema", "museums", "coffee", "board-games"], False),
    ("Yuki", "Osaka, Japan", "Asia", ["Japanese"], ["ramen", "video-games", "books", "cinema"], True),
    ("Elena", "Barcelona, Spain", "Europe", ["Spanish", "English"], ["tennis", "cooking", "travel", "dancing", "swimming"], False),
    ("Mateo", "Mexico City, Mexico", "North America", ["Spanish", "English"], ["soccer", "ramen", "live-music", "cooking"], True),
    ("Priya", "Bangalore, India", "Asia", ["Hindi", "English", "Tamil"], ["books", "yoga", "gardening", "cooking", "travel"], False),
    ("Freya", "Copenhagen, Denmark", "Europe", ["Danish", "English"], ["cycling", "baking", "books", "swimming"], True),
    ("Omar", "Cairo, Egypt", "Africa", ["Arabic", "English"], ["soccer", "cinema", "coffee", "photography"], False),
    ("Isla", "Wellington, New Zealand", "Oceania", ["English"], ["hiking", "surfing", "camping", "photography", "coffee"], True),
    ("Hugo", "Lyon, France", "Europe", ["French", "English"], ["cooking", "baking", "cycling", "museums"], False),
    ("Mei", "Taipei, Taiwan", "Asia", ["Mandarin", "English"], ["ramen", "hiking", "photography", "board-games"], True),
    ("Diego", "Buenos Aires, Argentina", "South America", ["Spanish"], ["soccer", "dancing", "live-music", "books"], False),
    ("Anya", "Krakow, Poland", "Europe", ["Polish", "English"], ["climbing", "books", "theatre", "coffee"], True),
    ("Sam", "Austin, United States", "North America", ["English", "Spanish"], ["live-music", "ramen", "board-games", "dogs", "camping"], False),
    ("Zainab", "Nairobi, Kenya", "Africa", ["Swahili", "English"], ["running", "books", "gardening", "photography"], True),
    ("Felix", "Stockholm, Sweden", "Europe", ["Swedish", "English"], ["skiing", "cycling", "video-games", "coffee"], False),
    ("Rina", "Seoul, South Korea", "Asia", ["Korean", "English"], ["ramen", "cinema", "dancing", "photography"], True),
    ("Tom", "Melbourne, Australia", "Oceania", ["English"], ["surfing", "coffee", "live-music", "dogs"], False),
    ("Lucia", "Bogota, Colombia", "South America", ["Spanish", "English"], ["cycling", "dancing", "cooking", "travel"], True),
    ("Ben", "Vancouver, Canada", "North America", ["English"], ["climbing", "skiing", "hiking", "board-games", "coffee"], False),
]


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt, PASSWORD_ITERATIONS
    )
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def clean_text(value, field, minimum, maximum, required=True):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ApiError(400, f"{field} must be text.")
    value = " ".join(value.strip().split())
    if required and len(value) < minimum:
        raise ApiError(400, f"{field} is too short.")
    if len(value) > maximum:
        raise ApiError(400, f"{field} is too long.")
    if any(ord(ch) < 32 for ch in value):
        raise ApiError(400, f"{field} contains characters that are not allowed.")
    return value


def validate_profile(data):
    if not isinstance(data, dict):
        raise ApiError(400, "Profile details are missing.")
    nickname = clean_text(data.get("nickname"), "Nickname", 2, 30)
    city = clean_text(data.get("city", ""), "City", 0, 60, required=False)
    region = data.get("region")
    if region not in REGIONS:
        raise ApiError(400, "Please choose a region.")
    languages = data.get("languages")
    if (
        not isinstance(languages, list) or not 1 <= len(languages) <= 6
        or len(set(languages)) != len(languages)
        or any(lang not in LANGUAGES for lang in languages)
    ):
        raise ApiError(400, "Please choose between 1 and 6 languages.")
    interests = data.get("interests")
    if (
        not isinstance(interests, list) or not 3 <= len(interests) <= 15
        or len(set(interests)) != len(interests)
        or any(item not in INTEREST_IDS for item in interests)
    ):
        raise ApiError(400, "Please choose between 3 and 15 interests.")
    if data.get("age_confirmed") is not True:
        raise ApiError(400, "Please confirm you are 18 or older.")
    # Deliberately return only shareable profile fields.  Anything else a
    # client sends (counts, shops, dates, amounts) is dropped here.
    return {
        "nickname": nickname, "city": city, "region": region,
        "languages": languages, "interests": interests,
    }


def validate_credentials(data, creating=False):
    if not isinstance(data, dict):
        raise ApiError(400, "Email and password are required.")
    email = data.get("email")
    password = data.get("password")
    if not isinstance(email, str) or len(email) > 254 or not EMAIL_RE.match(email.strip()):
        raise ApiError(400, "Please enter a valid email address.")
    if not isinstance(password, str) or not 1 <= len(password) <= 200:
        raise ApiError(400, "Please enter your password.")
    if creating and len(password) < 10:
        raise ApiError(400, "Use a password of at least 10 characters.")
    return email.strip().lower(), password


class Store:
    def __init__(self, db_path, demo_mode=True):
        self.db_path = str(db_path)
        self.demo_mode = demo_mode
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_db()
        if demo_mode:
            self.seed_demo()

    def connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def init_db(self):
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    auto_yes INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profiles (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    nickname TEXT NOT NULL,
                    city TEXT NOT NULL DEFAULT '',
                    region TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profile_interests (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    interest_id TEXT NOT NULL,
                    PRIMARY KEY (user_id, interest_id)
                );
                CREATE TABLE IF NOT EXISTS profile_languages (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    language TEXT NOT NULL,
                    PRIMARY KEY (user_id, language)
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS likes (
                    from_user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    to_user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY (from_user, to_user)
                );
                CREATE TABLE IF NOT EXISTS hides (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    hidden_user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    PRIMARY KEY (user_id, hidden_user)
                );
                CREATE TABLE IF NOT EXISTS blocks (
                    blocker INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    blocked INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY (blocker, blocked)
                );
                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY,
                    reporter INTEGER NOT NULL,
                    reported INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '',
                    messages_snapshot TEXT NOT NULL DEFAULT '[]',
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY,
                    from_user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    to_user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    body TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    read_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS login_attempts (
                    id INTEGER PRIMARY KEY,
                    email TEXT NOT NULL,
                    ip TEXT NOT NULL,
                    attempted_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_pair
                    ON messages(from_user, to_user, id);
                CREATE INDEX IF NOT EXISTS idx_login_attempts
                    ON login_attempts(email, ip, attempted_at);
                """
            )

    def seed_demo(self):
        now = int(time.time())
        with self.connect() as conn:
            for index, (nickname, city, region, languages, interests, auto) in enumerate(DEMO_PEOPLE):
                email = f"demo-{index + 1}@demo.invalid"
                conn.execute(
                    "INSERT OR IGNORE INTO users(email,password_hash,is_demo,auto_yes,created_at)"
                    " VALUES(?,?,?,?,?)",
                    (email, "!", 1, 1 if auto else 0, now),
                )
                row = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
                uid = row["id"]
                conn.execute(
                    "INSERT INTO profiles(user_id,nickname,city,region,updated_at) VALUES(?,?,?,?,?)"
                    " ON CONFLICT(user_id) DO UPDATE SET nickname=excluded.nickname,"
                    " city=excluded.city, region=excluded.region",
                    (uid, nickname, city, region, now),
                )
                conn.execute("DELETE FROM profile_interests WHERE user_id=?", (uid,))
                conn.execute("DELETE FROM profile_languages WHERE user_id=?", (uid,))
                conn.executemany(
                    "INSERT INTO profile_interests VALUES(?,?)",
                    [(uid, item) for item in interests],
                )
                conn.executemany(
                    "INSERT INTO profile_languages VALUES(?,?)",
                    [(uid, item) for item in languages],
                )

    def save_profile(self, conn, user_id, profile):
        now = int(time.time())
        conn.execute(
            "INSERT INTO profiles(user_id,nickname,city,region,updated_at) VALUES(?,?,?,?,?)"
            " ON CONFLICT(user_id) DO UPDATE SET nickname=excluded.nickname,"
            " city=excluded.city, region=excluded.region, updated_at=excluded.updated_at",
            (user_id, profile["nickname"], profile["city"], profile["region"], now),
        )
        conn.execute("DELETE FROM profile_interests WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM profile_languages WHERE user_id=?", (user_id,))
        conn.executemany(
            "INSERT INTO profile_interests VALUES(?,?)",
            [(user_id, item) for item in profile["interests"]],
        )
        conn.executemany(
            "INSERT INTO profile_languages VALUES(?,?)",
            [(user_id, item) for item in profile["languages"]],
        )

    def profile_for(self, conn, user_id):
        row = conn.execute(
            "SELECT u.id,u.is_demo,p.nickname,p.city,p.region FROM users u"
            " JOIN profiles p ON p.user_id=u.id WHERE u.id=?", (user_id,)
        ).fetchone()
        if not row:
            return None
        interests = [r[0] for r in conn.execute(
            "SELECT interest_id FROM profile_interests WHERE user_id=? ORDER BY interest_id",
            (user_id,))]
        languages = [r[0] for r in conn.execute(
            "SELECT language FROM profile_languages WHERE user_id=? ORDER BY language",
            (user_id,))]
        return {
            "id": row["id"], "nickname": row["nickname"], "city": row["city"],
            "region": row["region"], "interests": interests,
            "languages": languages, "is_demo": bool(row["is_demo"]),
        }

    def create_session(self, conn, user_id):
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        conn.execute(
            "INSERT INTO sessions VALUES(?,?,?)",
            (token_hash, user_id, int(time.time()) + SESSION_DAYS * 86400),
        )
        return token

    def user_from_token(self, token):
        if not token:
            return None
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>?",
                (token_hash, int(time.time())),
            ).fetchone()
            return row["user_id"] if row else None

    def blocked_pair(self, conn, a, b):
        return conn.execute(
            "SELECT 1 FROM blocks WHERE (blocker=? AND blocked=?)"
            " OR (blocker=? AND blocked=?)", (a, b, b, a)
        ).fetchone() is not None

    def mutual(self, conn, a, b):
        rows = conn.execute(
            "SELECT COUNT(*) FROM likes WHERE (from_user=? AND to_user=?)"
            " OR (from_user=? AND to_user=?)", (a, b, b, a)
        ).fetchone()[0]
        return rows == 2


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FriendCompatibility/1.0"

        def log_message(self, fmt, *args):  # keep local terminal readable
            if os.environ.get("VERBOSE"):
                super().log_message(fmt, *args)

        # ---------- response helpers ----------
        def send_headers_security(self):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; "
                "style-src 'self' https://fonts.googleapis.com; "
                "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; "
                "connect-src 'self'; worker-src 'self' blob:; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
                "form-action 'self'",
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Cache-Control", "no-store")

        def send_json(self, status, payload, cookie=None):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_headers_security()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if cookie is not None:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(body)

        def session_cookie(self, token):
            secure = (
                os.environ.get("COOKIE_SECURE") == "1"
                or self.headers.get("X-Forwarded-Proto") == "https"
            )
            parts = [
                f"session={token}", "Path=/", "HttpOnly", "SameSite=Lax",
                f"Max-Age={SESSION_DAYS * 86400}",
            ]
            if secure:
                parts.append("Secure")
            return "; ".join(parts)

        def clear_cookie(self):
            return "session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"

        def current_user_id(self):
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            morsel = cookie.get("session")
            return store.user_from_token(morsel.value if morsel else None)

        def require_user(self):
            uid = self.current_user_id()
            if not uid:
                raise ApiError(401, "Please log in first.")
            return uid

        def read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                raise ApiError(400, "That request was not the right size.")
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                raise ApiError(415, "Please send JSON.")
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise ApiError(400, "That request could not be read.")
            if not isinstance(data, dict):
                raise ApiError(400, "That request could not be read.")
            return data

        def check_same_site(self):
            """Refuse state-changing requests coming from other sites."""
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").lower()
            if fetch_site in {"cross-site", "same-site"}:
                raise ApiError(403, "Requests from other sites are not accepted.")
            host = self.headers.get("Host", "")
            for header in ("Origin", "Referer"):
                value = self.headers.get(header)
                if value:
                    parsed = urlparse(value)
                    if parsed.netloc != host:
                        raise ApiError(403, "Requests from other sites are not accepted.")
                    return
            # Non-browser clients (our tests) send no Origin; browsers always
            # send Origin on POST fetch, so this does not weaken CSRF defence.

        # ---------- routing ----------
        def do_GET(self):
            try:
                parsed = urlparse(self.path)
                if parsed.path.startswith("/api/"):
                    self.handle_api_get(parsed)
                else:
                    self.serve_static(parsed.path)
            except ApiError as exc:
                self.send_json(exc.status, {"error": exc.message})
            except BrokenPipeError:
                pass

        def do_POST(self):
            self.handle_write("POST")

        def do_PUT(self):
            self.handle_write("PUT")

        def do_DELETE(self):
            self.handle_write("DELETE")

        def handle_write(self, method):
            try:
                self.check_same_site()
                parsed = urlparse(self.path)
                data = self.read_json()
                self.handle_api_write(method, parsed.path, data)
            except ApiError as exc:
                self.send_json(exc.status, {"error": exc.message})
            except BrokenPipeError:
                pass

        def serve_static(self, path):
            if path in {"/", "/index.html"}:
                target = STATIC / "index.html"
            elif path.startswith("/static/"):
                target = (STATIC / path[len("/static/"):]).resolve()
                if STATIC.resolve() not in target.parents and target != STATIC.resolve():
                    raise ApiError(404, "Not found.")
            else:
                raise ApiError(404, "Not found.")
            if not target.is_file():
                raise ApiError(404, "Not found.")
            types = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
            }
            body = target.read_bytes()
            self.send_response(200)
            self.send_headers_security()
            self.send_header("Content-Type", types.get(target.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        # ---------- GET API ----------
        def handle_api_get(self, parsed):
            path = parsed.path
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            if path == "/api/interests":
                self.send_json(200, {
                    "interests": [{"id": i, "label": label} for i, label in INTERESTS],
                    "regions": REGIONS, "languages": LANGUAGES,
                    "demo_mode": store.demo_mode,
                })
                return
            if path == "/api/me":
                uid = self.current_user_id()
                if not uid:
                    self.send_json(200, {"profile": None, "authenticated": False, "demo_mode": store.demo_mode})
                    return
                with store.connect() as conn:
                    profile = store.profile_for(conn, uid)
                self.send_json(200, {"profile": profile, "authenticated": True, "demo_mode": store.demo_mode})
                return

            uid = self.require_user()
            if path == "/api/matches":
                self.send_json(200, {"matches": self.matches(uid, query)})
            elif path == "/api/conversations":
                self.send_json(200, {"conversations": self.conversations(uid)})
            elif path == "/api/messages":
                other = self.other_id(query.get("user_id"), uid)
                self.send_json(200, {"messages": self.messages(uid, other)})
            elif path == "/api/updates":
                convos = self.conversations(uid)
                self.send_json(200, {
                    "conversations": convos,
                    "unread": sum(c["unread"] for c in convos),
                    "mutual_ids": [c["profile"]["id"] for c in convos],
                })
            else:
                raise ApiError(404, "Not found.")

        def other_id(self, value, uid):
            try:
                other = int(value)
            except (TypeError, ValueError):
                raise ApiError(400, "That person could not be found.")
            if other == uid or other <= 0:
                raise ApiError(400, "That person could not be found.")
            with store.connect() as conn:
                exists = conn.execute(
                    "SELECT 1 FROM profiles WHERE user_id=?", (other,)
                ).fetchone()
            if not exists:
                raise ApiError(404, "That person could not be found.")
            return other

        def matches(self, uid, query):
            region = query.get("region") or ""
            language = query.get("language") or ""
            interest = query.get("interest") or ""
            show_demo = query.get("demo", "1") != "0"
            if region and region not in REGIONS:
                raise ApiError(400, "That region is not available.")
            if language and language not in LANGUAGES:
                raise ApiError(400, "That language is not available.")
            if interest and interest not in INTEREST_IDS:
                raise ApiError(400, "That interest is not available.")

            with store.connect() as conn:
                me = store.profile_for(conn, uid)
                if not me:
                    raise ApiError(400, "Please finish your profile first.")
                my_interests = set(me["interests"])
                my_languages = set(me["languages"])

                # Rarity: how many profiles have each interest.
                total = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] or 1
                frequency = {
                    row[0]: row[1] for row in conn.execute(
                        "SELECT interest_id, COUNT(*) FROM profile_interests"
                        " GROUP BY interest_id")
                }

                def weight(interest_id):
                    # Rarer interests count more.
                    return math.log(1 + total / (1 + frequency.get(interest_id, 0))) + 0.25

                hidden = {r[0] for r in conn.execute(
                    "SELECT hidden_user FROM hides WHERE user_id=?", (uid,))}
                blocked = {r[0] for r in conn.execute(
                    "SELECT blocked FROM blocks WHERE blocker=?"
                    " UNION SELECT blocker FROM blocks WHERE blocked=?", (uid, uid))}
                i_liked = {r[0] for r in conn.execute(
                    "SELECT to_user FROM likes WHERE from_user=?", (uid,))}
                they_liked = {r[0] for r in conn.execute(
                    "SELECT from_user FROM likes WHERE to_user=?", (uid,))}

                candidates = conn.execute(
                    "SELECT u.id FROM users u JOIN profiles p ON p.user_id=u.id"
                    " WHERE u.id != ?", (uid,)
                ).fetchall()

                results = []
                for (other_id,) in candidates:
                    if other_id in hidden or other_id in blocked:
                        continue
                    profile = store.profile_for(conn, other_id)
                    if profile["is_demo"] and not (store.demo_mode and show_demo):
                        continue
                    if region and profile["region"] != region:
                        continue
                    if language and language not in profile["languages"]:
                        continue
                    if language and language not in my_languages:
                        continue
                    if interest and interest not in profile["interests"]:
                        continue
                    theirs = set(profile["interests"])
                    shared = my_interests & theirs
                    if not shared:
                        continue
                    unshared = my_interests ^ theirs
                    shared_weight = sum(weight(i) for i in shared)
                    unshared_weight = sum(weight(i) for i in unshared)
                    # Unshared interests lower the score.
                    score = round(100 * shared_weight / (shared_weight + 0.55 * unshared_weight))
                    if other_id in i_liked and other_id in they_liked:
                        state = "mutual"
                    elif other_id in i_liked:
                        state = "waiting"
                    elif other_id in they_liked:
                        state = "they_said_hi"
                    else:
                        state = "none"
                    results.append({
                        "profile": profile,
                        "shared_interests": sorted(shared),
                        "shared_languages": sorted(my_languages & set(profile["languages"])),
                        "score": score,
                        "state": state,
                    })
                results.sort(key=lambda item: (-item["score"], item["profile"]["nickname"].lower()))
                return results

        def conversations(self, uid):
            with store.connect() as conn:
                rows = conn.execute(
                    "SELECT l1.to_user AS other FROM likes l1"
                    " JOIN likes l2 ON l2.from_user=l1.to_user AND l2.to_user=l1.from_user"
                    " WHERE l1.from_user=?", (uid,)
                ).fetchall()
                result = []
                for (other,) in rows:
                    if store.blocked_pair(conn, uid, other):
                        continue
                    profile = store.profile_for(conn, other)
                    if not profile:
                        continue
                    last = conn.execute(
                        "SELECT body, created_at, from_user FROM messages"
                        " WHERE (from_user=? AND to_user=?) OR (from_user=? AND to_user=?)"
                        " ORDER BY id DESC LIMIT 1", (uid, other, other, uid)
                    ).fetchone()
                    unread = conn.execute(
                        "SELECT COUNT(*) FROM messages WHERE from_user=? AND to_user=?"
                        " AND read_at IS NULL", (other, uid)
                    ).fetchone()[0]
                    result.append({
                        "profile": profile,
                        "last_message": last["body"] if last else "",
                        "last_at": last["created_at"] if last else 0,
                        "unread": unread,
                    })
                result.sort(key=lambda item: -item["last_at"])
                return result

        def messages(self, uid, other):
            with store.connect() as conn:
                if store.blocked_pair(conn, uid, other):
                    raise ApiError(403, "Chat is not available with this person.")
                if not store.mutual(conn, uid, other):
                    raise ApiError(403, "Chat opens when you have both said hi.")
                conn.execute(
                    "UPDATE messages SET read_at=? WHERE from_user=? AND to_user=?"
                    " AND read_at IS NULL", (int(time.time()), other, uid))
                rows = conn.execute(
                    "SELECT id, from_user, body, created_at FROM messages"
                    " WHERE (from_user=? AND to_user=?) OR (from_user=? AND to_user=?)"
                    " ORDER BY id ASC LIMIT 500", (uid, other, other, uid)
                ).fetchall()
                return [{
                    "id": row["id"], "mine": row["from_user"] == uid,
                    "body": row["body"], "created_at": row["created_at"],
                } for row in rows]

        # ---------- write API ----------
        def handle_api_write(self, method, path, data):
            if path == "/api/signup" and method == "POST":
                email, password = validate_credentials(data, creating=True)
                profile = validate_profile(data.get("profile"))
                with store.connect() as conn:
                    existing = conn.execute(
                        "SELECT id FROM users WHERE email=?", (email,)).fetchone()
                    if existing:
                        raise ApiError(409, "An account with that email already exists. Try logging in.")
                    cursor = conn.execute(
                        "INSERT INTO users(email,password_hash,is_demo,auto_yes,created_at)"
                        " VALUES(?,?,0,0,?)", (email, hash_password(password), int(time.time())))
                    uid = cursor.lastrowid
                    store.save_profile(conn, uid, profile)
                    token = store.create_session(conn, uid)
                    saved = store.profile_for(conn, uid)
                self.send_json(201, {"profile": saved}, cookie=self.session_cookie(token))
                return

            if path == "/api/login" and method == "POST":
                email, password = validate_credentials(data)
                ip = self.client_address[0]
                now = int(time.time())
                with store.connect() as conn:
                    conn.execute(
                        "DELETE FROM login_attempts WHERE attempted_at < ?", (now - 3600,))
                    failures = conn.execute(
                        "SELECT COUNT(*) FROM login_attempts WHERE email=? AND ip=?"
                        " AND attempted_at > ?", (email, ip, now - 900)).fetchone()[0]
                    if failures >= 5:
                        raise ApiError(429, "Too many login attempts. Please wait 15 minutes.")
                    row = conn.execute(
                        "SELECT id,password_hash,is_demo FROM users WHERE email=?", (email,)
                    ).fetchone()
                    if not row or row["is_demo"] or not check_password(password, row["password_hash"]):
                        conn.execute(
                            "INSERT INTO login_attempts(email,ip,attempted_at) VALUES(?,?,?)",
                            (email, ip, now))
                        conn.commit()  # keep the failed attempt on record
                        raise ApiError(401, "Email or password is not correct.")
                    conn.execute(
                        "DELETE FROM login_attempts WHERE email=? AND ip=?", (email, ip))
                    uid = row["id"]
                    if data.get("profile") is not None:
                        store.save_profile(conn, uid, validate_profile(data["profile"]))
                    token = store.create_session(conn, uid)
                    saved = store.profile_for(conn, uid)
                self.send_json(200, {"profile": saved}, cookie=self.session_cookie(token))
                return

            if path == "/api/logout" and method == "POST":
                cookie = SimpleCookie(self.headers.get("Cookie", ""))
                morsel = cookie.get("session")
                if morsel:
                    token_hash = hashlib.sha256(morsel.value.encode()).hexdigest()
                    with store.connect() as conn:
                        conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
                self.send_json(200, {"ok": True}, cookie=self.clear_cookie())
                return

            uid = self.require_user()

            if path == "/api/profile" and method == "PUT":
                profile = validate_profile(data.get("profile"))
                with store.connect() as conn:
                    store.save_profile(conn, uid, profile)
                    saved = store.profile_for(conn, uid)
                self.send_json(200, {"profile": saved})
                return

            if path == "/api/say-hi" and method == "POST":
                other = self.other_id(data.get("user_id"), uid)
                with store.connect() as conn:
                    if store.blocked_pair(conn, uid, other):
                        raise ApiError(403, "You cannot contact this person.")
                    conn.execute("DELETE FROM hides WHERE user_id=? AND hidden_user=?", (uid, other))
                    conn.execute(
                        "INSERT OR IGNORE INTO likes VALUES(?,?,?)",
                        (uid, other, int(time.time())))
                    demo = conn.execute(
                        "SELECT is_demo,auto_yes FROM users WHERE id=?", (other,)).fetchone()
                    if demo and demo["is_demo"] and demo["auto_yes"]:
                        conn.execute(
                            "INSERT OR IGNORE INTO likes VALUES(?,?,?)",
                            (other, uid, int(time.time())))
                    mutual = store.mutual(conn, uid, other)
                self.send_json(200, {"ok": True, "mutual": mutual})
                return

            if path == "/api/hide" and method == "POST":
                other = self.other_id(data.get("user_id"), uid)
                with store.connect() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO hides VALUES(?,?)", (uid, other))
                self.send_json(200, {"ok": True})
                return

            if path == "/api/report" and method == "POST":
                other = self.other_id(data.get("user_id"), uid)
                reason = data.get("reason")
                if reason not in REPORT_REASONS:
                    raise ApiError(400, "Please choose a reason.")
                details = clean_text(data.get("details", ""), "Details", 0, 1000, required=False)
                with store.connect() as conn:
                    rows = conn.execute(
                        "SELECT from_user,body,created_at FROM messages"
                        " WHERE (from_user=? AND to_user=?) OR (from_user=? AND to_user=?)"
                        " ORDER BY id DESC LIMIT 20", (uid, other, other, uid)
                    ).fetchall()
                    snapshot = [{
                        "sender": "reporter" if row["from_user"] == uid else "reported",
                        "body": row["body"], "created_at": row["created_at"],
                    } for row in reversed(rows)]
                    conn.execute(
                        "INSERT INTO reports(reporter,reported,reason,details,"
                        "messages_snapshot,created_at) VALUES(?,?,?,?,?,?)",
                        (uid, other, reason, details, json.dumps(snapshot), int(time.time())))
                    conn.execute(
                        "INSERT OR IGNORE INTO blocks VALUES(?,?,?)",
                        (uid, other, int(time.time())))
                self.send_json(200, {"ok": True})
                return

            if path == "/api/messages" and method == "POST":
                other = self.other_id(data.get("user_id"), uid)
                body = data.get("body")
                if not isinstance(body, str) or not body.strip() or len(body.strip()) > 1000:
                    raise ApiError(400, "Write a message of up to 1,000 characters.")
                if any(ord(ch) < 32 and ch not in "\n\t" for ch in body):
                    raise ApiError(400, "That message contains characters that are not allowed.")
                with store.connect() as conn:
                    if store.blocked_pair(conn, uid, other):
                        raise ApiError(403, "Chat is not available with this person.")
                    if not store.mutual(conn, uid, other):
                        raise ApiError(403, "Chat opens when you have both said hi.")
                    cursor = conn.execute(
                        "INSERT INTO messages(from_user,to_user,body,created_at)"
                        " VALUES(?,?,?,?)", (uid, other, body.strip(), int(time.time())))
                    message_id = cursor.lastrowid
                self.send_json(201, {"ok": True, "id": message_id})
                return

            if path == "/api/delete-account" and method == "POST":
                password = data.get("password")
                if not isinstance(password, str):
                    raise ApiError(400, "Please enter your password.")
                with store.connect() as conn:
                    row = conn.execute(
                        "SELECT password_hash,is_demo FROM users WHERE id=?", (uid,)).fetchone()
                    if not row or row["is_demo"] or not check_password(password, row["password_hash"]):
                        raise ApiError(401, "Password is not correct.")
                    # Reports are removed with the account in this local version.
                    # A public launch needs a retention policy (see README).
                    conn.execute("DELETE FROM reports WHERE reporter=? OR reported=?", (uid, uid))
                    conn.execute("DELETE FROM users WHERE id=?", (uid,))
                self.send_json(200, {"ok": True}, cookie=self.clear_cookie())
                return

            raise ApiError(404, "Not found.")

    return Handler


def create_server(host="127.0.0.1", port=8000, db_path=None, demo_mode=True):
    if db_path is None:
        db_path = os.environ.get("DATABASE_PATH", str(ROOT / "data" / "app.db"))
    store = Store(db_path, demo_mode=demo_mode)
    return ThreadingHTTPServer((host, port), make_handler(store))


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    demo_mode = os.environ.get("DEMO_MODE", "1") != "0"
    server = create_server(host, port, demo_mode=demo_mode)
    print(f"Friend Compatibility App running at http://{host}:{port}")
    print("Demo people are " + ("on (clearly labelled)." if demo_mode else "off."))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
