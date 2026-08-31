# Hosted Reverse-Engineered LinkedIn Voyager API Service

> **Stack**: Python 3.11 + FastAPI + Pydantic v2 + `httpx`  
> **Rationale**: Selected Python with FastAPI and Pydantic to deliver native data model serialization, high-performance asynchronous HTTP I/O via `httpx`, auto-generated interactive OpenAPI documentation, an interactive Web UI at `GET /`, and zero-config deployment to Render Web Services via `uvicorn`.

---

## 1. Overview

This project is a production-grade, hosted HTTPS API with an integrated **Interactive Web UI** that accepts a public LinkedIn profile URL (via `POST /api/profile`, `GET /api/profile?url=...`, or the Web UI at `GET /`) and returns rich, structured JSON containing the profile's full name, headline, location, about summary, work experience, education, skills, certifications, languages, profile/banner images, and extended section extras.

Built strictly as a **pure reverse-engineered integration**, this service connects directly to LinkedIn's internal **Voyager API** (`/voyager/api/`) endpoints used by LinkedIn's official web client.

---

## 2. Reverse-Engineering Approach & Architecture

### **Why Pure Reverse-Engineering? (No Browser Automation)**
- **No Headless Browsers**: This integration does **NOT** use Playwright, Selenium, Puppeteer, or any browser automation engines.
- **Direct Async HTTP I/O**: Performs lightweight async HTTP requests using `httpx.AsyncClient` directly to LinkedIn's internal endpoints (`https://www.linkedin.com/voyager/api/identity/profiles/{publicIdentifier}/profileView`).
- **Performance & Efficiency**: Eliminates heavy CPU, memory overhead, and cold-start latency associated with launching headless Chrome binaries.

### **Authentication & Session Management**
The service supports multiple authentication sources, resolved in priority order:

1. **User-Provided Cookie (via Web UI)** — Paste your `li_at` (and optional `JSESSIONID`) directly into the interactive Web UI at `GET /` (Cookie Settings panel) or via `POST /api/cookie`. Highest priority; no server restart or env change needed.
2. **Browser Cookie Auto-Read (Windows)** — The service can read live `li_at` + `JSESSIONID` directly from your logged-in Chrome/Edge/Brave cookie store via `cookie_reader.py` (DPAPI/AES decryption). Enabled with `LINKEDIN_USE_BROWSER_COOKIES=true`, or automatically when no `li_at` is configured. *Note: reading an active browser's cookie DB can be blocked by Chrome/Edge file locks — it works reliably when the browser is closed, and falls back gracefully.*
3. **Cookie-Injection via `.env`** — Reads `LINKEDIN_LI_AT` (and optional `LINKEDIN_JSESSIONID`) to build the `Cookie` header (`li_at=...; JSESSIONID="..."`) and derive the required `csrf-token`.
4. **Login-Flow Fallback** — POSTs `LINKEDIN_EMAIL`/`LINKEDIN_PASSWORD` to LinkedIn's auth endpoint when no cookie is available. Surfaces structured errors on CAPTCHA/2FA/security checkpoints (`LINKEDIN_LOGIN_CHALLENGED`).

**Session Rotation Handling**: LinkedIn rotates the `li_at` cookie on responses. The client automatically captures subequent `Set-Cookie` headers and self-refreshes the in-memory session, so consecutive profile requests keep working without manual cookie re-copying. On 401/403 it performs one automatic refresh-and-retry before reporting `LINKEDIN_SESSION_EXPIRED`.

