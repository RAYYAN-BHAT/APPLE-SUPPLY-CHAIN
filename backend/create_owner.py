import getpass
import hashlib
import os
import secrets

import psycopg
from dotenv import load_dotenv


load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
database_url = os.getenv("DATABASE_URL")
if not database_url:
    raise SystemExit("DATABASE_URL is missing. Set it in backend/.env first.")

email = input("Owner email: ").strip().lower()
password = getpass.getpass("Owner password (8+ characters): ")
confirmation = getpass.getpass("Confirm password: ")

if len(password) < 8 or len(password) > 128:
    raise SystemExit("Password must be between 8 and 128 characters.")
if password != confirmation:
    raise SystemExit("Passwords did not match.")
if "@" not in email or len(email) > 100:
    raise SystemExit("Enter a valid email address.")

salt = secrets.token_hex(16)
digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 600_000)
password_hash = "pbkdf2_sha256" + "$" + salt + "$" + digest.hex()

with psycopg.connect(database_url) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT user_id, farmer_id FROM users WHERE LOWER(email) = %s;", (email,))
        existing = cur.fetchone()
        if existing and existing[1] is not None:
            raise SystemExit("That email belongs to a farmer account. Enter a different email for the owner.")

        if existing:
            cur.execute(
                "UPDATE users SET password_hash = %s, role = 'Owner' WHERE user_id = %s RETURNING user_id;",
                (password_hash, existing[0]),
            )
            user_id = cur.fetchone()[0]
            action = "Owner password reset for"
        else:
            cur.execute(
                """
                INSERT INTO users (farmer_id, email, password_hash, role)
                VALUES (NULL, %s, %s, 'Owner')
                RETURNING user_id;
                """,
                (email, password_hash),
            )
            user_id = cur.fetchone()[0]
            action = "Owner account created for"

print(action, email, "(user ID", user_id, ")")
