# LinkedIn Profile Data Extractor

Live Link:- https://linkedin-api-service-hx64.onrender.com/

A hosted HTTPS API built with **Python + FastAPI** that accepts a public LinkedIn
profile URL and returns most of the information available on the profile page as
structured JSON — name, headline, location, about, experience, education, skills,
certifications, languages, and profile/banner images when available.

It works by **reverse-engineering LinkedIn's internal Voyager API** (the same
endpoints used by LinkedIn's web client), authenticating with a session cookie
(`li_at`) extracted from a real logged-in browser.

---

## Features

- `POST /api/profile` — send a LinkedIn profile URL, get structured JSON back.
- `GET /api/profile?url=...` — same thing via query string.
- `GET /` — interactive Web UI where you can paste a URL (and your cookie) and inspect results visually.
- `GET /health` — liveness / configuration status.
- Auto-generated OpenAPI docs at `/docs`.

---

## Tech Stack

- **Python 3.10+**, **FastAPI**, **Pydantic v2**, **httpx**
- Async HTTP directly to LinkedIn's Voyager API (no headless browser)
- Session-rotation handling so consecutive requests keep working
- Rate limiting, secret-sanitized logging, standardized error responses

---

## Quick Start (local)

### 1. Clone & install

```bash
git clone https://github.com/your-username/linkedin-api-service.git
cd linkedin-api-service
python -m venv venv

# Windows
venv\Scripts\activate
# Linux/macOS
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Get your `li_at` and `JSESSIONID` cookies

This service authenticates by **cookie injection**. You must provide a `li_at`
(and ideally `JSESSIONID`) taken from your **own logged-in LinkedIn browser
session** — this is far more reliable than automated login, which LinkedIn blocks
with a CAPTCHA / security checkpoint (see [Known Limitations](#known-limitations)).

To extract them:
1. Log into **linkedin.com** in Chrome/Edge.
2. Press `F12` (DevTools) → **Application** → **Cookies** → `https://www.linkedin.com`.
3. Copy the `li_at` value, and the `JSESSIONID` value (the `"ajax:..."` string).

### 3. Enter them in the Web UI (recommended for the demo)

For the quickest setup, enter **both values in the Web UI's "LinkedIn Cookie" panel first**:

1. Start the app, open `http://localhost:8000/`.
2. Expand **LinkedIn Cookie (optional)** → paste your `li_at` (and `JSESSIONID`).
3. Click **Save Cookie**, then enter a profile URL and click **Fetch Profile**.

> Alternatively, put the same values in `.env` and restart:
>
> ```env
> LINKEDIN_LI_AT=AQEDA...your_li_at_cookie_here...
> LINKEDIN_JSESSIONID="ajax:1234567890123456789"
> ```

> **Note:** Supply **both** `li_at` and `JSESSIONID`. If you only provide the
> `li_at`, the service fabricates a placeholder JSESSIONID, which can cause a 403
> on some endpoints. On a **hosted** deployment there is no local browser to
> auto-read from, so you must always provide these values manually (in the Web UI
> or via env vars).

### 4. Run

```bash
uvicorn app.main:app --reload --port 8000
```

- Web UI: `http://localhost:8000/`
- API docs: `http://localhost:8000/docs`

### 5. Test

```bash
pytest
```

### 4. Test

```bash
pytest
```

---

## API Documentation

### Resolve a profile

**`POST /api/profile`**

```bash
curl -X POST https://your-app.onrender.com/api/profile \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.linkedin.com/in/satya-nadella/"}'
```

**`GET /api/profile?url=...`**

```bash
curl "https://your-app.onrender.com/api/profile?url=https://www.linkedin.com/in/satya-nadella/"
```

**Response (200 OK):**

