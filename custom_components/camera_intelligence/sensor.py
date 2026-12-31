"""Snapshot-to-result latency and scheduling counters."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory, UnitOfTime

from .entity import LabEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Latency(entry, "latency")])


class Latency(LabEntity, SensorEntity):
    _unrecorded_attributes = frozenset({"counts", "total_boxes"})
    _attr_name = "Camera intelligence latency"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def update_from_runtime(self, event_type):
        self._attr_available = self.runtime.online
        self._attr_native_value = self.runtime.latency_ms
        self._attr_extra_state_attributes = self.runtime.diagnostics()
