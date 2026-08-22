# 🎓 Coaching Mini App — Scalable & Crash-Proof Edition (1000+ Students)

Telegram Mini App + High Performance Video/PDF Streaming Backend & Auto-Sync Bot.

---

## 🚀 1000 Students ke liye Scalability & Crash-Proof Fixes

1. **Zero Database Connection Lock during Streaming**:
   - `/stream/{content_id}` video streaming ke dauraan DB connection ko turant free kar deta hai. 1000 students ek saath lecture dekhein tab bhi Database pool kabhi choke/exhaust nahi hoga.
2. **RFC 7233 HTTP 206 Range Streaming (Video Seeking Support)**:
   - Video ko aage-peeche (seek/fast-forward) karne par sirf required byte chunks stream hote hain. Browser poori video dubara byte 0 se load nahi karta, jisse server aur Telegram network load 90% kam ho jata hai.
3. **Telethon MTProto LRU Caching & Flood Protection**:
   - Telegram message metadata ko in-memory cache kiya jata hai taaki hazaron requests aane par Telegram FloodWait na de.
4. **Single-Device Policy without Lockouts**:
   - Ek student ID ek waqt me ek hi device par chal sakti hai. Device switch karne ya app reopen karne par purana session gracefully replace ho jata hai aur student locked-out nahi hota.
5. **Background Backfill**:
   - Naya batch add hone par channel history sync `BackgroundTasks` me chalti hai, jisse Render/Heroku par 30s HTTP request timeout nahi hota.
6. **Complete Telegram WebApp UI**:
   - Built-in In-App Custom Video Player (1x, 1.25x, 1.5x, 2x playback speed), PDF Viewer, Student Portal, Admin Panel, aur Owner Master Dashboard.

---

## ⚙️ Environment Variables (.env)

```ini
BOT_TOKEN=1234567890:ABCdefGHIjklMNOpqrSTUvwxyz    # @BotFather se mila bot token
TG_API_ID=12345678                                 # my.telegram.org se mila API ID
TG_API_HASH=0123456789abcdef0123456789abcdef       # my.telegram.org se mila API Hash
TG_SESSION_STRING=1BVtsO...                        # python generate_session.py chala kar banayein
OWNER_TELEGRAM_IDS=123456789                       # Aapki numeric Telegram ID (Owner)
DATABASE_URL=postgresql://...                      # Render/Heroku Postgres URL
```

### 🔑 TG_SESSION_STRING kaise banayein (Ek hi baar karna hai):
```bash
python generate_session.py
```
> **⚠️ Zaroori:** Jis Telegram account se session string banegi, us account ko aapke har coaching channel/group me **Admin** banana zaroori hai tabhi bot channel ka content stream aur read kar payega.

---

## 📌 Telegram Caption Format for Videos / Notes

Channel/group me content post karte waqt caption me ye format use karein:

```text
Batch: Python DSA
Title: Lecture 05 - Binary Search & Sorting
```
*(Video ka duration, size aur type Telegram metadata se auto-detect hota hai).*

---

## ☁️ Render.com par 1-Click Deployment (Recommended)

1. Apne GitHub repo me is code ko push karein.
2. Render Dashboard me jayein -> **New +** -> **Blueprint**.
3. Apna repository select karein (`render.yaml` automatically Web service, Sync Worker aur Postgres database setup kar dega).
4. Environment variables (`BOT_TOKEN`, `TG_API_ID`, `TG_API_HASH`, `TG_SESSION_STRING`, `OWNER_TELEGRAM_IDS`) fill karein.
5. Deploy click karein!

---

## ☁️ Heroku par Deployment

1. Heroku par nayi App banayein aur **Heroku Postgres** add-on attach karein.
2. Config Vars me upar wale Environment Variables daalein.
3. Code push karein:
   ```bash
   git push heroku main
   ```
4. Resources tab me jakar dono dynos on karein:
   - `web` (FastAPI)
   - `worker` (Live sync listener)

---

## 🤖 BotFather me Mini App Kaise Setup Karein

1. Telegram par `@BotFather` open karein.
2. `/newapp` command run karein aur apna bot select karein.
3. Title aur Description daalein.
4. Photo upload karein (640x360).
5. **Web App URL** me apna Render/Heroku live URL daalein: `https://your-app.onrender.com`
6. Short name choose karein (e.g. `app`).
7. Bot menu button set karein: `/setmenubutton` -> Web App URL set karein.