### **Modular Code Architecture**
The codebase follows Python industry best practices and decoupled modular architecture:
- `app/config.py`: Environment variable loading and validation via `pydantic-settings` (allows boot without auth so `/health` passes on Render, but raises a 500 HTTPException if `/api/profile` is hit without credentials).
- `app/models/linkedin.py`: Pydantic v2 schemas defining input requests, target profile structure, and standard API response envelopes.
- `app/services/linkedin/linkedin_client.py`: Asynchronous HTTP client implementing cookie injection, login fallback, 150-400ms randomized jitter delays, and exponential backoff retry for transient 429/5xx responses.
- `app/services/linkedin/profile_resolver.py`: Validates profile URL regex, extracts vanity handles, and orchestrates calls to Voyager endpoints.
- `app/services/linkedin/transformer.py`: Maps raw Voyager JSON objects into clean Pydantic `LinkedInProfileData` models.
- `app/controllers/`: Route handlers for `GET /` (Interactive Web UI), `GET /health`, and `POST /api/profile`.
- `app/middleware/`: Security middleware including rate limiting (`slowapi`), secret-sanitized HTTP logging, and standardized exception handling.

---

## 3. Local Setup Instructions

### **Prerequisites**
- Python >= 3.10
- pip >= 22.0

### **Step-by-Step Setup**
1. **Clone the Repository**:
   ```bash
   git clone https://github.com/your-username/linkedin-api-service.git
   cd linkedin-api-service
   ```

2. **Create and Activate Virtual Environment**:
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On Linux/macOS:
   source venv/bin/activate
   ```

3. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure Environment Variables**:
   Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and set your `LINKEDIN_LI_AT` cookie value:
   ```env
   PORT=8000
   ENVIRONMENT=development
   LINKEDIN_LI_AT=AQEDA...your_li_at_cookie_here...
   LINKEDIN_JSESSIONID="ajax:1234567890123456789"
   ```

5. **Run in Development Mode**:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```
   - Open Web UI: `http://localhost:8000/`
   - Interactive OpenAPI docs: `http://localhost:8000/docs`

6. **Run Test Suite**:
   ```bash
   pytest
   ```

---

## 4. Deployment Instructions (Render Web Service)

