"""Layer 2: the built-in domain packs and their synthetic sample files.

Packs are plain JSON in app/packs/ so they can be reviewed, exported and imported like any
rule set. They are validated with the same models as user-defined rules.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .rules import RuleSet

PACKS_DIR = Path(__file__).with_name("packs")
SAMPLES_DIR = PACKS_DIR / "samples"
PACK_IDS = ("supplier", "patient", "finance", "product")


@lru_cache
def load_packs() -> dict[str, RuleSet]:
    """Read and validate every pack once; a broken pack file stops the app at startup, not mid-check."""
    return {pack_id: RuleSet.model_validate(json.loads((PACKS_DIR / f"{pack_id}.json").read_text(encoding="utf-8")))
            for pack_id in PACK_IDS}


def sample_path(pack_id: str) -> Path:
    """The synthetic sample that shows what the pack finds."""
    if pack_id not in PACK_IDS:
        raise KeyError(pack_id)
    return SAMPLES_DIR / f"{pack_id}.csv"
