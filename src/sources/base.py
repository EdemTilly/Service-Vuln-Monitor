"""Shared types for source clients that fetch raw vulnerability findings."""

from typing import Protocol, TypedDict


class SourceRecord(TypedDict):
    """A single raw finding as fetched from an external source, before normalization."""

    source: str
    external_id: str
    raw_payload: dict
    payload_hash: str


class SourceClient(Protocol):
    """A client that fetches raw findings from one vulnerability data source."""

    def fetch(self) -> list[SourceRecord]: ...
