"""Read-only reachability check of the Safe Transaction Service for every supported network.

Informational: it calls only GET /api/v1/about/ and prints what each service returned.
Reachability is not proof that every Safe is indexed.
"""
import asyncio

from app.chains.base import ChainError
from app.intel.safe_monitor import SAFE_NETWORKS, SafeService


async def check(network: str) -> tuple[str, str, str]:
    service = SafeService(network)
    try:
        about = await service.about()
        version = about.get("version") if isinstance(about, dict) else None
        return network, "REACHABLE" if version else "UNEXPECTED_RESPONSE", f"{service.base_url} version={version}"
    except ChainError as exc:
        return network, exc.code.upper(), f"{service.base_url} {' '.join(str(exc).split())[:160]}"


async def main() -> None:
    rows = await asyncio.gather(*(check(n) for n in SAFE_NETWORKS))
    print("SAFE NETWORK         STATUS               DETAIL")
    for network, status, detail in rows:
        print(f"{network:<20} {status:<20} {detail}")
    ok = sum(status == "REACHABLE" for _, status, _ in rows)
    print(f"{ok}/{len(rows)} Safe Transaction Service endpoints reachable (no API key unless AMLPRO_SAFE_API_KEY is set).")


if __name__ == "__main__":
    asyncio.run(main())