```json
{
  "success": true,
  "data": {
    "profileUrl": "https://www.linkedin.com/in/satya-nadella/",
    "publicIdentifier": "satya-nadella",
    "name": "Satya Nadella",
    "headline": "Chairman and CEO at Microsoft",
    "location": "Redmond, Washington, United States",
    "about": "Chief Executive Officer of Microsoft.",
    "profileImageUrl": "https://media.licdn.com/dms/image/v2/...",
    "bannerImageUrl": "https://media.licdn.com/dms/image/v2/...",
    "experience": [
      {
        "company": "Microsoft",
        "title": "Chairman and CEO",
        "employmentType": "Full-time",
        "location": "Redmond, WA",
        "startDate": "2014-02",
        "endDate": null,
        "isCurrent": true,
        "description": "Leading Microsoft Corporation."
      }
    ],
    "education": [
      {
        "school": "University of Wisconsin-Milwaukee",
        "degree": "Master of Science",
        "fieldOfStudy": "Computer Science",
        "startDate": "1988",
        "endDate": "1990"
      }
    ],
    "skills": ["Cloud Computing", "Artificial Intelligence"],
    "certifications": [],
    "languages": [],
    "extras": {
      "projects": [],
      "publications": [],
      "honorsAndAwards": [],
      "connectionCount": 500,
      "followerCount": 10500000
    },
    "fetchedAt": "2026-08-28T12:45:00.000000+00:00",
    "meta": {
      "partial": false,
      "missingFields": []
    }
  }
}
```

### Set a cookie at runtime (optional)

You can supply (or override) the session cookie at runtime without a redeploy —
this is what the Web UI's "Cookie Settings" panel uses.

**`POST /api/cookie`**

```json
{ "li_at": "AQEDA...", "jsessionid": "\"ajax:1234567890\"" }
```

**`DELETE /api/cookie`** — clears the runtime cookie and falls back to `.env`.

---

## Error Responses

| HTTP | Code | Meaning |
| :--- | :--- | :--- |
| 400 | `MALFORMED_PROFILE_URL` | Invalid profile URL. |
| 400 | `MISSING_URL_PARAMETER` | Missing `url` field/param. |
| 401 | `LINKEDIN_SESSION_EXPIRED` | Cookie invalid or expired. |
| 404 | `PROFILE_NOT_FOUND` | Profile doesn't exist / is private. |
| 429 | `TOO_MANY_REQUESTS` | In-app rate limit exceeded. |
| 502 | `LINKEDIN_UPSTREAM_ERROR` | LinkedIn Voyager API server error. |

---

## Known Limitations

This project reverse-engineers LinkedIn's internal APIs, which are not publicly
documented and are actively protected against automated access. As a result,
there are some important constraints:

- **Single-request session validity**: Authentication uses `li_at` and
  `JSESSIONID` cookies extracted from an authenticated browser session. A fresh
  cookie pair typically succeeds for one profile fetch, but subsequent requests
  using the same session are often blocked. This is consistent with LinkedIn's
  server-side anomaly detection, which flags non-browser request patterns
  (headers, TLS fingerprint, request cadence, lack of JS execution) even when
  the session cookie itself is still technically valid.

- **Credential-based login is not viable for automation**: Authenticating with a
  username/password (rather than reusing browser cookies) reliably triggers
  LinkedIn's CAPTCHA / security checkpoint flow, which is designed to stop
  scripted logins. Fully automated credential-based session generation is not
  practical without additional infrastructure.

- **What currently works**: Given a valid, freshly-extracted `li_at` and
  `JSESSIONID` pair, the API parses and returns structured data (name, headline,
  location, about, experience, education, skills, certifications, languages, and
  profile images where available) for at least one profile per session.

- **What a production-grade solution would require**: Sustained, reliable
  scraping at scale would need session/account rotation, human-like request
  pacing, residential proxy pools, and headless-browser rendering (e.g.
  Playwright) to better emulate real user behavior. These approaches carry their
  own reliability, cost, and Terms of Service implications, and were considered
  out of scope for this project.

---

## License & Disclaimer

This project is for educational purposes only. LinkedIn's terms prohibit scraping;
use of this service against live LinkedIn accounts may risk account suspension.
The author is not responsible for misuse.

