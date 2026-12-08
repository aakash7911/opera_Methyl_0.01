# Methyl AI — Android Phone Control App (`android_app/`)

Is folder mein poora native **Android Kotlin App** project ready hai jo Methyl ke existing backend, QR Account Pass, JWT session, Token Brain aur GitHub memory ke saath seedha connect hota hai.

## Features
- **Full Methyl Workspace + QR Account**: Existing Methyl Web UI app ke andar built-in (`WebView` with file upload & QR pass).
- **Voice-First Phone Control (`🎤 Bolo`)**: User sirf bolega (Hinglish/English), app awaz sunegi, current phone screen tree padhegi aur `/api/phone/command` se exact phone actions run karegi.
- **Accessibility Hands (`MethylAccessibilityService`)**: Apps kholna, tap/click, scroll, type, Back/Home/Recents/Screenshot, Flashlight, Volume, Wi-Fi/Bluetooth settings, Calls, WhatsApp message, YouTube media, Google Search, aur Timer sab voice se control hota hai.
- **Safety Confirmation**: UPI / payment / delete / reset jaisi sensitive actions bina user confirm ke run nahi hoti.

## APK Kaise Banayein (Android Studio)
1. **Android Studio** open karein → **Open** par click karein → is `android_app/` folder ko select karein.
2. Gradle sync complete hone dein (Android SDK Platform 35 required — Mac par already installed hai).
3. Top bar se **Server** button dabakar apna Render URL (ya local server URL) verify karein.
4. **Build → Build Bundle(s) / APK(s) → Build APK(s)** ya phone USB se connect karke **Run ▶** dabayein.
5. Phone par app kholne ke baad **Phone Access** button dabakar **Settings → Accessibility → Methyl Phone Control** ON karein.
