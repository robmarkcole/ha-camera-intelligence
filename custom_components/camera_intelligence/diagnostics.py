"""Only counters and durations. Never export configuration or camera content."""


async def async_get_config_entry_diagnostics(hass, entry):
    return entry.runtime_data.diagnostics()
