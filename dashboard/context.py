"""What the sidebar chose, passed to every page."""
from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class Context:
    dataset: str
    end: str  # window end, ISO
    min_severity: float
    overlay: bool  # show synthetic ground truth
    show_held: bool  # list alerts the worklist holds back
    dataset_info: Dict[str, Any]
    cell: Optional[str] = None
    run: Optional[str] = None
