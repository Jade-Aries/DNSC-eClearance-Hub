import os
import secrets
from io import BytesIO

import qrcode
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from database import get_connection


TOKEN_MAX_AGE = int(os.getenv("QR_TOKEN_MAX_AGE", "2592000"))


def _token_serializer():
    secret_key = os.getenv("FLASK_SECRET_KEY")

    if not secret_key:
        raise ValueError("FLASK_SECRET_KEY is required for QR tokens.")

    return URLSafeTimedSerializer(
        secret_key,
        salt="dnsceclearance-qr"
    )


def generate_verification_token(clearance_record_id):
    """Generate a signed, time-limited verification token."""
    return _token_serializer().dumps({
        "record_id": clearance_record_id,
        "nonce": secrets.token_urlsafe(16)
    })


def generate_student_clearance_token(student_id):
    """Generate a signed token for a student's complete clearance summary."""
    return _token_serializer().dumps({
        "student_id": student_id,
        "nonce": secrets.token_urlsafe(16)
    })


def verify_verification_token(token, clearance_record_id):
    try:
        payload = _token_serializer().loads(
            token,
            max_age=TOKEN_MAX_AGE
        )
    except (BadSignature, SignatureExpired):
        return False

    return payload.get("record_id") == clearance_record_id


def verify_student_clearance_token(token, student_id):
    try:
        payload = _token_serializer().loads(
            token,
            max_age=TOKEN_MAX_AGE
        )
    except (BadSignature, SignatureExpired):
        return False

    return payload.get("student_id") == student_id


def get_student_id_from_clearance_token(token):
    try:
        payload = _token_serializer().loads(
            token,
            max_age=TOKEN_MAX_AGE
        )
    except (BadSignature, SignatureExpired):
        return None

    return payload.get("student_id")


def create_verification_token(clearance_record_id):
    """Create or retrieve a token for a clearance record."""

    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT verification_token, revoked
                FROM clearance_verifications
                WHERE clearance_record_id = %s
            """, (clearance_record_id,))

            existing = cur.fetchone()

            if existing and not existing[1]:
                return existing[0]

            token = generate_verification_token(clearance_record_id)

            cur.execute("""
                INSERT INTO clearance_verifications (
                    clearance_record_id,
                    verification_token,
                    revoked
                )
                VALUES (%s, %s, FALSE)
                ON CONFLICT (clearance_record_id)
                DO UPDATE SET
                    verification_token = EXCLUDED.verification_token,
                    revoked = FALSE
                RETURNING verification_token
            """, (clearance_record_id, token))

            result = cur.fetchone()

        conn.commit()
        return result[0]

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def generate_qr_image(verification_url):
    """Generate a PNG QR code image in memory."""

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4
    )

    qr.add_data(verification_url)
    qr.make(fit=True)

    image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    output = BytesIO()
    image.save(output, format="PNG")
    output.seek(0)

    return output
