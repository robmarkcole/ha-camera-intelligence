"""Aggregate and per-class arrival entities for Home Assistant automations."""

from homeassistant.components.event import EventEntity

from .entity import LabEntity
from .scheduler import LABELS


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Arrival(entry), *(Arrival(entry, kind) for kind in LABELS)])


class Arrival(LabEntity, EventEntity):
    def __init__(self, entry, kind=None):
        super().__init__(entry, f"{kind}_arrival" if kind else "arrival")
        self.kind = kind
        self._attr_name = (
            f"Camera intelligence {kind} arrival"
            if kind
            else "Camera intelligence arrival"
        )
        self._attr_event_types = [kind] if kind else list(LABELS)

    def update_from_runtime(self, arrival):
        self._attr_available = self.runtime.online
        if arrival and (self.kind is None or arrival["label"] == self.kind):
            self._trigger_event(
                arrival["label"],
                {
                    "synthetic": True,
                    "zone": arrival["zone"],
                    "count": arrival["count"],
                    "score": arrival["score"],
                },
            )
