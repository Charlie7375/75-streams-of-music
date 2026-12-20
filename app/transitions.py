"""곡 넘김 기록 — 곡이 넘어갈 때 재생 엔진이 어떻게 이었는지 남긴다.

재생 담당(app/player.py)이 지금 곡이 바뀔 때마다 record() 를 부른다. 판정은 엔진 상태로 한다(밖에서 엿보지 않는다).
- gapless: 앞 곡이 끝까지 나오고, 엔진이 같은 고리 버퍼에서 다음 곡으로 이었다(같은 레이트, 틈 없음)
- rate: 앞 곡이 끝까지 나오고, 레이트가 달라 엔진이 장치 레이트를 바꾼 뒤 이었다(그동안 소리가 멈춘다 — 엔진의 last_rate_switch_ms)
- skip: 사람이 다음·이전·곡 고르기로 넘겼다
- reload: 엔진에 대기열을 새로 넣고 다시 틀었다(미리 넣어 둔 다음 곡이 대기열 손질로 달라졌거나, 다음 곡을 제때 넣지 못했을 때 —
  엔진이 장치를 놓았다가 다시 잡으므로 짧게 끊긴다)
언더런은 앞 곡이 나오는 동안 엔진이 센 언더런(고리 버퍼가 비어 무음을 낸 횟수)이 몇 번 늘었는지다.
기록은 data/transitions.jsonl 에 한 줄씩 쌓인다.
"""
from __future__ import annotations

import json
import logging
import threading
from collections import deque
from pathlib import Path

log = logging.getLogger("1975.transitions")

KINDS = ("gapless", "rate", "skip", "reload")


def fmt_label(f: dict | None) -> str:
    """«44.1k 16bit FLAC». 모르는 값은 빼고 적는다."""
    if not f:
        return "?"
    rate = f.get("rate")
    parts = [f"{rate / 1000:g}k" if rate else "", f"{f['bits']}bit" if f.get("bits") else "", f.get("codec") or ""]
    return " ".join(p for p in parts if p) or "?"


class TransitionLog:
    def __init__(self, path: Path, keep: int = 300):
        self.path = path
        self.items: deque[dict] = deque(maxlen=keep)
        self.lock = threading.Lock()
        self._load()

    def record(self, rec: dict) -> None:
        with self.lock:
            self.items.append(rec)
        try:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("넘김 기록을 쓰지 못함")
        if rec.get("kind") == "rate":
            log.info("레이트를 바꾸며 넘김(%s ms): %s → %s (%s → %s)", rec.get("rate_switch_ms"), rec.get("from"), rec.get("to"),
                     fmt_label(rec.get("from_fmt")), fmt_label(rec.get("to_fmt")))
        elif rec.get("kind") == "reload":
            log.info("대기열을 다시 넣고 넘김: %s → %s (%s)", rec.get("from"), rec.get("to"), rec.get("why") or "")

    def recent(self, n: int = 30) -> list[dict]:
        with self.lock:
            return list(self.items)[-n:][::-1]

    def summary(self, n: int = 20) -> dict:
        """사람이 넘기지 않은 최근 n번 넘김 가운데 틈 없이 이은 것·레이트를 바꾼 것·다시 넣은 것이 몇 번인가."""
        with self.lock:
            done = [x for x in self.items if x.get("kind") != "skip"][-n:]
        rate = [x for x in done if x.get("kind") == "rate"]
        ms = [x["rate_switch_ms"] for x in rate if isinstance(x.get("rate_switch_ms"), (int, float))]
        return {"counted": len(done), "gapless": sum(1 for x in done if x.get("kind") == "gapless"),
                "rate": len(rate), "reload": sum(1 for x in done if x.get("kind") == "reload"),
                "longest_rate_switch_ms": max(ms) if ms else None,
                "underruns": sum(int(x.get("underruns") or 0) for x in done)}

    def _load(self) -> None:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-self.items.maxlen:]
        except OSError:
            return
        for line in lines:
            try:
                self.items.append(json.loads(line))
            except ValueError:
                pass
