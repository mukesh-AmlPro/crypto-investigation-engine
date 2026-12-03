"""Per-request context shared by logging and the audit trail."""
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("amlpro_request_id", default="")
client_ip_var: ContextVar[str] = ContextVar("amlpro_client_ip", default="")
user_agent_var: ContextVar[str] = ContextVar("amlpro_user_agent", default="")
method_var: ContextVar[str] = ContextVar("amlpro_method", default="")
path_var: ContextVar[str] = ContextVar("amlpro_path", default="")


def current_context() -> dict:
    return {
        "request_id": request_id_var.get(),
        "ip": client_ip_var.get(),
        "user_agent": user_agent_var.get()[:300],
        "method": method_var.get(),
        "path": path_var.get(),
    }
