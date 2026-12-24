"""Simulated org-level GitHub App identities (v1.0 Section 4.3 & 5.2)."""
from __future__ import annotations

TEST_AUTHOR_BOT = "factory-test-author[bot]"
BUILDER_BOT = "factory-builder[bot]"
DEPLOYER_BOT = "factory-deployer[bot]"
REVIEWER_BOT = "factory-reviewer[bot]"
L2_UPGRADE_BOT = "l2-upgrade[bot]"

WRITE_BOTS = {TEST_AUTHOR_BOT, BUILDER_BOT, DEPLOYER_BOT, L2_UPGRADE_BOT}
READ_ONLY_BOTS = {REVIEWER_BOT}
ALL_BOTS = WRITE_BOTS | READ_ONLY_BOTS


def is_bot(actor: str) -> bool:
    return actor.endswith("[bot]") or actor in ALL_BOTS
