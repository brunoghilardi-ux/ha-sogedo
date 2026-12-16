"""Intégration SOGEDO : consommation d'eau télérelevée."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SogedoClient
from .coordinator import SogedoCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]

type SogedoConfigEntry = ConfigEntry[SogedoCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: SogedoConfigEntry) -> bool:
    """Configure un contrat SOGEDO."""
    client = SogedoClient(
        async_get_clientsession(hass), entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD]
    )
    coordinator = SogedoCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SogedoConfigEntry) -> bool:
    """Décharge un contrat SOGEDO."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
