"""Coordinateur : relevés télérelevés SOGEDO + statistiques pour le tableau Énergie."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SogedoApiError, SogedoAuthError, SogedoClient
from .const import (
    CONF_SERIAL,
    CONF_SUBSCRIPTION_ID,
    DAILY_WINDOW_DAYS,
    DOMAIN,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class DayReading:
    """Un jour complet : index au début du jour et consommation du jour."""

    day: date
    index: float
    consumption: float  # m³


@dataclass
class SogedoData:
    """Données exposées aux capteurs."""

    days: list[DayReading] = field(default_factory=list)
    latest_index: float | None = None
    latest_index_date: date | None = None


def _parse(records: list[dict[str, Any]]) -> tuple[list[DayReading], float | None, date | None]:
    """Garde les jours complets (le jour suivant est connu) et le dernier index."""
    by_day: dict[date, dict[str, Any]] = {}
    for rec in records:
        if not isinstance(rec, dict) or rec.get("isIndexValueAvailable") is False:
            continue
        if rec.get("indexValue") is None or not rec.get("indexDate"):
            continue
        try:
            by_day[date.fromisoformat(str(rec["indexDate"])[:10])] = rec
        except ValueError:
            continue
    if not by_day:
        return [], None, None
    last_day = max(by_day)
    days = [
        DayReading(d, float(rec["indexValue"]), float(rec.get("consumptionValue") or 0))
        for d, rec in sorted(by_day.items())
        if d + timedelta(days=1) in by_day  # consommation du jour d = index(d+1) - index(d)
    ]
    return days, float(by_day[last_day]["indexValue"]), last_day


class SogedoCoordinator(DataUpdateCoordinator[SogedoData]):
    """Récupère les relevés quotidiens toutes les 6 heures."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: SogedoClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.data[CONF_SERIAL]}",
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.subscription_id: str = entry.data[CONF_SUBSCRIPTION_ID]
        self.serial: str = entry.data[CONF_SERIAL]
        self.statistic_id = f"{DOMAIN}:eau_{self.subscription_id.replace('-', '')[:12].lower()}"

    async def _async_update_data(self) -> SogedoData:
        today = dt_util.now().date()
        try:
            raw = await self.client.async_get_daily(
                self.subscription_id, today - timedelta(days=DAILY_WINDOW_DAYS), today
            )
            days, latest_index, latest_date = _parse(raw)
            await self._async_import_statistics(days)
        except SogedoAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except (SogedoApiError, aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"SOGEDO indisponible : {err}") from err
        return SogedoData(days=days, latest_index=latest_index, latest_index_date=latest_date)

    async def _async_import_statistics(self, recent: list[DayReading]) -> None:
        """Ajoute chaque jour complet à sa vraie date dans les statistiques."""
        last = await get_instance(self.hass).async_add_executor_job(
            get_last_statistics, self.hass, 1, self.statistic_id, True, {"sum"}
        )
        last_start: datetime | None = None
        running_sum = 0.0
        days = recent
        if last.get(self.statistic_id):
            row = last[self.statistic_id][0]
            start = row["start"]
            last_start = (
                dt_util.utc_from_timestamp(start) if isinstance(start, (int, float)) else start
            )
            running_sum = float(row.get("sum") or 0)
        else:
            # Premier passage : tout l'historique disponible depuis l'ouverture du contrat.
            try:
                days, _, _ = _parse(await self.client.async_get_all_meter(self.subscription_id))
            except SogedoApiError as err:
                _LOGGER.warning("Historique complet indisponible (%s), 45 derniers jours seulement", err)

        stats: list[StatisticData] = []
        for reading in days:
            start = dt_util.start_of_local_day(reading.day)
            if last_start is not None and start <= last_start:
                continue
            running_sum = round(running_sum + reading.consumption, 3)
            stats.append(
                StatisticData(
                    start=start,
                    state=round(reading.index + reading.consumption, 3),
                    sum=running_sum,
                )
            )
        if not stats:
            return
        async_add_external_statistics(self.hass, self._metadata(), stats)
        _LOGGER.debug("SOGEDO : %d jour(s) ajouté(s) à %s", len(stats), self.statistic_id)

    def _metadata(self) -> StatisticMetaData:
        meta: dict[str, Any] = {
            "source": DOMAIN,
            "statistic_id": self.statistic_id,
            "name": f"Eau SOGEDO (compteur {self.serial})",
            "unit_of_measurement": UnitOfVolume.CUBIC_METERS,
            "has_sum": True,
        }
        try:  # HA 2025.4+
            from homeassistant.components.recorder.models import StatisticMeanType

            meta["mean_type"] = StatisticMeanType.NONE
        except ImportError:
            meta["has_mean"] = False
        if "unit_class" in getattr(StatisticMetaData, "__annotations__", {}):
            from homeassistant.util.unit_conversion import VolumeConverter

            meta["unit_class"] = VolumeConverter.UNIT_CLASS
        return meta  # type: ignore[return-value]
