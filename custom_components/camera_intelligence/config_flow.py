"""Set up the pilot worker or a generated demonstration."""

import probatio
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from .camera import source_id
from .pairing import pair

from .const import DOMAIN, LAB, MODELS, available
from .scheduler import ZONES


def choices(items):
    if isinstance(items, dict):
        items = [{"value": key, "label": label} for key, label in items.items()]
    return SelectSelector(SelectSelectorConfig(options=items))


def settings(lab, defaults, remote=None):
    cameras, models = available(lab, remote)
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


def evaluation_settings(remote, defaults):
    models = {m: MODELS[m] for m in remote["models"]}
    return probatio.Schema(
        {
            probatio.Required(
                "camera",
                **({"default": defaults["camera"]} if "camera" in defaults else {}),
            ): EntitySelector(EntitySelectorConfig(domain="camera")),
            probatio.Required(
                "model",
                default=defaults.get("model", "small" if "small" in models else "nano"),
            ): choices(models),
            probatio.Required(
                "baseline", default=defaults.get("baseline", "1")
            ): choices(["1", "2"]),
            probatio.Required("consent", default=False): bool,
            probatio.Required("preview", default=False): bool,
        }
    )


def evaluation_form(flow, remote, defaults, values, data=None):
    errors = {}
    if values is not None:
        approved = values.get("consent") is True
        identity = source_id(flow.hass, values["camera"]) if approved else None
        if approved and identity is None:
            errors["camera"] = "unregistered"
        elif not approved and values.get("preview"):
            errors["preview"] = "consent_required"
        else:
            options = {**values, "source_id": identity}
            if data is None:
                return flow.async_create_entry(data=options)
            return flow.async_create_entry(
                title="Camera evaluation", data=data, options=options
            )
    return flow.async_show_form(
        step_id="evaluation",
        data_schema=evaluation_settings(remote, values or defaults),
        errors=errors,
    )


class Options(config_entries.OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        remote = self.config_entry.data.get("worker")
        if remote and remote.get("evaluation"):
            return await self.async_step_evaluation(user_input)
        lab = self.hass.data.get(LAB)
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                settings(
                    lab, self.config_entry.options, self.config_entry.data.get("worker")
                )
            ),
        )

    async def async_step_evaluation(self, user_input=None):
        return evaluation_form(
            self,
            self.config_entry.data["worker"],
            self.config_entry.options,
            user_input,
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
        lab = self.hass.data.get(LAB)
        if user_input is not None:
            if user_input.pop("connect_worker", False) and lab is None:
                return await self.async_step_pair()
            return self.async_create_entry(
                title="Camera Intelligence", data={}, options=user_input
            )
        fields = settings(lab, {})
        if lab is None:
            fields[probatio.Optional("connect_worker", default=False)] = bool
        return self.async_show_form(step_id="user", data_schema=probatio.Schema(fields))

    async def async_step_pair(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                self.worker = await pair(
                    user_input["address"].strip(), user_input["invitation"].strip()
                )
            except (RuntimeError, ValueError):
                errors["base"] = "pair_failed"
            else:
                if self.worker.get("evaluation"):
                    return await self.async_step_evaluation()
                return await self.async_step_worker()
        return self.async_show_form(
            step_id="pair",
            errors=errors,
            data_schema=probatio.Schema(
                {
                    probatio.Required("address"): str,
                    probatio.Required("invitation"): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
        )

    async def async_step_evaluation(self, user_input=None):
        return evaluation_form(
            self, self.worker, {}, user_input, {"worker": self.worker}
        )

    async def async_step_worker(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                title="Camera Intelligence",
                data={"worker": self.worker},
                options=user_input,
            )
        return self.async_show_form(
            step_id="worker",
            data_schema=probatio.Schema(settings(None, {}, self.worker)),
        )
