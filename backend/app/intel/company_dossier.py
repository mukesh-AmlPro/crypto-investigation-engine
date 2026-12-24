"""S10.6.01: assemble analyst-supplied public corporate evidence offline."""
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.auth import get_current_user
from app.provider_config import private_url_host

router = APIRouter()


class PublicReference(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    kind: Literal["registry", "allegation", "charge", "conviction", "correction"]
    source: str = Field(min_length=1, max_length=160)
    source_url: str = Field(min_length=1, max_length=1000)
    published_on: date
    observed_on: date
    summary: str = Field(min_length=1, max_length=1000)
    corrects: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,40}$")

    @field_validator("source_url")
    @classmethod
    def public_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or private_url_host(parsed.hostname)
                or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment
                or parsed.port == 0 or "\\" in value
                or any(ch.isspace() or not ch.isprintable() for ch in value)):
            raise ValueError("Use a public HTTPS reference without credentials, query or fragment")
        return value

    @model_validator(mode="after")
    def validate_reference(self):
        if not self.published_on <= self.observed_on <= date.today():
            raise ValueError("Publication and observation dates must be chronological and non-future")
        if (self.kind == "correction") != (self.corrects is not None):
            raise ValueError("A correction must identify the reference it corrects")
        return self


class CompanyDossier(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    company_name: str = Field(min_length=1, max_length=180)
    jurisdiction: str = Field(min_length=1, max_length=120)
    registry_number: str = Field(min_length=1, max_length=100)
    permitted_public_corporate_sources: Literal[True]
    references: list[PublicReference] = Field(max_length=25)

    @field_validator("permitted_public_corporate_sources", mode="before")
    @classmethod
    def require_attestation(cls, value):
        if value is not True:
            raise ValueError("Confirm that the corporate references are public and permitted for use")
        return value

    @model_validator(mode="after")
    def validate_corrections(self):
        seen = {}
        corrected = set()
        for ref in self.references:
            if ref.id in seen:
                raise ValueError("Reference identifiers must be unique")
            if ref.corrects:
                original = seen.get(ref.corrects)
                if (original is None or ref.corrects in corrected
                        or ref.published_on < original.published_on or ref.observed_on < original.observed_on):
                    raise ValueError("A correction must follow an earlier, currently uncorrected reference")
                corrected.add(ref.corrects)
            seen[ref.id] = ref
        return self


@router.post("/company-dossier")
def company_dossier(payload: CompanyDossier, user=Depends(get_current_user)):
    """Return a reviewable dossier without fetching sources or persisting submitted claims."""
    corrected = {ref.corrects for ref in payload.references if ref.corrects}
    return {
        "company_name": payload.company_name,
        "jurisdiction": payload.jurisdiction,
        "registry_number": payload.registry_number,
        "references": [ref.model_dump(mode="json") | {"superseded": ref.id in corrected}
                       for ref in payload.references],
        "coverage": "analyst_supplied_only",
        "verification_status": "unverified",
        "review_required": True,
        "note": ("Analyst-supplied public corporate references only. AMLPro has not retrieved or verified them. "
                 "Confirm the legal entity, source rights, dates and current status before relying on the dossier. "
                 "Allegations, charges and convictions remain separate reported claims. Corrections retain prior claims. "
                 "Missing references provide no assurance of safety. Do not submit personal data."),
    }
