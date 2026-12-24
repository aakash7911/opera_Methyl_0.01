import hashlib
import hmac
import secrets
import time

def hash_password(password: str, iterations: int = 200_000) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"

def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except (ValueError, TypeError):
        return False

class SessionStore:
    def __init__(self, ttl_seconds: int = 3600) -> None:
        self.ttl_seconds = ttl_seconds
        self._sessions: dict[str, dict[str, object]] = {}

    def create_session(self, username: str) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        self._sessions[token] = {
            "username": username,
            "created_at": now,
            "expires_at": now + self.ttl_seconds,
        }
        return token

    def verify_session(self, token: str) -> str | None:
        session = self._sessions.get(token)
        if not session:
            return None
        expires_at = float(session["expires_at"])
        if time.time() >= expires_at:
            del self._sessions[token]
            return None
        return str(session["username"])

    def revoke_session(self, token: str) -> None:
        self._sessions.pop(token, None)

if __name__ == "__main__":
    users_db = {
        "aarav": hash_password("MyStrongPass!2026"),
    }
    sessions = SessionStore(ttl_seconds=900)

    # 1. Login check
    entered_password = "MyStrongPass!2026"
    stored = users_db.get("aarav")
    if stored and verify_password(entered_password, stored):
        session_cookie = sessions.create_session("aarav")
        print("Login successful. Session created:", session_cookie[:12] + "...")
    else:
        print("Invalid credentials")
        raise SystemExit(1)

    # 2. Protected request verification
    active_user = sessions.verify_session(session_cookie)
    print("Verified user for request:", active_user)

    # 3. Logout / session revocation
    sessions.revoke_session(session_cookie)
    print("After logout verification:", sessions.verify_session(session_cookie))
