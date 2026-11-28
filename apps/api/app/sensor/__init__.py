"""Sensor sources. See docs/decisions/0005-sensor-signal-limits.md."""

from app.sensor.array_source import ArraySource, MockSource, ReplaySource
from app.sensor.config import ConfigError, SensorConfig
from app.sensor.mpu6050 import I2CBus, I2CFifoSource
from app.sensor.source import SampleBlock, SampleSource
from app.sensor.timing import SessionClock

__all__ = [
    "ArraySource",
    "ConfigError",
    "I2CBus",
    "I2CFifoSource",
    "MockSource",
    "ReplaySource",
    "SampleBlock",
    "SampleSource",
    "SensorConfig",
    "SessionClock",
]
