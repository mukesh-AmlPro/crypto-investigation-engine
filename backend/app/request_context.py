"""Per-request context shared by logging and the audit trail."""
import ipaddress as _ipaddress
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("amlpro_request_id", default="")
client_ip_var: ContextVar[str] = ContextVar("amlpro_client_ip", default="")
user_agent_var: ContextVar[str] = ContextVar("amlpro_user_agent", default="")
method_var: ContextVar[str] = ContextVar("amlpro_method", default="")
path_var: ContextVar[str] = ContextVar("amlpro_path", default="")
# The case a person says this request is work for (header X-AMLPro-Case). Unchecked text until case_quota has checked access.
work_case_var: ContextVar[str] = ContextVar("amlpro_work_case", default="")


def current_context() -> dict:
    return {
        "request_id": request_id_var.get(),
        "ip": client_ip_var.get(),
        "user_agent": user_agent_var.get()[:300],
        "method": method_var.get(),
        "path": path_var.get(),
    }


_CGNAT = _ipaddress.ip_network("100.64.0.0/10")  # carrier-grade NAT range used by some platform proxies


def _is_internal(ip) -> bool:
    return ip.is_private or ip.is_loopback or ip.is_link_local or (ip.version == 4 and ip in _CGNAT)


def client_ip(request) -> str:
    """The real client address behind a platform proxy (for example Railway's edge).

    The forwarded header is read only when the direct peer is an internal address, so a client on the
    public internet cannot set it. It is read from the right: entries there were appended by the proxies,
    while a client can only prepend values. The first public address from the right is the client.
    """
    peer = request.client.host if request.client else "unknown"
    try:
        peer_ip = _ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if not _is_internal(peer_ip):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    for part in reversed([p.strip() for p in forwarded.split(",") if p.strip()]):
        try:
            ip = _ipaddress.ip_address(part)
        except ValueError:
            break  # malformed hop: stop rather than trust anything to its left
        if not _is_internal(ip):
            return str(ip)
    return peer
