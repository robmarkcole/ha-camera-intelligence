"""Only the lab's synthetic input can be selected."""

import probatio
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig

from .const import CAMERA, DOMAIN, LAB
from .scheduler import ZONES


def choices(items):
    return SelectSelector(SelectSelectorConfig(options=items))


def settings(defaults):
    return {
        probatio.Required("zone", default=defaults.get("zone", "full")): choices(
            list(ZONES)
        ),
        probatio.Required("baseline", default=defaults.get("baseline", "2")): choices(
            ["1", "2"]
        ),
        probatio.Required("adaptive", default=defaults.get("adaptive", "off")): choices(
            ["off", "3"]
        ),
        probatio.Required("motion", default=defaults.get("motion", "4")): choices(
            ["off", "2", "4"]
        ),
    }


class Options(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(settings(self.config_entry.options)),
        )


@callback
def options_flow(entry):
    return Options()


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    async_get_options_flow = staticmethod(options_flow)

    async def async_step_user(self, user_input=None):
        if LAB not in self.hass.data:
            return self.async_abort(reason="lab_required")
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        if user_input is not None:
            if user_input.get("camera") != CAMERA:
                return self.async_abort(reason="lab_required")
            return self.async_create_entry(
                title="Camera Intelligence",
                data={"camera": CAMERA},
                options={
                    key: user_input[key]
                    for key in ("baseline", "motion", "zone", "adaptive")
                },
            )
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required("camera", default=CAMERA): choices([CAMERA]),
                    **settings({}),
                }
            ),
        )
