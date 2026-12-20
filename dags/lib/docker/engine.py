from collections import deque
from logging import Logger
from typing import Any, Dict, Iterable, Optional


class DockerStreamError(RuntimeError):
    """Docker build/push 스트림에서 오류가 발생했을 때 송출합니다."""


class DockerLogger:
    def __init__(self, log: Logger, dedup_window: int = 5, raise_on_error: bool = True):
        self.log = log
        self.raise_on_error = raise_on_error
        self._recent_messages: deque[str] = deque(maxlen=dedup_window)

    @staticmethod
    def _extract_error(message_dict: Dict[str, Any]) -> Optional[str]:
        detail = message_dict.get("errorDetail")
        if isinstance(detail, dict) and detail.get("message"):
            return str(detail["message"]).strip()
        err = message_dict.get("error")
        if err:
            return str(err).strip()
        return None

    def consume(self, stream: Iterable[Any], *, stage: str = "docker") -> None:
        self._recent_messages.clear()

        for event in stream:
            if not isinstance(event, dict):
                continue

            error_message = self._extract_error(event)
            if error_message:
                self.log.error("[%s] %s", stage, error_message)
                if self.raise_on_error:
                    raise DockerStreamError(f"{stage} failed: {error_message}")
                continue

            if "stream" in event:
                line = str(event["stream"]).rstrip()
                if not line:
                    continue
                if line in self._recent_messages:
                    continue
                self._recent_messages.append(line)
                self.log.info("[%s] %s", stage, line)
                continue

            status = str(event.get("status", "")).strip()
            progress = str(event.get("progress", "")).strip()
            aux_id = event.get("aux", {}).get("ID") if isinstance(event.get("aux"), dict) else None

            parts = [p for p in (status, progress, f"id={aux_id}" if aux_id else "") if p]
            if not parts:
                continue

            summary = " | ".join(parts)
            if summary in self._recent_messages:
                continue
            self._recent_messages.append(summary)
            self.log.info("[%s] %s", stage, summary)