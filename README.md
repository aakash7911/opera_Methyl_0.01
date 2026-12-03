# Opera Methyl — No-API Docker + Browser Gemini Code Generator

Bina kisi API key ke — **Docker ke andar visible Chromium browser (noVNC)** khol kar apni Google Email & Gemini Pro account se login karein aur modular multi-file code generate karein.

---

## Architecture (Single Port: UI + Browser Screen)
- **`/`**: FastAPI Web UI (Prompt input, live logs, file preview, ZIP download)
- **`/vnc/`**: Live noVNC Chromium browser screen (yahan aap khud apni Google Email se Gemini login & Pro model select karte hain)
- **Playwright Worker**: Usi logged-in Chromium session ko use karke step-by-step saari files generate karta hai + truncated output ko auto-continue karke complete save karta hai.

---

## 1. Docker se Locally Chalayein (Recommended)

```bash
docker compose up --build
```
Browser me kholein: `http://localhost:8000`
1. UI me **1. Open Browser** dabayein.
2. **2. Show / Hide Browser Screen** (ya **Open Screen in Full Tab**) par click karke apni Google Email se `gemini.google.com` me login karein aur **Pro** model select karein.
3. **3. Check Login Status** dabayein -> jab **Gemini Ready** dikhe, to prompt likh kar **Generate Project** dabayein!

---

## 2. Render.com par Docker Deploy Kaise Karein

1. Render Dashboard -> **New +** -> **Web Service** (ya **Blueprint** `render.yaml` ke saath).
2. GitHub repo `aakash7911/opera_Methyl_0.01` connect karein.
3. **Language / Runtime**: `Docker` (`Dockerfile` automatically detect hoga).
4. **Health Check Path**: `/health`
5. **Environment Variable** (zaroori safety ke liye):
   - `VNC_PASSWORD` = apna strong password set karein taaki aapka public `/vnc/` screen koi aur na khol sake.
6. **Note about Render Plan**: Chromium + Xvfb + Python ko chalne ke liye ~700MB+ RAM chahiye hoti hai aur login cookies save rakhne ke liye persistent disk chahiye hota hai. Render **Free** tier (512MB RAM, ephemeral disk) par container out-of-memory ho sakta hai ya restart par login reset ho jayega — isliye Docker browser mode ke liye Render **Starter (2GB/disk)** ya apna local `docker compose up` best rahega.
