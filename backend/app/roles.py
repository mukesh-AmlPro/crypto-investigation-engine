"""The two AMLPro roles (master prompt, section 4).

AMLPro has exactly two roles:

* ``super_admin`` - exactly ONE account on the whole platform. Full control.
  It cannot be created through the API, cannot be self-assigned, cannot be
  deactivated and must use multi-factor authentication.
* ``investigator`` - every other user.

Older databases used ``admin`` / ``senior_analyst`` / ``analyst``. They are
migrated once at start-up (see ``app.auth.migrate_legacy_roles``).
"""

SUPER_ADMIN = "super_admin"
INVESTIGATOR = "investigator"
ROLES = (SUPER_ADMIN, INVESTIGATOR)

ROLE_LABELS = {SUPER_ADMIN: "Super Admin", INVESTIGATOR: "Investigator"}

# Legacy role names -> new role names. "admin" is only a candidate for
# Super Admin: if several admins exist, only one keeps full control.
LEGACY_ROLE_MAP = {"admin": SUPER_ADMIN, "senior_analyst": INVESTIGATOR, "analyst": INVESTIGATOR}


def normalise(role: str) -> str:
    """Map a role name (new or legacy) to one of the two current roles."""
    role = (role or "").strip().lower()
    if role in ROLES:
        return role
    return LEGACY_ROLE_MAP.get(role, role)


def is_super_admin(user: dict | None) -> bool:
    return bool(user) and user.get("role") == SUPER_ADMIN
