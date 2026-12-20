"""Availability of the paired development pipeline."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory

from .entity import LabEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Connectivity(entry, "connectivity")])


class Connectivity(LabEntity, BinarySensorEntity):
    _attr_name = "Camera intelligence connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def update_from_runtime(self, event_type):
        self._attr_is_on = self.runtime.online
