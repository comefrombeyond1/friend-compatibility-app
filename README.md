# Common Ground — Friend Compatibility App

Meet adults around the world who share your interests. A card statement
suggests your interests; you choose what to share.

## Run it locally

```bash
python3 server.py
```

Then open <http://127.0.0.1:8000>. No build step and no packages to install:
the server is Python's standard library plus SQLite, and the browser side is
plain HTML, CSS and JavaScript. PDF.js (Mozilla, Apache-2.0) is bundled in `static/vendor/` and loaded
only when someone adds a PDF statement; the Gabarito font is loaded from
Google Fonts, with system-font fallbacks offline.

Options (environment variables):

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORT` | `8000` | Port to listen on |
| `HOST` | `127.0.0.1` | Interface to bind |
| `DATABASE_PATH` | `data/app.db` | SQLite database file |
| `DEMO_MODE` | `1` | Set to `0` to remove the 24 labelled demo people |
| `COOKIE_SECURE` | unset | Set to `1` behind HTTPS so session cookies get the `Secure` flag |

Demo mode is on by default for local use: 24 clearly labelled made-up people
from different countries. Some say hi back automatically; none reply to
messages. Turn demo people off in the header, or run with `DEMO_MODE=0`.

## How it works

1. Add a statement (CSV, PDF, OFX or QFX), pick interests by hand, or try the
   sample statement.
2. Interests found in the statement are shown with purchase counts that only
   you can see. Remove or add interests (at least 3), add a nickname,
   optional city, region and languages, confirm you are 18+, and check the
   live preview of what others will see.
3. Create an account with email and password, or log in.
4. Matches are ranked by shared interests: rarer interests count more and
   unshared interests lower the score. Filter by region, shared language or a
   specific interest.
5. Say hi. Chat opens only when both people have said hi. New matches and
   messages appear without reloading and never erase what you are typing.
6. Hide someone, report and block with a reason, log out, or permanently
   delete your account.

About 30 interests (climbing, ramen, live music, board games, books, travel,
…) are detected from keywords and well-known brands in purchase descriptions.
Card payments, fees, interest and refunds are ignored. The parser handles
varying column names, no header row, separate debit/credit columns, either
sign for purchases, and European number formats (for example `1.234,56`).

## Privacy and safety

- Statements are read only in the browser. They are never uploaded or stored.
- Profiles never contain shops, dates, amounts or spending levels. The
  server accepts only nickname, optional city, region, languages and
  interest IDs, and drops anything else a client sends.
- Purchases hinting at health, religion, politics, alcohol, gambling or
  adult content are ignored by the parser.
- Email addresses are never shown to anyone and never returned by the API.
- Blocked people cannot see or contact each other.
- Reports save up to the 20 most recent messages between the two people.
- Passwords are hashed with PBKDF2-HMAC-SHA256 and a per-user salt.
  Sessions use HttpOnly, SameSite=Lax cookies; login attempts are rate
  limited; all input is validated on the server; state-changing requests
  from other sites are refused (Origin/Referer/Sec-Fetch-Site checks);
  user text is rendered with `textContent`, never as HTML; and a strict
  Content-Security-Policy is set on every response.

## Tests

```bash
python3 -m unittest discover -s tests -v   # sign-up, login, matching,
                                           # chat permission, blocking,
                                           # deletion, rate limiting, …
node --test tests/parser.test.js           # statement layouts and formats
```

`tests/browser_flow.py` drives the whole flow in a real browser with two
accounts at phone and desktop sizes (needs Playwright + Chromium; it is a
manual check, not part of the unit suite).

## Before a public launch

This is a local-first build. Still needed before putting it on the internet:

- **Hosting**: a server with HTTPS (set `COOKIE_SECURE=1`), a real domain,
  backups of the SQLite file, and a process manager. SQLite is fine to
  start; move to Postgres if traffic grows. Turn demo mode off.
- **Email verification**: confirm people own the email they sign up with.
- **Password reset**: a secure reset flow by email (none exists yet, so a
  forgotten password currently means a lost account).
- **Report review**: an admin view and a human process for reading reports,
  acting on them, and deciding how long report/message snapshots are kept.
  Account deletion currently removes that person's reports too; a public
  service needs a deliberate retention policy that balances safety evidence
  against deletion rights.
- **Legal review**: terms, privacy policy, age assurance (a checkbox is not
  verification), GDPR/CCPA duties, data-retention and deletion rules, and
  rules for each country you serve.
- **Abuse controls at scale**: CAPTCHA or similar on sign-up, IP-based rate
  limits beyond login, spam/scam detection in messages, and blocklist
  handling for repeat offenders.
- **Accessibility and localisation audit**: keyboard and screen-reader
  testing with real users, and translated wording (the UI is English-only;
  matching itself is worldwide).
