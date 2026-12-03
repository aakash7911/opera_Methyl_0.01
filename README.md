# Opera Methyl — Code Generator (No API Key / Simple Web UI)

Bina API key aur bina alag login screen ke — simple Web UI jahan aap prompt daal kar modular multi-file projects generate, preview aur ZIP download kar sakte hain.

---

## Kaise Chalayein

### 1. Docker / Render.com par
`Dockerfile` aur `render.yaml` ready hain:
- Render Dashboard -> **New +** -> **Web Service** -> GitHub repo `aakash7911/opera_Methyl_0.01` connect karein.
- **Runtime**: `Docker`
- **Health Check Path**: `/health`
- UI me 2 modes milenge:
  - **Browser Mode (Gemini Web — Background Chromium)**: Headless Chromium se `gemini.google.com` try karta hai (ya mounted `.browser_profile` use karta hai).
  - **Demo / Dry-Run Mode**: Offline instant test ke liye.

> **Important Note:** Agar Google cloud/datacenter IP (jaise Render) par anonymous `gemini.google.com` ko sign-in wall par redirect kar de, to logs me clear message dikhega. Local Mac par agar aap apna `.browser_profile` ek baar save kar lein (`python3 main.py --mode persistent`), to wahi session bina login screen ke reuse hota rehta hai.

### 2. Local Python se
```bash
pip3 install -r requirements.txt
uvicorn web_ui:app --host 0.0.0.0 --port 8000
```
Browser me kholein: `http://127.0.0.1:8000`
