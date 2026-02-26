import base64
import hashlib
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def derive_aes256_key(secret_key: str) -> bytes:
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    if len(digest) != 32:
        raise ValueError("Expected 32-byte SHA-256 digest")
    return digest


def encrypt_str(*, key: bytes, plaintext: str) -> str:
    aesgcm = AESGCM(key)
    nonce = secrets.token_bytes(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    packed = nonce + ciphertext
    return base64.urlsafe_b64encode(packed).decode("utf-8")


def decrypt_str(*, key: bytes, packed_b64: str) -> str:
    raw = base64.urlsafe_b64decode(packed_b64.encode("utf-8"))
    if len(raw) < 13:
        raise ValueError("Encrypted payload is too short")
    nonce = raw[:12]
    ciphertext = raw[12:]
    aesgcm = AESGCM(key)
    plaintext = aesgcm.decrypt(nonce, ciphertext, None)
    return plaintext.decode("utf-8")

