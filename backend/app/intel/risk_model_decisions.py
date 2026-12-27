"""Bounded decision history and authoritative decisions for running models (S7.23)."""

_COLUMNS = "model, version, status, note, decided_by, decided_at"


def model_decisions(db, running: dict, *, show_decider: bool) -> tuple[list[dict], dict]:
    """Keep the recent history bounded without losing older, applicable decisions."""
    def visible(row):
        if row is None:
            return None
        decision = dict(row)
        if not show_decider:
            decision["decided_by"] = "Super Admin"
        return decision

    history = [visible(row) for row in db.execute(
        f"SELECT {_COLUMNS} FROM risk_model_activations ORDER BY id DESC LIMIT 50"
    )]
    decisions = {}
    for model, version in running.items():
        row = db.execute(
            f"SELECT {_COLUMNS} FROM risk_model_activations WHERE model = ? AND version = ? ORDER BY id DESC LIMIT 1",
            (model, version),
        ).fetchone()
        decisions[model] = visible(row)
    return history, decisions
