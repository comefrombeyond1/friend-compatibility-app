"""Integration tests: real HTTP server, real SQLite, two accounts."""
import http.client
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server as app  # noqa: E402


def profile(nickname, interests, region="Europe", languages=("English",), city="Testville"):
    return {
        "nickname": nickname, "city": city, "region": region,
        "languages": list(languages), "interests": list(interests),
        "age_confirmed": True,
    }


class Client:
    def __init__(self, port):
        self.port = port
        self.cookie = None

    def request(self, method, path, body=None, headers=None, raw_headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = json.dumps(body) if body is not None else None
        hdrs = {}
        if payload is not None:
            hdrs["Content-Type"] = "application/json"
            hdrs["Origin"] = f"http://127.0.0.1:{self.port}"
        if self.cookie:
            hdrs["Cookie"] = self.cookie
        if headers:
            hdrs.update(headers)
        if raw_headers is not None:
            hdrs = raw_headers
        conn.request(method, path, body=payload, headers=hdrs)
        response = conn.getresponse()
        data = response.read()
        set_cookie = response.getheader("Set-Cookie")
        if set_cookie:
            self.cookie = set_cookie.split(";")[0]
            if "Max-Age=0" in set_cookie:
                self.cookie = None
        conn.close()
        try:
            parsed = json.loads(data or b"{}")
        except ValueError:
            parsed = {"raw": data.decode("utf-8", "replace")}
        return response.status, parsed, response.getheaders()


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = str(Path(cls.tmp.name) / "test.db")
        cls.server = app.create_server("127.0.0.1", 0, db_path=cls.db, demo_mode=True)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.tmp.cleanup()

    def signup(self, email, nickname, interests, **kwargs):
        client = Client(self.port)
        status, data, _ = client.request("POST", "/api/signup", {
            "email": email, "password": "correct horse battery",
            "profile": profile(nickname, interests, **kwargs),
        })
        self.assertEqual(status, 201, data)
        return client, data["profile"]

    def test_signup_login_and_security_headers(self):
        client, saved = self.signup(
            "ada@example.com", "Ada", ["climbing", "ramen", "books"])
        self.assertEqual(saved["nickname"], "Ada")
        self.assertNotIn("email", saved)

        status, data, headers = client.request("GET", "/api/me")
        self.assertEqual(status, 200)
        self.assertEqual(data["profile"]["nickname"], "Ada")
        header_map = {k.lower(): v for k, v in headers}
        self.assertIn("default-src 'self'", header_map["content-security-policy"])
        self.assertEqual(header_map["x-content-type-options"], "nosniff")

        # Cookie flags
        fresh = Client(self.port)
        status, _, headers = fresh.request("POST", "/api/login", {
            "email": "ada@example.com", "password": "correct horse battery"})
        self.assertEqual(status, 200)
        cookie = dict(headers).get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

        # Wrong password and duplicate signup
        bad = Client(self.port)
        status, data, _ = bad.request("POST", "/api/login", {
            "email": "ada@example.com", "password": "wrong password here"})
        self.assertEqual(status, 401)
        status, data, _ = Client(self.port).request("POST", "/api/signup", {
            "email": "ada@example.com", "password": "correct horse battery",
            "profile": profile("Ada2", ["books", "coffee", "travel"])})
        self.assertEqual(status, 409)

        # Logout really ends the session
        status, _, _ = fresh.request("POST", "/api/logout", {})
        self.assertEqual(status, 200)
        status, data, _ = fresh.request("GET", "/api/me")
        self.assertIsNone(data["profile"])

    def test_validation_and_cross_site_refusal(self):
        client = Client(self.port)
        status, data, _ = client.request("POST", "/api/signup", {
            "email": "young@example.com", "password": "correct horse battery",
            "profile": {**profile("Young", ["books", "coffee", "travel"]),
                        "age_confirmed": False}})
        self.assertEqual(status, 400)

        status, data, _ = client.request("POST", "/api/signup", {
            "email": "few@example.com", "password": "correct horse battery",
            "profile": profile("Few", ["books", "coffee"])})
        self.assertEqual(status, 400)  # fewer than 3 interests

        status, data, _ = client.request(
            "POST", "/api/signup",
            {"email": "evil@example.com", "password": "correct horse battery",
             "profile": profile("Evil", ["books", "coffee", "travel"])},
            headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

        # Extra statement-like fields are dropped, never stored or returned.
        sneaky = profile("Sneaky", ["books", "coffee", "travel"])
        sneaky.update({"counts": {"books": 9}, "shop": "Secret Shop", "amount": 42})
        status, data, _ = Client(self.port).request("POST", "/api/signup", {
            "email": "sneaky@example.com", "password": "correct horse battery",
            "profile": sneaky})
        self.assertEqual(status, 201)
        self.assertNotIn("counts", data["profile"])
        self.assertNotIn("shop", json.dumps(data))

    def test_matching_rarity_filters_and_demo(self):
        me, _ = self.signup("match-me@example.com", "Matcher",
                            ["climbing", "ramen", "books", "coffee"])
        # Rare shared interest (fishing is rare in the demo set) should beat a
        # common one when everything else is equal-ish; and unshared interests
        # should lower a score.
        rare, rare_profile = self.signup(
            "rare@example.com", "Rare", ["climbing", "ramen", "books", "coffee"])
        many, many_profile = self.signup(
            "many@example.com", "Many",
            ["climbing", "ramen", "books", "coffee", "travel", "cycling",
             "running", "yoga", "cinema", "cooking", "baking", "gardening",
             "hiking", "swimming", "surfing"])
        status, data, _ = me.request("GET", "/api/matches?demo=0")
        self.assertEqual(status, 200)
        by_id = {m["profile"]["id"]: m for m in data["matches"]}
        self.assertGreater(by_id[rare_profile["id"]]["score"],
                           by_id[many_profile["id"]]["score"])
        self.assertEqual(data["matches"][0]["profile"]["id"], rare_profile["id"])
        for match in data["matches"]:
            self.assertNotIn("email", match["profile"])

        # Filters
        status, data, _ = me.request("GET", "/api/matches?demo=1&region=Asia")
        self.assertTrue(data["matches"])
        self.assertTrue(all(m["profile"]["region"] == "Asia" for m in data["matches"]))
        status, data, _ = me.request("GET", "/api/matches?demo=1&interest=ramen")
        self.assertTrue(all("ramen" in m["profile"]["interests"] for m in data["matches"]))
        status, data, _ = me.request("GET", "/api/matches?demo=1&language=Japanese")
        # I do not speak Japanese, so a *shared* language filter finds nobody.
        self.assertEqual(data["matches"], [])

        # 24 labelled demo people exist.
        with sqlite3.connect(self.db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM users WHERE is_demo=1").fetchone()[0]
        self.assertEqual(count, 24)
        status, data, _ = me.request("GET", "/api/matches?demo=1")
        demo_matches = [m for m in data["matches"] if m["profile"]["is_demo"]]
        self.assertTrue(demo_matches)

    def test_chat_permission_mutual_and_demo_auto_yes(self):
        alice, alice_profile = self.signup(
            "alice@example.com", "Alice", ["board-games", "books", "coffee"])
        bob, bob_profile = self.signup(
            "bob@example.com", "Bob", ["board-games", "books", "travel"])

        # No chat before both say hi.
        status, _, _ = alice.request(
            "GET", f"/api/messages?user_id={bob_profile['id']}")
        self.assertEqual(status, 403)
        status, _, _ = alice.request("POST", "/api/messages", {
            "user_id": bob_profile["id"], "body": "hello?"})
        self.assertEqual(status, 403)

        status, data, _ = alice.request("POST", "/api/say-hi",
                                        {"user_id": bob_profile["id"]})
        self.assertEqual((status, data["mutual"]), (200, False))
        # Still one-sided.
        status, _, _ = bob.request("GET", f"/api/messages?user_id={alice_profile['id']}")
        self.assertEqual(status, 403)

        # Bob sees that Alice said hi, says hi back, chat opens.
        status, data, _ = bob.request("GET", "/api/matches?demo=0")
        alice_match = [m for m in data["matches"]
                       if m["profile"]["id"] == alice_profile["id"]][0]
        self.assertEqual(alice_match["state"], "they_said_hi")
        status, data, _ = bob.request("POST", "/api/say-hi",
                                      {"user_id": alice_profile["id"]})
        self.assertTrue(data["mutual"])

        status, _, _ = alice.request("POST", "/api/messages", {
            "user_id": bob_profile["id"], "body": "Hi Bob! <script>alert(1)</script>"})
        self.assertEqual(status, 201)
        status, data, _ = bob.request("GET", f"/api/messages?user_id={alice_profile['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["messages"]), 1)
        self.assertFalse(data["messages"][0]["mine"])

        # Demo person who auto-yeses: Maya likes ramen/books/coffee.
        carol, _ = self.signup("carol@example.com", "Carol",
                               ["ramen", "books", "coffee"])
        status, data, _ = carol.request("GET", "/api/matches?demo=1")
        maya = [m for m in data["matches"] if m["profile"]["nickname"] == "Maya"][0]
        status, data, _ = carol.request("POST", "/api/say-hi",
                                        {"user_id": maya["profile"]["id"]})
        self.assertTrue(data["mutual"])

    def test_hide_report_block_and_snapshot(self):
        dana, dana_profile = self.signup(
            "dana@example.com", "Dana", ["hiking", "camping", "coffee"])
        erin, erin_profile = self.signup(
            "erin@example.com", "Erin", ["hiking", "camping", "books"])
        frank, frank_profile = self.signup(
            "frank@example.com", "Frank", ["hiking", "coffee", "travel"])

        # Hide removes Frank from Dana's matches.
        dana.request("POST", "/api/hide", {"user_id": frank_profile["id"]})
        _, data, _ = dana.request("GET", "/api/matches?demo=0")
        self.assertNotIn(frank_profile["id"],
                         [m["profile"]["id"] for m in data["matches"]])

        # Dana and Erin chat, then Dana reports and blocks Erin.
        dana.request("POST", "/api/say-hi", {"user_id": erin_profile["id"]})
        erin.request("POST", "/api/say-hi", {"user_id": dana_profile["id"]})
        for i in range(25):
            dana.request("POST", "/api/messages",
                         {"user_id": erin_profile["id"], "body": f"message {i}"})
        status, _, _ = dana.request("POST", "/api/report", {
            "user_id": erin_profile["id"], "reason": "spam", "details": "test"})
        self.assertEqual(status, 200)

        # Blocked people cannot see or contact each other, either way round.
        _, data, _ = dana.request("GET", "/api/matches?demo=0")
        self.assertNotIn(erin_profile["id"], [m["profile"]["id"] for m in data["matches"]])
        _, data, _ = erin.request("GET", "/api/matches?demo=0")
        self.assertNotIn(dana_profile["id"], [m["profile"]["id"] for m in data["matches"]])
        status, _, _ = erin.request("POST", "/api/messages", {
            "user_id": dana_profile["id"], "body": "still there?"})
        self.assertEqual(status, 403)
        status, _, _ = erin.request("POST", "/api/say-hi",
                                    {"user_id": dana_profile["id"]})
        self.assertEqual(status, 403)

        # Report saved at most the 20 most recent messages.
        with sqlite3.connect(self.db) as conn:
            row = conn.execute(
                "SELECT reason, messages_snapshot FROM reports WHERE reporter=?",
                (dana_profile["id"],)).fetchone()
        snapshot = json.loads(row[1])
        self.assertEqual(row[0], "spam")
        self.assertEqual(len(snapshot), 20)
        self.assertEqual(snapshot[-1]["body"], "message 24")

    def test_login_rate_limit(self):
        self.signup("limited@example.com", "Limited", ["books", "coffee", "travel"])
        client = Client(self.port)
        for _ in range(5):
            status, _, _ = client.request("POST", "/api/login", {
                "email": "limited@example.com", "password": "wrong password"})
            self.assertEqual(status, 401)
        status, _, _ = client.request("POST", "/api/login", {
            "email": "limited@example.com", "password": "correct horse battery"})
        self.assertEqual(status, 429)

    def test_account_deletion(self):
        gina, gina_profile = self.signup(
            "gina@example.com", "Gina", ["yoga", "books", "coffee"])
        hank, hank_profile = self.signup(
            "hank@example.com", "Hank", ["yoga", "books", "travel"])
        gina.request("POST", "/api/say-hi", {"user_id": hank_profile["id"]})
        hank.request("POST", "/api/say-hi", {"user_id": gina_profile["id"]})
        gina.request("POST", "/api/messages",
                     {"user_id": hank_profile["id"], "body": "hello Hank"})

        status, _, _ = gina.request("POST", "/api/delete-account",
                                    {"password": "not the password"})
        self.assertEqual(status, 401)

        status, _, _ = gina.request("POST", "/api/delete-account",
                                    {"password": "correct horse battery"})
        self.assertEqual(status, 200)
        _, data, _ = gina.request("GET", "/api/me")
        self.assertIsNone(data["profile"])

        # Gone from Hank's matches and chats; cannot log back in.
        _, data, _ = hank.request("GET", "/api/matches?demo=0")
        self.assertNotIn(gina_profile["id"], [m["profile"]["id"] for m in data["matches"]])
        _, data, _ = hank.request("GET", "/api/conversations")
        self.assertNotIn(gina_profile["id"],
                         [c["profile"]["id"] for c in data["conversations"]])
        status, _, _ = Client(self.port).request("POST", "/api/login", {
            "email": "gina@example.com", "password": "correct horse battery"})
        self.assertEqual(status, 401)
        with sqlite3.connect(self.db) as conn:
            remaining = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE from_user=? OR to_user=?",
                (gina_profile["id"], gina_profile["id"])).fetchone()[0]
        self.assertEqual(remaining, 0)

    def test_passwords_are_salted_hashes(self):
        with sqlite3.connect(self.db) as conn:
            rows = conn.execute(
                "SELECT password_hash FROM users WHERE is_demo=0").fetchall()
        self.assertTrue(rows)
        for (stored,) in rows:
            self.assertTrue(stored.startswith("pbkdf2_sha256$"))
            self.assertNotIn("correct horse", stored)
        hashes = [row[0] for row in rows]
        self.assertEqual(len(hashes), len(set(hashes)))  # unique salts


if __name__ == "__main__":
    unittest.main(verbosity=2)
