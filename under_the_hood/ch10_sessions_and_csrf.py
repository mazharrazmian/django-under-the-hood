"""
Chapter 10.2: Rebuilding Signed Sessions, Session-Fixation Rotation,
BREACH-Resistant Masked CSRF Tokens, and PBKDF2 Password Hashing in Pure Python.

Uses only Python's standard library (`hmac`, `hashlib`, `secrets`, `base64`, `json`, `time`).
"""
import base64
import hashlib
import hmac
import json
import secrets
import string
import time
from typing import Any

CSRF_CHARS = string.ascii_letters + string.digits
CSRF_SECRET_LEN = 32
CSRF_TOKEN_LEN = 64


class BadSignature(Exception):
    """Raised when an HMAC signature is invalid or expired."""


class MiniTimestampSigner:
    """
    Mirrors `django.core.signing.TimestampSigner`.
    Signs payloads using salted HMAC-SHA256 and verifies signatures in constant
    time (`hmac.compare_digest`) to eliminate timing side channels.
    """

    def __init__(self, secret_key: str, salt: str = "nexus.session") -> None:
        # Derive a domain-separated key per subsystem (`salt`) from `SECRET_KEY`
        self._key = hashlib.sha256(f"{salt}:{secret_key}".encode("utf-8")).digest()

    def _signature(self, payload: str) -> str:
        digest = hmac.new(self._key, payload.encode("utf-8"), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    def sign_object(self, data: dict[str, Any], now: int | None = None) -> str:
        ts = int(now if now is not None else time.time())
        raw_json = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
        b64_body = base64.urlsafe_b64encode(raw_json).decode("ascii").rstrip("=")
        stamped = f"{b64_body}.{ts}"
        sig = self._signature(stamped)
        return f"{stamped}.{sig}"

    def unsign_object(
        self, token: str, max_age_seconds: int = 1209600, now: int | None = None
    ) -> dict[str, Any]:
        parts = token.split(".")
        if len(parts) != 3:
            raise BadSignature("Malformed signed token.")
        b64_body, ts_str, candidate_sig = parts
        stamped = f"{b64_body}.{ts_str}"
        expected_sig = self._signature(stamped)

        # CRITICAL: Always use hmac.compare_digest, NEVER `==`!
        if not hmac.compare_digest(expected_sig, candidate_sig):
            raise BadSignature("HMAC signature mismatch (tampered payload)!")

        current_ts = int(now if now is not None else time.time())
        age = current_ts - int(ts_str)
        if age > max_age_seconds:
            raise BadSignature(f"Token expired ({age}s > {max_age_seconds}s).")

        padding = "=" * (-len(b64_body) % 4)
        raw_bytes = base64.urlsafe_b64decode(b64_body + padding)
        return json.loads(raw_bytes.decode("utf-8"))


class MiniDatabaseSessionStore:
    """
    Mirrors `django.contrib.sessions.backends.db.SessionStore`, including
    `cycle_key()` on authentication to defeat Session Fixation attacks.
    """

    def __init__(self) -> None:
        self._table: dict[str, dict[str, Any]] = {}

    def create_session(self, initial: dict[str, Any] | None = None) -> str:
        key = secrets.token_urlsafe(24)
        self._table[key] = dict(initial or {})
        return key

    def get(self, session_key: str) -> dict[str, Any]:
        return self._table.setdefault(session_key, {})

    def cycle_key(self, old_key: str) -> str:
        """
        Copies existing session data (e.g., anonymous cart items) under a brand-new
        session ID and deletes the pre-login key so an attacker who planted `old_key`
        cannot hijack the newly authenticated session!
        """
        existing_data = dict(self._table.pop(old_key, {}))
        new_key = secrets.token_urlsafe(24)
        self._table[new_key] = existing_data
        return new_key


class MiniCSRFEngine:
    """
    Rebuilds Django's BREACH-resistant Double-Submit Masked CSRF protection
    (`django.middleware.csrf`).
    """

    @staticmethod
    def generate_secret() -> str:
        return "".join(secrets.choice(CSRF_CHARS) for _ in range(CSRF_SECRET_LEN))

    @staticmethod
    def mask_secret(secret: str) -> str:
        """
        Produces a fresh 64-character token (`mask + cipher`) on every render so
        HTTP compression side-channel attacks (BREACH) never see a static secret.
        """
        mask = "".join(secrets.choice(CSRF_CHARS) for _ in range(CSRF_SECRET_LEN))
        pairs = zip(secret, mask, strict=True)
        cipher = "".join(
            CSRF_CHARS[(CSRF_CHARS.index(s) + CSRF_CHARS.index(m)) % len(CSRF_CHARS)]
            for s, m in pairs
        )
        return mask + cipher

    @staticmethod
    def unmask_token(token: str) -> str:
        if len(token) == CSRF_SECRET_LEN:
            return token
        if len(token) != CSRF_TOKEN_LEN:
            raise ValueError("Invalid CSRF token length.")
        mask, cipher = token[:CSRF_SECRET_LEN], token[CSRF_SECRET_LEN:]
        return "".join(
            CSRF_CHARS[(CSRF_CHARS.index(c) - CSRF_CHARS.index(m)) % len(CSRF_CHARS)]
            for c, m in zip(cipher, mask, strict=True)
        )

    @classmethod
    def verify_post(cls, cookie_token: str | None, submitted_token: str | None) -> bool:
        if not cookie_token or not submitted_token:
            return False
        try:
            cookie_secret = cls.unmask_token(cookie_token)
            submitted_secret = cls.unmask_token(submitted_token)
        except ValueError:
            return False
        return hmac.compare_digest(cookie_secret, submitted_secret)


class MiniPBKDF2Hasher:
    """
    Rebuilds `django.contrib.auth.hashers.PBKDF2PasswordHasher` storage format:
        pbkdf2_sha256$<iterations>$<salt>$<base64_hash>
    """

    algorithm = "pbkdf2_sha256"
    default_iterations = 300_000

    @classmethod
    def encode(cls, password: str, salt: str | None = None, iterations: int | None = None) -> str:
        salt = salt or secrets.token_urlsafe(12)
        iters = iterations or cls.default_iterations
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), iters
        )
        b64_hash = base64.b64encode(dk).decode("ascii").strip()
        return f"{cls.algorithm}${iters}${salt}${b64_hash}"

    @classmethod
    def verify(cls, password: str, encoded: str) -> bool:
        algo, iter_str, salt, _ = encoded.split("$", 3)
        if algo != cls.algorithm:
            return False
        candidate = cls.encode(password, salt=salt, iterations=int(iter_str))
        return hmac.compare_digest(encoded, candidate)


