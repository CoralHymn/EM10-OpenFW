"""确定性相机场景和按键事件。"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from .errors import DeviceFault

KEY_SHUTTER = 1
KEY_PLAYBACK = 2
KEY_OK = 3
KEY_POWER = 4

KEY_NAMES = {
    KEY_SHUTTER: "shutter",
    KEY_PLAYBACK: "playback",
    KEY_OK: "ok",
    KEY_POWER: "power",
}


class ScenarioError(ValueError):
    """场景配置非法。"""


@dataclass(frozen=True)
class KeyEvent:
    cycle: int
    code: int
    pressed: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.cycle, int) or isinstance(self.cycle, bool) or self.cycle < 0:
            raise ScenarioError("按键 cycle 必须是非负整数")
        if not isinstance(self.code, int) or isinstance(self.code, bool) or self.code not in KEY_NAMES:
            raise ScenarioError(f"不支持的按键码 {self.code}")
        if not isinstance(self.pressed, bool):
            raise ScenarioError("pressed 必须是布尔值")


@dataclass(frozen=True)
class CameraScenario:
    name: str = "camera-demo"
    events: tuple[KeyEvent, ...] = ()
    exposure: int = 50
    focus: int = 50
    scene: int = 1
    frame_interval: int = 25_000
    focus_cycles: int = 5_000
    capture_cycles: int = 10_000

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ScenarioError("场景名称不能为空")
        if not isinstance(self.events, tuple) or any(not isinstance(event, KeyEvent) for event in self.events):
            raise ScenarioError("events 必须是 KeyEvent 元组")
        if tuple(sorted(self.events, key=lambda event: event.cycle)) != self.events:
            raise ScenarioError("按键事件必须按 cycle 升序排列")
        self._validate_range("exposure", self.exposure, 0, 100)
        self._validate_range("focus", self.focus, 0, 100)
        self._validate_range("scene", self.scene, 1, 3)
        self._validate_range("frame_interval", self.frame_interval, 1_000, 1_000_000)
        self._validate_range("focus_cycles", self.focus_cycles, 1, 1_000_000)
        self._validate_range("capture_cycles", self.capture_cycles, 1, 1_000_000)

    @staticmethod
    def _validate_range(name: str, value: int, minimum: int, maximum: int) -> None:
        if not isinstance(value, int) or isinstance(value, bool) or not minimum <= value <= maximum:
            raise ScenarioError(f"{name} 必须在 {minimum} 到 {maximum} 之间")

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "exposure": self.exposure,
            "focus": self.focus,
            "scene": self.scene,
            "frame_interval": self.frame_interval,
            "focus_cycles": self.focus_cycles,
            "capture_cycles": self.capture_cycles,
            "events": [
                {
                    "cycle": event.cycle,
                    "code": event.code,
                    "key": KEY_NAMES[event.code],
                    "pressed": event.pressed,
                }
                for event in self.events
            ],
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> CameraScenario:
        if not isinstance(payload, dict):
            raise ScenarioError("场景必须是 JSON 对象")
        allowed = {
            "name",
            "events",
            "exposure",
            "focus",
            "scene",
            "frame_interval",
            "focus_cycles",
            "capture_cycles",
        }
        unknown = set(payload) - allowed
        if unknown:
            raise ScenarioError(f"场景包含未知字段：{', '.join(sorted(unknown))}")
        raw_events = payload.get("events", [])
        if not isinstance(raw_events, list):
            raise ScenarioError("events 必须是数组")
        events: list[KeyEvent] = []
        for item in raw_events:
            if not isinstance(item, dict):
                raise ScenarioError("按键事件必须是对象")
            event_unknown = set(item) - {"cycle", "code", "key", "pressed"}
            if event_unknown:
                raise ScenarioError(f"按键事件包含未知字段：{', '.join(sorted(event_unknown))}")
            code = item.get("code", item.get("key"))
            if isinstance(code, str):
                reverse = {name: value for value, name in KEY_NAMES.items()}
                if code not in reverse:
                    raise ScenarioError(f"不支持的按键名称 {code}")
                code = reverse[code]
            events.append(
                KeyEvent(
                    cycle=item.get("cycle"),
                    code=code,
                    pressed=item.get("pressed", True),
                )
            )
        try:
            return cls(
                name=payload.get("name", "camera-demo"),
                events=tuple(events),
                exposure=payload.get("exposure", 50),
                focus=payload.get("focus", 50),
                scene=payload.get("scene", 1),
                frame_interval=payload.get("frame_interval", 25_000),
                focus_cycles=payload.get("focus_cycles", 5_000),
                capture_cycles=payload.get("capture_cycles", 10_000),
            )
        except TypeError as error:
            raise ScenarioError(f"场景字段类型错误：{error}") from error

    @classmethod
    def load(cls, path: Path) -> CameraScenario:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise ScenarioError(f"无法读取场景：{error}") from error
        except json.JSONDecodeError as error:
            raise ScenarioError(f"场景 JSON 无效：{error}") from error
        return cls.from_dict(payload)


def default_scenario() -> CameraScenario:
    return CameraScenario(
        name="camera-demo",
        events=(
            KeyEvent(700_000, KEY_SHUTTER),
            KeyEvent(1_000_000, KEY_PLAYBACK),
            KeyEvent(1_300_000, KEY_SHUTTER),
            KeyEvent(1_600_000, KEY_POWER),
        ),
        frame_interval=50_000,
        focus_cycles=60_000,
        capture_cycles=120_000,
    )


def key_name(code: int) -> str:
    try:
        return KEY_NAMES[code]
    except KeyError as error:
        raise DeviceFault(f"未知按键码 {code}") from error
