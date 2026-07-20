import base64
import hashlib
import io
import secrets
from urllib.parse import quote

import pyotp
import qrcode
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password


def _fernet():
    source = (settings.FIELD_ENCRYPTION_KEY or settings.SECRET_KEY).encode("utf-8")
    key = base64.urlsafe_b64encode(hashlib.sha256(source).digest())
    return Fernet(key)


def encrypt_secret(secret):
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(value):
    return _fernet().decrypt(value.encode("ascii")).decode("utf-8")


def new_totp_secret():
    return pyotp.random_base32()


def provisioning_uri(user, secret):
    label = quote(f"Human Potentials:{user.email or user.username}")
    issuer = quote("Human Potentials")
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"


def qr_data_uri(uri):
    image = qrcode.make(uri)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def verify_totp(device, code):
    secret = decrypt_secret(device.encrypted_secret)
    totp = pyotp.TOTP(secret)
    try:
        step = int(totp.timecode(__import__("datetime").datetime.now()))
    except (TypeError, ValueError):
        return False
    if step <= device.last_used_step:
        return False
    if not totp.verify(str(code).replace(" ", ""), valid_window=1):
        return False
    device.last_used_step = step
    device.save(update_fields=["last_used_step", "updated_at"])
    return True


def generate_recovery_codes(count=8):
    return [f"{secrets.token_hex(4)}-{secrets.token_hex(4)}" for _ in range(count)]


def hash_recovery_code(code):
    return make_password(code)


def recovery_code_matches(code, encoded):
    return check_password(code.strip().lower(), encoded)


def sha256_file(uploaded_file):
    digest = hashlib.sha256()
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
    uploaded_file.seek(0)
    return digest.hexdigest()
