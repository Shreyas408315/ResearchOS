import re
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, StringConstraints, field_validator, model_validator

from app.evaluation.dataset import Record

Text = Annotated[str, StringConstraints(min_length=1, max_length=4000)]
Permission = Literal[
    "open_license_verified", "public_domain_verified", "permission_obtained",
    "personal_evaluation_only", "permission_unclear", "restricted_or_paywalled",
]
SHAREABLE = {"open_license_verified", "public_domain_verified", "permission_obtained"}
DOI = Annotated[str, StringConstraints(pattern=r"^10\.\d{4,9}/\S+$")]
Arxiv = Annotated[str, StringConstraints(
    pattern=r"^(\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})v[1-9]\d*$",
)]


class Publication(Record):
    title: Text
    authors: Annotated[tuple[Text, ...], Field(min_length=1)]
    publication_year: Annotated[int, Field(ge=1000, le=9999)]
    venue: Text
    topic_group: Literal["ai_ml_nlp", "rag_llm_agents"]
    doi: DOI | None = None
    arxiv_id: Arxiv | None = None
    discovery_source: Text
    discovery_url: HttpUrl
    original_source_url: HttpUrl
    full_text_url: HttpUrl | None = None
    permission_class: Permission
    licence: Text | None = None
    permission_reference: HttpUrl | None = None
    permission_evidence: Text | None = None
    reuse_scope: Text | None = None
    provenance_notes: Text

    @field_validator("doi", mode="before")
    @classmethod
    def normalize_doi(cls, value):
        if isinstance(value, str):
            return value.strip().lower().removeprefix("https://doi.org/").removeprefix("doi:")
        return value

    @field_validator("discovery_url", "original_source_url", "full_text_url", "permission_reference")
    @classmethod
    def clean_link(cls, value):
        if value and (value.username or value.password):
            raise ValueError("Use a publication URL without credentials")
        return value

    @model_validator(mode="after")
    def documented_permission(self):
        if self.permission_class in SHAREABLE:
            if not all((self.full_text_url, self.licence, self.permission_evidence, self.reuse_scope)):
                raise ValueError("Document the actual full-text URL, terms, permission evidence and reuse scope")
            if self.permission_class != "permission_obtained" and not self.permission_reference:
                raise ValueError("Verified public terms require an authoritative permission URL")
        return self

    @property
    def arxiv_work(self):
        return re.sub(r"v[1-9]\d*$", "", self.arxiv_id) if self.arxiv_id else None

    def duplicate_keys(self):
        return {
            field: value for field, value in (
                ("DOI", self.doi), ("arXiv work", self.arxiv_work),
                ("original source URL", str(self.original_source_url).removesuffix("/")),
            ) if value
        }
