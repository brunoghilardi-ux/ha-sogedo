"""Capteurs SOGEDO."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import SogedoConfigEntry
from .const import CONF_ADDRESS, DOMAIN
from .coordinator import SogedoCoordinator, SogedoData


def _last_day_liters(data: SogedoData) -> float | None:
    return round(data.days[-1].consumption * 1000) if data.days else None


def _avg7_liters(data: SogedoData) -> float | None:
    last = data.days[-7:]
    return round(sum(d.consumption for d in last) * 1000 / len(last)) if last else None


def _month_m3(data: SogedoData) -> float | None:
    if not data.days:
        return None
    ref = data.days[-1].day
    return round(
        sum(d.consumption for d in data.days if (d.day.year, d.day.month) == (ref.year, ref.month)),
        3,
    )


def _last_reading(data: SogedoData) -> datetime | None:
    return dt_util.start_of_local_day(data.latest_index_date) if data.latest_index_date else None


def _last_day_attrs(data: SogedoData) -> dict[str, Any]:
    return {"date": data.days[-1].day.isoformat()} if data.days else {}


def _month_attrs(data: SogedoData) -> dict[str, Any]:
    if not data.days:
        return {}
    ref: date = data.days[-1].day
    return {"mois": f"{ref.year}-{ref.month:02d}", "jusqu_au": ref.isoformat()}


@dataclass(frozen=True, kw_only=True)
class SogedoSensorDescription(SensorEntityDescription):
    """Description d'un capteur SOGEDO."""

    value_fn: Callable[[SogedoData], Any]
    attrs_fn: Callable[[SogedoData], dict[str, Any]] | None = None
    object_id: str


SENSORS: tuple[SogedoSensorDescription, ...] = (
    SogedoSensorDescription(
        key="index",
        object_id="sogedo_eau_index",
        name="Index compteur",
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=3,
        value_fn=lambda d: d.latest_index,
    ),
    SogedoSensorDescription(
        key="last_day",
        object_id="sogedo_eau_dernier_jour",
        name="Consommation dernier jour",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=0,
        value_fn=_last_day_liters,
        attrs_fn=_last_day_attrs,
    ),
    SogedoSensorDescription(
        key="avg7",
        object_id="sogedo_eau_moyenne_7j",
        name="Moyenne 7 jours",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=0,
        value_fn=_avg7_liters,
    ),
    SogedoSensorDescription(
        key="month",
        object_id="sogedo_eau_mois",
        name="Consommation du mois",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=2,
        value_fn=_month_m3,
        attrs_fn=_month_attrs,
    ),
    SogedoSensorDescription(
        key="last_reading",
        object_id="sogedo_eau_dernier_releve",
        name="Dernier relevé",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_last_reading,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SogedoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Crée les capteurs d'un contrat."""
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    entities = []
    for desc in SENSORS:
        unique_id = f"{coordinator.subscription_id}_{desc.key}"
        wanted = f"sensor.{desc.object_id}"
        owner = registry.async_get(wanted)
        # Identifiant fixe pour le premier contrat ; un second contrat garde l'identifiant auto.
        fixed = wanted if owner is None or owner.unique_id == unique_id else None
        entities.append(SogedoSensor(coordinator, entry, desc, fixed))
    async_add_entities(entities)


class SogedoSensor(CoordinatorEntity[SogedoCoordinator], SensorEntity):
    """Capteur de consommation d'eau."""

    _attr_has_entity_name = True
    entity_description: SogedoSensorDescription

    def __init__(
        self,
        coordinator: SogedoCoordinator,
        entry: SogedoConfigEntry,
        description: SogedoSensorDescription,
        fixed_entity_id: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.subscription_id}_{description.key}"
        # Identifiants d'entité stables (sensor.sogedo_eau_*), pratiques pour les tableaux de bord.
        if fixed_entity_id:
            self.entity_id = fixed_entity_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.subscription_id)},
            name=f"Compteur d'eau {coordinator.serial}",
            manufacturer="SOGEDO",
            model="Compteur télérelevé",
            serial_number=coordinator.serial,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://mon-compte.sogedo.fr/ma-consommation",
        )
        self._address = entry.data.get(CONF_ADDRESS)

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attrs = (
            self.entity_description.attrs_fn(self.coordinator.data)
            if self.entity_description.attrs_fn
            else {}
        )
        if self.entity_description.key == "index":
            attrs["statistique_energie"] = self.coordinator.statistic_id
            if self._address:
                attrs["adresse"] = self._address
        return attrs or None
