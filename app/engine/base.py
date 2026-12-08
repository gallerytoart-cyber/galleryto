from abc import ABC, abstractmethod
from pathlib import Path

class Engine(ABC):
    @abstractmethod
    def run(self, directory: Path, options: dict) -> dict:
        """Write result.jpg; return non-secret measurement metadata."""
