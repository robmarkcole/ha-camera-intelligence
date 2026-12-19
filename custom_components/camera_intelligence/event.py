"""Deduplicated arrivals for Home Assistant automations."""

from homeassistant.components.event import EventEntity

from .const import LABELS
from .entity import LabEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Arrival(entry, "arrival")])


class Arrival(LabEntity, EventEntity):
    _attr_name = "Camera intelligence arrival"
    _attr_event_types = list(LABELS)

    def update_from_runtime(self, event_type):
        self._attr_available = self.runtime.online
        if event_type is not None:
            self._trigger_event(event_type, {"synthetic": True})
