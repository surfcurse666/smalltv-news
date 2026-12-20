"""Биржевой тамагочи (Бык / Медведь): состояние, пассивный XP и эволюция по уровням."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import threading
import time

from paths import app_dir

PET_STATE_FILE = app_dir() / "pet_state.json"


@dataclass
class PetState:
    name: str = "МОЭКСИК"
    hunger: float = 78.0      # 0..100 (100 = сыт)
    happy: float = 76.0       # 0..100
    energy: float = 84.0      # 0..100
    xp: int = 0
    passive_xp_acc: float = 0.0
    level: int = 1
    sleeping: bool = False
    last_action: str = "idle"       # idle | feed | play | pet | sleep | wake
    last_action_until: float = 0.0
    last_tick: float = 0.0


MOOD_LABELS = {
    "bullish": "БЫЧЬЕ НАСТРОЕНИЕ",
    "bearish": "МЕДВЕЖЬЯ ГРУСТЬ",
    "neutral": "СПОКОЙНЫЙ ТРЕЙД",
    "hungry": "ХОЧЕТСЯ ПЕРЕКУСИТЬ",
    "sleep": "СПИТ ПОСЛЕ ТОРГОВ",
    "feed": "ВКУСНЫЙ КОФЕ И РОЛЛ",
    "play": "ИГРАЕТ СО СВЕЧАМИ",
    "pet": "МУРЧИТ ОТ РАДОСТИ",
}


def unlocked_accessories(level: int) -> list[str]:
    """Открытые аксессуары эволюции по уровню."""
    acc: list[str] = []
    if level >= 2:
        acc.append("glasses")   # Очки трейдера
    if level >= 3:
        acc.append("chain")     # Золотая цепь
    if level >= 5:
        acc.append("crown")     # Корона
    return acc


class MarketPet:
    def __init__(self, path: Path = PET_STATE_FILE, default_name: str = "МОЭКСИК") -> None:
        self.path = path
        self._lock = threading.Lock()
        self.state = PetState(name=default_name, last_tick=time.time())
        self.load()

    def load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for field_name in self.state.__dataclass_fields__:
                        if field_name in raw:
                            setattr(self.state, field_name, raw[field_name])
            except (OSError, json.JSONDecodeError):
                pass

    def _save_unlocked(self) -> None:
        try:
            self.path.write_text(
                json.dumps(asdict(self.state), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _clamp(self) -> None:
        self.state.hunger = max(0.0, min(100.0, self.state.hunger))
        self.state.happy = max(0.0, min(100.0, self.state.happy))
        self.state.energy = max(0.0, min(100.0, self.state.energy))

    def _gain_xp(self, amount: int) -> None:
        if amount <= 0:
            return
        self.state.xp += amount
        while self.state.xp >= self.state.level * 100:
            self.state.xp -= self.state.level * 100
            self.state.level += 1

    def _tick_unlocked(self, now: float) -> None:
        if self.state.last_tick <= 0:
            self.state.last_tick = now
            return
        elapsed_hours = max(0.0, min(24.0, (now - self.state.last_tick) / 3600.0))
        if elapsed_hours < 0.004:
            return
        self.state.last_tick = now

        if self.state.sleeping:
            self.state.energy += elapsed_hours * 22.0
            self.state.hunger -= elapsed_hours * 2.5
            # Во сне тоже капает небольшой пассивный опыт
            self.state.passive_xp_acc += elapsed_hours * 8.0
        else:
            self.state.hunger -= elapsed_hours * 5.0
            self.state.happy -= elapsed_hours * 3.2
            self.state.energy -= elapsed_hours * 3.8
            # Пассивный XP за активные торговые часы (+24 XP/ч)
            self.state.passive_xp_acc += elapsed_hours * 24.0

        whole_xp = int(self.state.passive_xp_acc)
        if whole_xp >= 1:
            self.state.passive_xp_acc -= whole_xp
            self._gain_xp(whole_xp)

        if self.state.last_action != "idle" and now >= self.state.last_action_until:
            self.state.last_action = "idle"

        self._clamp()

    def apply_action(self, action: str) -> dict:
        now = time.time()
        with self._lock:
            self._tick_unlocked(now)
            if action == "feed":
                self.state.sleeping = False
                self.state.hunger += 28.0
                self.state.happy += 8.0
                self._gain_xp(15)
                self.state.last_action = "feed"
                self.state.last_action_until = now + 90
            elif action == "play":
                self.state.sleeping = False
                self.state.happy += 24.0
                self.state.energy -= 12.0
                self.state.hunger -= 6.0
                self._gain_xp(25)
                self.state.last_action = "play"
                self.state.last_action_until = now + 90
            elif action == "pet":
                self.state.sleeping = False
                self.state.happy += 14.0
                self.state.energy += 4.0
                self._gain_xp(10)
                self.state.last_action = "pet"
                self.state.last_action_until = now + 90
            elif action == "sleep":
                self.state.sleeping = not self.state.sleeping
                self.state.last_action = "sleep" if self.state.sleeping else "wake"
                self.state.last_action_until = now + 45
            self._clamp()
            self._save_unlocked()
            return self._snapshot_unlocked(now, 0.0)

    def resolve_mood(self, state: PetState, moex_change_pct: float | None, now: float) -> str:
        if state.last_action in ("feed", "play", "pet") and now < state.last_action_until:
            return state.last_action
        if state.sleeping:
            return "sleep"
        if state.hunger < 28:
            return "hungry"
        if moex_change_pct is not None:
            if moex_change_pct >= 0.4:
                return "bullish"
            if moex_change_pct <= -0.4:
                return "bearish"
        return "neutral"

    def _snapshot_unlocked(self, now: float, moex_change_pct: float | None) -> dict:
        mood = self.resolve_mood(self.state, moex_change_pct, now)
        return {
            "name": self.state.name,
            "hunger": int(round(self.state.hunger)),
            "happy": int(round(self.state.happy)),
            "energy": int(round(self.state.energy)),
            "xp": int(self.state.xp),
            "xp_next": int(self.state.level * 100),
            "level": int(self.state.level),
            "accessories": unlocked_accessories(int(self.state.level)),
            "sleeping": bool(self.state.sleeping),
            "mood": mood,
            "mood_label": MOOD_LABELS.get(mood, ""),
        }

    def snapshot(self, moex_change_pct: float | None = None, name: str | None = None) -> dict:
        now = time.time()
        with self._lock:
            if name and name != self.state.name:
                self.state.name = name
            self._tick_unlocked(now)
            self._save_unlocked()
            return self._snapshot_unlocked(now, moex_change_pct)
