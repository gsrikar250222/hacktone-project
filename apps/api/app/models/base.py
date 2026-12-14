"""Shared building blocks for every collection: timestamps, GeoJSON, demo flag."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from beanie import Document, Insert, Replace, Save, SaveChanges, Update, before_event
from pydantic import BaseModel, Field, field_validator


def utcnow() -> datetime:
    return datetime.now(UTC)


class GeoPoint(BaseModel):
    """GeoJSON Point. NOTE: coordinates are [longitude, latitude]."""

    type: Literal["Point"] = "Point"
    coordinates: list[float] = Field(min_length=2, max_length=2)

    @field_validator("coordinates")
    @classmethod
    def _valid(cls, v: list[float]) -> list[float]:
        lng, lat = v
        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            raise ValueError("coordinates must be [lng, lat] within range")
        return v

    @classmethod
    def of(cls, lat: float, lng: float) -> GeoPoint:
        return cls(coordinates=[lng, lat])

    @property
    def lat(self) -> float:
        return self.coordinates[1]

    @property
    def lng(self) -> float:
        return self.coordinates[0]

    def latlng(self) -> dict[str, float]:
        return {"lat": self.lat, "lng": self.lng}


class TimestampedDocument(Document):
    createdAt: datetime = Field(default_factory=utcnow)
    updatedAt: datetime = Field(default_factory=utcnow)
    isDemo: bool = False  # true only for records created by scripts/seed.py

    @before_event(Insert)
    def _on_insert(self) -> None:
        now = utcnow()
        self.createdAt = self.createdAt or now
        self.updatedAt = now

    @before_event(Replace, Save, SaveChanges, Update)
    def _on_update(self) -> None:
        self.updatedAt = utcnow()

    class Settings:
        use_state_management = True
        validate_on_save = True
