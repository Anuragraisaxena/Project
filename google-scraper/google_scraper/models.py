from dataclasses import asdict, dataclass
from typing import Any, Dict


@dataclass
class SearchResult:
    position: int
    title: str
    url: str
    snippet: str = ""
    displayed_url: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
