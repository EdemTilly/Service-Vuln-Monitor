"""Shared normalized-finding data model, produced by every source-specific normalizer."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional, get_args

Severity = Literal["Critical", "High", "Medium", "Low", "None", "Unknown"]
VALID_SEVERITIES: frozenset[str] = frozenset(get_args(Severity))


@dataclass(frozen=True)
class AffectedProduct:
    """One product/version affected by a finding, as extracted from CPE/PURL data."""

    vendor: Optional[str] = None
    product: Optional[str] = None
    cpe: Optional[str] = None
    purl: Optional[str] = None
    version_range: Optional[str] = None


@dataclass(frozen=True)
class NormalizedFinding:
    """A vulnerability finding in the common shape all sources are converted to."""

    source: str
    external_id: str
    title: str
    description: str
    severity: Severity
    cvss_score: Optional[Decimal]
    published_at: Optional[datetime]
    updated_at: Optional[datetime]
    affected_products: list[AffectedProduct] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(
            {
                "source": self.source,
                "external_id": self.external_id,
                "title": self.title,
                "description": self.description,
                "severity": self.severity,
                "cvss_score": str(self.cvss_score) if self.cvss_score is not None else None,
                "published_at": self.published_at.isoformat() if self.published_at else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
                "affected_products": [asdict(p) for p in self.affected_products],
            }
        )

    @classmethod
    def from_json(cls, data: str) -> "NormalizedFinding":
        raw = json.loads(data)
        return cls(
            source=raw["source"],
            external_id=raw["external_id"],
            title=raw["title"],
            description=raw["description"],
            severity=raw["severity"],
            cvss_score=(
                Decimal(raw["cvss_score"]) if raw["cvss_score"] is not None else None
            ),
            published_at=(
                datetime.fromisoformat(raw["published_at"])
                if raw["published_at"]
                else None
            ),
            updated_at=(
                datetime.fromisoformat(raw["updated_at"]) if raw["updated_at"] else None
            ),
            affected_products=[
                AffectedProduct(**p) for p in raw["affected_products"]
            ],
        )