This application is ready to deploy directly to [Render](https://render.com) as a Python Web Service.

### **Option A: Deploying via Render Blueprint (`render.yaml`)**
1. Push your repository to GitHub.
2. Log into Render Dashboard, select **New +** -> **Blueprint**.
3. Connect your GitHub repository. Render will automatically detect `render.yaml`.
4. In the Render Dashboard, set your environment variables under **Environment**:
   - `LINKEDIN_LI_AT`: Your active LinkedIn `li_at` cookie value.
   - `LINKEDIN_JSESSIONID`: Optional JSESSIONID string (e.g. `"ajax:1234567890123456789"`).

### **Option B: Manual Setup on Render**
1. Select **New +** -> **Web Service** on Render.
2. Connect your repository.
3. Configure the service settings:
   - **Environment**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. Add Environment Variables:
   - `ENVIRONMENT`: `production`
   - `LINKEDIN_LI_AT`: `<your_li_at_cookie_value>`
   - `LINKEDIN_JSESSIONID`: `"ajax:1234567890123456789"`
5. Click **Create Web Service**. Render binds automatically to `$PORT` and provides free HTTPS.

---

## 5. API Documentation

### **1. Web UI Endpoint**
- **Method**: `GET /`
- **Auth Required**: None
- **Description**: Serves the rich, responsive interactive frontend UI where users can paste a LinkedIn profile URL, choose sample presets, and visually inspect work experience timelines, education, skills pills, and formatted JSON output.

---

### **2. Health Check Endpoint**
- **Method**: `GET /health`
- **Auth Required**: None
- **Description**: Returns operational liveness status and configuration state.

#### **Response (200 OK)**
```json
{
  "status": "ok",
  "timestamp": "2026-08-28T12:45:00.000000+00:00",
  "authConfigured": true,
  "uptimeSeconds": 45.2
}
```

---

### **3. Profile Resolution Endpoint**
- **Method**: `POST /api/profile` (or `GET /api/profile?url=...`)
- **Content-Type**: `application/json`
- **Request Body**:
  ```json
  {
    "url": "https://www.linkedin.com/in/satya-nadella/"
  }
  ```

#### **Success Response (200 OK)**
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
        "description": "Leading Microsoft Corporation into the era of AI and Cloud."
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
    "skills": [
      "Cloud Computing",
      "Enterprise Software",
      "Artificial Intelligence"
    ],
    "certifications": [
      {
        "name": "Executive Leadership Certification",
        "issuingOrganization": "Microsoft",
        "issueDate": "2015-01",
        "credentialUrl": null
      }
    ],
    "languages": [
      {
        "name": "English",
        "proficiency": "Native or bilingual proficiency"
      }
    ],
    "extras": {
      "recommendations": [],
      "projects": [],
      "publications": [],
      "honorsAndAwards": [],
      "volunteerExperience": [],
      "courses": [],
      "organizations": [],
      "featuredPosts": [],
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

---

### **4. Error Responses & HTTP Status Codes**

| HTTP Code | Error Code | Description / Triggers |
| :--- | :--- | :--- |
| **400** | `MALFORMED_PROFILE_URL` | Invalid profile URL (must match `linkedin.com/in/username`). |
| **400** | `MISSING_URL_PARAMETER` | Missing `"url"` field in JSON body or query string. |
| **401** | `LINKEDIN_SESSION_EXPIRED` | Expired `li_at` cookie or 401/403 response from LinkedIn. |
| **401** | `LINKEDIN_LOGIN_CHALLENGED` | Login fallback challenged with CAPTCHA/2FA. Cookie injection required. |
| **404** | `PROFILE_NOT_FOUND` | Profile handle does not exist on LinkedIn or is private. |
| **429** | `TOO_MANY_REQUESTS` | In-app API rate limit exceeded. |
| **429** | `LINKEDIN_RATE_LIMITED` | Upstream LinkedIn Voyager API rate limit hit (propagated after retries). |
| **500** | `CONFIG_MISSING_CREDENTIALS` | Server lacks LinkedIn credentials (`LINKEDIN_LI_AT`). |
| **502** | `LINKEDIN_UPSTREAM_ERROR` | LinkedIn Voyager API returned 5xx server error. |

---

## 6. Known Limitations & Section Coverage

### **Coverage Matrix**
- **Fully Supported Core Fields**: Name, Headline, Location, About Summary, Profile Image URL, Banner Image URL, Experience, Education, Skills, Certifications, Languages.
- **Supported Extras**: Projects, Publications, Honors & Awards, Volunteer Experience, Courses, Connection & Follower Counts.
- **Unsupported / Stubbed Extras**:
  - `recommendations`: Requires additional multi-graph sub-queries that are heavily restricted by network degree.
  - `featuredPosts`: LinkedIn encapsulates featured activity inside separate feed posts endpoints (`/voyager/api/identity/profile/featured`).

### **Operational Limitations**
1. **LinkedIn Terms of Service**: Direct consumption of internal Voyager APIs is unofficial and subject to LinkedIn's Terms of Service.
2. **Account Flagging & Rate Limits**: Aggressive burst requests from a single IP or session may trigger LinkedIn rate limiting (429) or session invalidation. Built-in jitter delays and backoff retries mitigate this risk.
3. **Network Degree Truncation**: LinkedIn restricts the visibility of certain profile sections for accounts that are out of network degree (3rd+ connections without mutual connections).
4. **Login Fallback CAPTCHA / 2FA**: Automated password logins frequently trigger CAPTCHA or 2FA checkpoints. Manual `LINKEDIN_LI_AT` cookie injection is strictly recommended.

---

## 7. Future Improvements
- **Redis Cache Integration**: Implement Redis caching for resolved profile JSON payloads to prevent duplicate upstream calls to LinkedIn.
- **Proxy Pool Management**: Add support for outbound HTTP proxy rotation to distribute Voyager API requests across multiple IP addresses.
- **GraphQL Mesh Migration**: Implement support for LinkedIn's newer `/voyager/api/graphql` queries with specific section inclusions.
