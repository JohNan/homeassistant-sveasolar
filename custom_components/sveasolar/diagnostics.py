"""Diagnostics support for Svea Solar."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import SveaSolarConfigEntry

TO_REDACT = {
    "password",
    "title",
    "username",
    "email",
    "access_token",
    "refresh_token",
    "id_token",
    "device_id",
    "personal_number",
    "personalNumber",
    "street_address",
    "streetAddress",
    "postal_code",
    "postalCode",
    "latitude",
    "longitude",
    "facility_id",
    "facilityId",
    "grid_site_id_consumption",
    "gridSiteIdConsumption",
    "referral_url",
    "ambassador_url",
    "url",
    "phone_number",
    "phoneNumber",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SveaSolarConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a Svea Solar config entry."""
    runtime_data = entry.runtime_data
    payload: dict[str, Any] = {
        "entry": {
            "entry_id": entry.entry_id,
            "version": entry.version,
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "fast_data": asdict(runtime_data.fast_coordinator.data),
        "slow_data": asdict(runtime_data.slow_coordinator.data),
    }
    return async_redact_data(payload, TO_REDACT)
