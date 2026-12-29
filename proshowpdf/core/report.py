"""What a conversion has to tell the user besides success or failure."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PageReport:
    warnings: list[str] = field(default_factory=list)
    images_attached: int = 0
    images_failed: int = 0
    images_gallery: int = 0

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)
