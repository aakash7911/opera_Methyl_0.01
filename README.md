# Gemini Pro Code Generator + Basic Test Web UI

Yeh Python workflow **modular multi-file projects** generate karta hai (Blueprint -> File-by-File -> Auto-Continue -> Syntax Fix -> ZIP Download), aur isme ek basic **FastAPI Test UI** (`web_ui.py`) bhi shamil hai.

---

## Web UI Locally Chalayein

```bash
pip3 install -r requirements.txt
uvicorn web_ui:app --host 0.0.0.0 --port 8000 --reload
```
Browser me kholein: `http://127.0.0.1:8000`

UI me 4 modes milenge:
- **Demo / Dry-Run Mode**: Bina login/API key ke UI aur file-generation flow test karne ke liye.
- **Gemini API Mode**: `GEMINI_API_KEY` ke saath Render/cloud par real Gemini Pro generation ke liye.
- **Local Browser Mode (`browser_persistent` / `browser_cdp`)**: Aapke Mac par logged-in Gemini Pro web session (`gemini.google.com`) use karne ke liye.

---

## Render.com par Deploy Kaise Karein

1. Render dashboard -> **New +** -> **Web Service** (ya **Blueprint** `render.yaml` ke saath).
2. GitHub repo `aakash7911/opera_Methyl_0.01` connect karein.
3. Agar manual Web Service bana rahe hain to settings yeh rakhein:
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn web_ui:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path**: `/health`
4. **Environment Variables** (optional — API mode ke liye):
   - `GEMINI_API_KEY` = aapki Google AI Studio API key
5. Deploy hone ke baad Render URL kholkar **Demo Mode** ya **Gemini API Mode** test karein.

> **Important (Render vs Browser Login):** Render ke cloud Linux servers par interactive display nahi hota aur cloud IPs par Google web login (`accounts.google.com`) security/CAPTCHA block kar deta hai. Isliye **Render par UI testing ke liye Demo Mode ya Gemini API Mode** use karein, aur **Gemini Pro web browser login** apne Mac par local CLI/UI se chalayein.

---

## CLI Mode (Local Mac Browser Login)

```bash
# Option 1: Persistent Chrome/Chromium profile
python3 main.py --mode persistent

# Option 2: Existing Opera / Chrome CDP port 9222
./launch_browser_debug.sh
python3 main.py --mode cdp
```
