"""Create a throwaway Investigator for the browser security check (CI only, ephemeral database).

The display name itself carries an HTML payload, so the account chip is covered too.
Reads AMLPRO_BROWSER_TEST_EMAIL / AMLPRO_BROWSER_TEST_PASSWORD; refuses to run in production.
"""
import datetime
import os
import sys
import uuid

if os.getenv("ENVIRONMENT", "").lower() == "production":
    sys.exit("refusing to seed a test account in production")

from app.auth import hash_password, initialize_auth_store  # noqa: E402
from app.db import connect  # noqa: E402

email, password = os.environ["AMLPRO_BROWSER_TEST_EMAIL"], os.environ["AMLPRO_BROWSER_TEST_PASSWORD"]
initialize_auth_store()
salt, digest = hash_password(password)
ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
with connect() as db:
    db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
               "VALUES (?,?,?,?,?,?,1,?,?,?)",
               (str(uuid.uuid4()), email, '"><img data-xss="display-name" src=x>', salt, digest, "investigator", ts, ts, "default"))
print("seeded", email)
