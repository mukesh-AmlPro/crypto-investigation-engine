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
uid = str(uuid.uuid4())
with connect() as db:
    db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
               "VALUES (?,?,?,?,?,?,1,?,?,?)",
               (uid, email, '"><img data-xss="display-name" src=x>', salt, digest, "investigator", ts, ts, "default"))
    # The browser checks download case reports, which need the Pro plan (owner decision 2026-12-19).
    from app.entitlements import ensure_schema as ent_schema
    ent_schema(db)
    db.execute("INSERT OR REPLACE INTO user_plan_assignments (user_id, plan, updated_at, updated_by) VALUES (?,?,?,?)",
               (uid, "pro", ts, "ci seed"))
print("seeded", email)
