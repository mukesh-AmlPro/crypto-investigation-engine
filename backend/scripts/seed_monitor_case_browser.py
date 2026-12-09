"""Seed scoped case navigation fixtures for the ephemeral browser job."""
import os

from app.case_management import initialize_case_store
from app.db import connect
from app.intel.monitoring import ensure_schema, now_iso

if os.getenv("ENVIRONMENT", "").lower() in {"prod", "production"} or os.getenv(
    "AMLPRO_CASES_DB_PATH"
) != "/tmp/amlpro-browser-check.sqlite3":
    raise SystemExit("Browser fixtures require the ephemeral CI database")

initialize_case_store()
with connect() as db:
    ensure_schema(db)
    analyst = db.execute("SELECT id, tenant_id FROM users WHERE email=?",
                         (os.environ["AMLPRO_BROWSER_TEST_EMAIL"],)).fetchone()
    admin = db.execute("SELECT id FROM users WHERE email=?",
                       (os.environ["AMLPRO_BOOTSTRAP_ADMIN_EMAIL"],)).fetchone()
    at = now_iso()
    for suffix, owner in (("allowed", analyst["id"]), ("denied", admin["id"])):
        case = "browser-monitor-" + suffix
        db.execute("INSERT INTO cases (id,title,tenant_id,owner_user_id,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                   (case, "Browser fixture case " + suffix, analyst["tenant_id"], owner, at, at))
        db.execute(
            "INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,"
            "severity,title,assigned_user_id,case_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (case, analyst["tenant_id"], owner, case, "ethereum", "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed",
             "activity", "low", "Browser fixture alert " + suffix, analyst["id"], case, at, at),
        )