if __name__ == "__main__":
    # 1. Verify HMAC signed cookie session + tamper rejection + max_age expiration
    signer = MiniTimestampSigner(secret_key="nexus-super-secret-key")
    cookie_val = signer.sign_object({"user_id": 42, "cart_id": 99}, now=1000)
    assert signer.unsign_object(cookie_val, max_age_seconds=60, now=1030) == {
        "user_id": 42,
        "cart_id": 99,
    }
    try:
        signer.unsign_object(cookie_val + "x", now=1030)
        raise AssertionError("Tampered token must fail!")
    except BadSignature:
        pass

    # 2. Verify Session Fixation defense via cycle_key()
    store = MiniDatabaseSessionStore()
    anon_key = store.create_session({"cart_skus": ["LAP-14"]})
    authed_key = store.cycle_key(anon_key)
    assert authed_key != anon_key
    assert store.get(authed_key)["cart_skus"] == ["LAP-14"]

    # 3. Verify BREACH-resistant CSRF masking: two masks look completely different,
    #    yet both verify against the same underlying cookie secret!
    csrf_secret = MiniCSRFEngine.generate_secret()
    masked_1 = MiniCSRFEngine.mask_secret(csrf_secret)
    masked_2 = MiniCSRFEngine.mask_secret(csrf_secret)
    assert masked_1 != masked_2
    assert MiniCSRFEngine.verify_post(masked_1, masked_2) is True
    assert MiniCSRFEngine.verify_post(masked_1, MiniCSRFEngine.mask_secret(MiniCSRFEngine.generate_secret())) is False

    # 4. Verify Salted PBKDF2-HMAC-SHA256 Password Hashing
    hashed_pw = MiniPBKDF2Hasher.encode("correct-horse-battery-staple")
    assert MiniPBKDF2Hasher.verify("correct-horse-battery-staple", hashed_pw) is True
    assert MiniPBKDF2Hasher.verify("wrong-password", hashed_pw) is False
    print("[Ch10 Security] Verified HMAC Sessions, cycle_key(), Masked CSRF, and PBKDF2 Hashing!")
