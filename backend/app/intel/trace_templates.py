"""Graph templates: ready-made trace settings for common investigations (roadmap S3.22.06).

Each template fills the fund-flow form with a direction, depth and wallet budget suited to one question, plus what to
read first in the result. They only pre-fill the form; the investigator can change anything before tracing.
"""
from fastapi import APIRouter, Depends

from app.auth import get_current_user

TEMPLATES = [
    {"id": "victim_loss", "name": "Where did the stolen funds go?", "direction": "forward", "max_hops": 3, "max_addresses": 20,
     "needs_target": False, "read_first": "Why the trace stops (services and funds not moved on), then exposure paths.",
     "seed_hint": "The wallet that received the victim's funds"},
    {"id": "source_of_funds", "name": "Where did this wallet's money come from?", "direction": "backward", "max_hops": 2,
     "max_addresses": 20, "needs_target": False, "read_first": "Exposure table and the first hop's labelled senders.",
     "seed_hint": "The wallet being reviewed"},
    {"id": "cash_out", "name": "Find exchange cash-out points", "direction": "forward", "max_hops": 4, "max_addresses": 40,
     "needs_target": False, "read_first": "Endpoints marked 'service': these are where a preservation request can go.",
     "seed_hint": "A wallet holding the funds"},
    {"id": "counterparties", "name": "Who does this wallet deal with?", "direction": "both", "max_hops": 1, "max_addresses": 40,
     "needs_target": False, "read_first": "Labelled neighbours in both directions.", "seed_hint": "The wallet being reviewed"},
    {"id": "path_to_known", "name": "Is there a path to a known address?", "direction": "forward", "max_hops": 3, "max_addresses": 40,
     "needs_target": True, "read_first": "The selected path and its transfers; no path found does not mean there is none.",
     "seed_hint": "Starting wallet; put the known address in 'Find path to address'"},
]
router = APIRouter(prefix="/api/v1/intel/trace-templates", tags=["Intelligence"])


@router.get("")
def list_templates(user=Depends(get_current_user)):
    return {"templates": TEMPLATES, "note": "Templates only pre-fill the form; every setting can be changed before tracing."}
