"""Configure only generated sources and available development workers."""

import probatio
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig

from .const import DOMAIN, LAB, available
from .scheduler import ZONES


def choices(items):
    if isinstance(items, dict):
        items = [{"value": key, "label": label} for key, label in items.items()]
    return SelectSelector(SelectSelectorConfig(options=items))


def settings(lab, defaults):
    cameras, models = available(lab)
    return {
        probatio.Required(
            "camera", default=defaults.get("camera", next(iter(cameras)))
        ): choices(cameras),
        probatio.Required(
            "model", default=defaults.get("model", next(iter(models)))
        ): choices(models),
        probatio.Required("zone", default=defaults.get("zone", "full")): choices(
            list(ZONES)
        ),
        probatio.Required("baseline", default=defaults.get("baseline", "2")): choices(
            ["1", "2"]
        ),
        probatio.Required("adaptive", default=defaults.get("adaptive", "off")): choices(
            ["off", "3"]
        ),
        probatio.Required(
            "motion", default=defaults.get("motion", "off" if lab is None else "4")
        ): choices(["off", "2", "4"] if lab is not None else ["off"]),
    }


class Options(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        lab = self.hass.data.get(LAB)
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(settings(lab, self.config_entry.options)),
        )


@callback
def options_flow(entry):
    return Options()


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    async_get_options_flow = staticmethod(options_flow)

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        if user_input is not None:
            return self.async_create_entry(
                title="Camera Intelligence", data={}, options=user_input
            )
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(settings(self.hass.data.get(LAB), {})),
        )
