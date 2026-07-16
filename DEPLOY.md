# Deploying Closer

**Topology:** frontend (static `index.html`) on **Vercel's global CDN**; backend (FastAPI, Docker)
on **Render** as a persistent server. They talk over HTTPS; the Groq key stays server-side on
Render. Do the backend first — you need its URL for the frontend, then the frontend's URL for CORS.

```
Browser ── Vercel (index.html) ──fetch /api──▶ Render (FastAPI + Groq)
```

---

## 1. Backend → Render

1. Push this repo to GitHub (already on `main`).
2. Render Dashboard → **New → Blueprint** → pick this repo. It reads [`render.yaml`](render.yaml)
   and creates the `closer-api` Docker web service.
   *(Manual alternative: New → Web Service → Docker; Dockerfile `backend/Dockerfile`, context `backend`.)*
3. In the service's **Environment** tab, set the two secrets:
   - `CC_GROQ_API_KEY` = your Groq key **(rotate the one you shared in chat first)**
   - `CC_CORS_ALLOW_ORIGINS` = leave blank for now (you'll paste the Vercel URL in step 3).
4. Deploy. When it's live, note the URL, e.g. `https://closer-api.onrender.com`.
5. Verify: open `https://closer-api.onrender.com/health` → should show
   `{"status":"ok", ... ,"llm_provider":"groq"}`. If it says `"scripted"`, the key isn't set.

> **Persistence (optional):** the free instance uses SQLite that resets on restart/spin-down.
> For data that survives, uncomment the `databases:` block + `CC_DATABASE_URL` in `render.yaml`
> (or add a Render Postgres and set `CC_DATABASE_URL` to its connection string — the app
> normalises the `postgres://` scheme automatically).

## 2. Frontend → Vercel

1. Point the frontend at your backend: near the top of [`index.html`](index.html), set
   ```html
   window.CLOSER_API_BASE = "https://closer-api.onrender.com";
   ```
   (your Render URL, no trailing slash). Commit + push.
   *(No-edit alternative: open the site with `?api=https://closer-api.onrender.com`.)*
2. Vercel Dashboard → **Add New → Project** → import this repo.
   - Framework Preset: **Other**. No build command. `.vercelignore` + `vercel.json` already scope
     the deploy to just `index.html`.
3. Deploy. Note the URL, e.g. `https://closer.vercel.app`.

## 3. Connect CORS (back on Render)

1. Set `CC_CORS_ALLOW_ORIGINS` = your exact Vercel origin, e.g. `https://closer.vercel.app`
   (scheme + host, **no trailing slash**; comma-separate multiples). Saving redeploys the service.
2. Open the Vercel URL → take the assessment → **Practice** chat now runs on Groq via Render, and
   **Sync** ends with a Groq-written movement recap.

---

## Checklist / gotchas

- **CORS origin must match exactly** — `https://closer.vercel.app` ≠ `https://closer.vercel.app/`
  ≠ `http://...`. A mismatch shows as blocked fetches in the browser console.
- **Free Render cold starts:** the service spins down after ~15 min idle; the next request takes
  ~30–60 s to wake. Keep it warm during a live demo, or use a paid instance.
- **Groq key** lives only in Render env vars — never in the repo or the frontend. Rotate the one
  shared in chat and set the new value in Render.
- **WebSockets** aren't used in this deploy; chat uses the REST endpoint, which works fine.
- **Custom domain:** add it to the Vercel project, then add it to `CC_CORS_ALLOW_ORIGINS` too.

## Local dev (unchanged)

```
cd backend && uvicorn app.main:app --port 8001   # http://localhost:8001/app
```
Leave `window.CLOSER_API_BASE = ""` for local use.
