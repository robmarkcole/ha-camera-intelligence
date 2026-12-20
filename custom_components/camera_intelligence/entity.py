"""Push updates shared by the lab entities."""

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL


class LabEntity(Entity):
    _attr_should_poll = False

    def __init__(self, entry, key):
        self.runtime = entry.runtime_data
        self._attr_unique_id = f"{DOMAIN}_{key}"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL, self.refresh))
        self.update_from_runtime(None)

    @callback
    def refresh(self, arrival):
        self.update_from_runtime(arrival)
        self.async_write_ha_state()
