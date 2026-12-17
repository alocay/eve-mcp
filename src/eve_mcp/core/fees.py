"""Market fee calculation: sales tax and broker fee from skills and standings.

Formula constants live here, in one place. Source: EVE University wiki (Sales tax, Broker fee),
checked 2026-12. CCP changes these occasionally: re-verify after market-related expansions.
  sales tax  = SALES_TAX_BASE * (1 - ACCOUNTING_REDUCTION_PER_LEVEL * Accounting)
  broker fee = BROKER_BASE - BROKER_RELATIONS_PER_LEVEL * BrokerRelations
               - FACTION_STANDING_FACTOR * faction standing - CORP_STANDING_FACTOR * corp standing
Standings are the character's unmodified standings toward the station owner's corp and its faction.
"""

from __future__ import annotations

from dataclasses import dataclass

SALES_TAX_BASE = 0.075
ACCOUNTING_REDUCTION_PER_LEVEL = 0.11
BROKER_BASE = 0.03
BROKER_RELATIONS_PER_LEVEL = 0.003
FACTION_STANDING_FACTOR = 0.0003
CORP_STANDING_FACTOR = 0.0002

ACCOUNTING = 16622
BROKER_RELATIONS = 3446
ADVANCED_BROKER_RELATIONS = 16597

SKILLS_SCOPE = "esi-skills.read_skills.v1"
STANDINGS_SCOPE = "esi-characters.read_standings.v1"


@dataclass
class Fees:
    sales_tax: float
    broker_fee: float
    relist_note: str


def sales_tax(accounting: int) -> float:
    return SALES_TAX_BASE * (1 - ACCOUNTING_REDUCTION_PER_LEVEL * accounting)


def npc_broker_fee(broker_relations: int, faction_standing: float, corp_standing: float) -> float:
    fee = (
        BROKER_BASE
        - BROKER_RELATIONS_PER_LEVEL * broker_relations
        - FACTION_STANDING_FACTOR * faction_standing
        - CORP_STANDING_FACTOR * corp_standing
    )
    return max(fee, 0.0)


def compute_fees(skills: dict[int, int], faction_standing: float, corp_standing: float) -> Fees:
    abr = skills.get(ADVANCED_BROKER_RELATIONS, 0)
    note = (
        f"Advanced Broker Relations {abr} reduces the fee charged when you modify (relist) orders."
        if abr
        else "Advanced Broker Relations (untrained) would reduce order-modification (relist) fees."
    )
    return Fees(
        sales_tax(skills.get(ACCOUNTING, 0)),
        npc_broker_fee(skills.get(BROKER_RELATIONS, 0), faction_standing, corp_standing),
        note,
    )
