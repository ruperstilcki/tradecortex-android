"""Exchange fee profiles (SPEC §7.1). Seeded in the migration, edited by the admin."""

from __future__ import annotations

from dataclasses import dataclass

from tradecortex.db import Database


@dataclass(frozen=True)
class ExchangeProfile:
    id: str
    name: str
    maker_fee: float
    taker_fee: float
    discount_name: str | None
    discount_rate: float
    quote: str
    enabled: bool

    def taker(self, use_discount: bool) -> float:
        """Effective taker fee; the discount (Binance: pay fees in BNB) applies only when chosen."""
        if use_discount and self.discount_name and self.discount_rate > 0:
            return self.taker_fee * (1 - self.discount_rate)
        return self.taker_fee

    def symbol(self, asset: str) -> str:
        return f"{asset}/{self.quote}"


def load_profiles(db: Database) -> dict[str, ExchangeProfile]:
    return {r["id"]: _profile(r) for r in db.all("select * from exchange_profiles order by rowid")}


def load_profile(db: Database, exchange_id: str) -> ExchangeProfile | None:
    row = db.one("select * from exchange_profiles where id = ?", (exchange_id,))
    return None if row is None else _profile(row)


def _profile(r) -> ExchangeProfile:
    return ExchangeProfile(
        id=r["id"],
        name=r["name"],
        maker_fee=r["maker_fee"],
        taker_fee=r["taker_fee"],
        discount_name=r["discount_name"],
        discount_rate=r["discount_rate"],
        quote=r["quote"],
        enabled=bool(r["enabled"]),
    )
