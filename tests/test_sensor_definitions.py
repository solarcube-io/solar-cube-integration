"""Raw InfluxDB value scaling shared by the sensor platform."""
from __future__ import annotations

from custom_components.solar_cube.sensor_definitions import DIVISIONS, scale_value


class TestScaling:
    def test_divisions_come_from_the_sensor_definitions(self) -> None:
        assert DIVISIONS["grid_voltage_l1"] == 1000.0
        assert "pv_active_power" not in DIVISIONS

    def test_scaled_value_matches_the_sensor_platform(self) -> None:
        assert scale_value("grid_voltage_l1", 230_500) == 230.5
        assert scale_value("pv_active_power", 4200) == 4200
