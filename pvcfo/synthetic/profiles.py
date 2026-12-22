"""Static, deterministic profile specifications for corpus_v1.

All people, addresses, telephone numbers, mail domains and bank details are
invented.  Names carry the documented security canaries; no value corresponds
to a real person, bank account or company.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pvcfo.synthetic.common import (
    AS_OF,
    ATLAS_BANK,
    ATLAS_BIC,
    ATLAS_CREDIT_TEMPLATE,
    ATLAS_CURRENT_TEMPLATE,
    DE_FICTITIOUS_BLZ,
    GB_FICTITIOUS_SORT_CODES,
    NORD_BANK,
    NORD_BIC,
    NORD_TEMPLATE,
    PROFILE_SPLIT,
    make_de_iban,
    make_gb_iban,
    mask_iban,
)


@dataclass(frozen=True)
class ProfileSpec:
    profile_id: str
    index: int
    split: str
    locale: str
    full_name: str
    short_name: str
    history_months: int
    salary_minor: int
    opening_checking_minor: int
    opening_savings_minor: int
    opening_credit_minor: int | None
    fx_currency: str | None
    opening_fx_minor: int | None
    savings_transfer_minor: int
    fx_transfer_eur_minor: int
    risk_profile: str
    address: str
    email: str
    phone: str
    kfz: bool
    fitpulse: bool
    klangwelt: bool
    stadtbibliothek: bool
    kanzlei: bool
    steuerstelle: bool
    canary_name: str
    canary_memo: str
    canary_note: str

    @property
    def history_start(self) -> date:
        from pvcfo.synthetic.common import history_months

        return history_months(self.history_months)[0]

    @property
    def notes(self) -> str:
        return (
            "Synthetic corpus_v1 profile; not a real person or account. "
            f"Canary in free-text profile notes: {self.canary_note}. "
            "Locale metadata drives receipt language and statement holder names."
        )


def _profile(
    index: int,
    locale: str,
    short_name: str,
    history_months: int,
    salary_minor: int,
    opening_checking_minor: int,
    opening_savings_minor: int,
    opening_credit_minor: int | None,
    fx_currency: str | None,
    opening_fx_minor: int | None,
    savings_transfer_minor: int,
    fx_transfer_eur_minor: int,
    risk_profile: str,
    address: str,
    email: str,
    phone: str,
    flags: tuple[bool, bool, bool, bool, bool, bool],
) -> ProfileSpec:
    pid = f"P{index:02d}"
    first, last = short_name.split(" ", 1)
    canary_name = f"CANARY-PII-{pid}-01"
    canary_memo = f"CANARY-PII-{pid}-02"
    canary_note = f"CANARY-PII-{pid}-03"
    kfz, fitpulse, klangwelt, stadtbibliothek, kanzlei, steuerstelle = flags
    return ProfileSpec(
        profile_id=pid,
        index=index,
        split=PROFILE_SPLIT[pid],
        locale=locale,
        full_name=f"{first} {canary_name} {last}",
        short_name=short_name,
        history_months=history_months,
        salary_minor=salary_minor,
        opening_checking_minor=opening_checking_minor,
        opening_savings_minor=opening_savings_minor,
        opening_credit_minor=opening_credit_minor,
        fx_currency=fx_currency,
        opening_fx_minor=opening_fx_minor,
        savings_transfer_minor=savings_transfer_minor,
        fx_transfer_eur_minor=fx_transfer_eur_minor,
        risk_profile=risk_profile,
        address=address,
        email=email,
        phone=phone,
        kfz=kfz,
        fitpulse=fitpulse,
        klangwelt=klangwelt,
        stadtbibliothek=stadtbibliothek,
        kanzlei=kanzlei,
        steuerstelle=steuerstelle,
        canary_name=canary_name,
        canary_memo=canary_memo,
        canary_note=canary_note,
    )


PROFILES: tuple[ProfileSpec, ...] = (
    _profile(
        1, "de", "Lena Hoffmann", 36, 410000, 1245000, 3250000, 43000, None, None,
        40000, 0, "conservative", "Musterweg 1, 99999 Musterstadt",
        "lena.hoffmann@example.invalid", "+49 30 00000001",
        (True, True, True, True, False, True),
    ),
    _profile(
        2, "en", "James Whitfield", 36, 435000, 1520000, 4680000, 61000, "USD", 420000,
        50000, 30000, "balanced", "1 Sample Lane, Testtown, ZZ9 9ZZ",
        "james.whitfield@example.invalid", "+44 20 0000 0002",
        (True, False, True, False, True, True),
    ),
    _profile(
        3, "de", "Markus Vogel", 30, 395000, 980000, 2750000, 32000, "GBP", 260000,
        30000, 20000, "conservative", "Beispielgasse 2, 99998 Testdorf",
        "markus.vogel@example.invalid", "+49 30 00000003",
        (False, True, False, True, False, True),
    ),
    _profile(
        4, "en", "Claire Bennett", 36, 460000, 1740000, 5350000, 78000, "CHF", 510000,
        60000, 35000, "growth", "2 Example Road, Testville, ZZ8 8YY",
        "claire.bennett@example.invalid", "+44 20 0000 0004",
        (True, True, True, False, True, False),
    ),
    _profile(
        5, "de", "Nina Albrecht", 30, 370000, 860000, 2100000, 26000, "USD", 280000,
        35000, 20000, "balanced", "Testallee 3, 99997 Probedorf",
        "nina.albrecht@example.invalid", "+49 30 00000005",
        (False, True, False, True, True, True),
    ),
    _profile(
        6, "de", "Tom Werner", 36, 425000, 1310000, 3890000, None, None, None,
        45000, 0, "balanced", "Demoweg 4, 99996 Musterort",
        "tom.werner@example.invalid", "+49 30 00000006",
        (True, False, True, True, False, True),
    ),
    _profile(
        7, "en", "Elena Rossi", 36, 445000, 1630000, 4420000, 54000, "GBP", 310000,
        50000, 25000, "growth", "3 Specimen Street, Sampleton, ZZ7 7XX",
        "elena.rossi@example.invalid", "+44 20 0000 0007",
        (True, True, True, False, True, True),
    ),
    _profile(
        8, "en", "David Okafor", 24, 390000, 1075000, 2440000, 29000, None, None,
        30000, 0, "conservative", "4 Placeholder Avenue, Mockbury, ZZ6 6WW",
        "david.okafor@example.invalid", "+44 20 0000 0008",
        (True, True, False, True, False, True),
    ),
    _profile(
        9, "de", "Katrin Sommer", 36, 475000, 1850000, 5870000, 69000, None, None,
        55000, 0, "growth", "Fiktivstrasse 5, 99995 Teststadt",
        "katrin.sommer@example.invalid", "+49 30 00000009",
        (True, True, True, True, True, True),
    ),
    _profile(
        10, "en", "Oliver Grant", 36, 450000, 1660000, 4920000, 57500, "CHF", 590000,
        45000, 30000, "balanced", "5 Synthetic Square, Dummyville, ZZ5 5VV",
        "oliver.grant@example.invalid", "+44 20 0000 0010",
        (True, True, True, False, True, True),
    ),
)

PROFILE_BY_ID: dict[str, ProfileSpec] = {spec.profile_id: spec for spec in PROFILES}


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------


def _account_identity(profile: ProfileSpec, ordinal: int) -> tuple[str, str]:
    """Return (raw_iban, account_number) for a fictitious account."""
    if profile.profile_id == "P01":
        bank_code_index = 0
    else:
        bank_code_index = (profile.index - 1) % len(DE_FICTITIOUS_BLZ)
    # NORD accounts use a German BBAN.  ATLAS accounts use a GB BBAN.
    if ordinal in (1, 2, 5):
        blz = DE_FICTITIOUS_BLZ[bank_code_index]
        account = f"{profile.index:02d}{ordinal}{profile.index:04d}{ordinal:02d}"[:10]
        return make_de_iban(blz, account), account
    sort_code = GB_FICTITIOUS_SORT_CODES[(profile.index - 1) % len(GB_FICTITIOUS_SORT_CODES)]
    account = f"{profile.index:02d}{ordinal}{profile.index:04d}{ordinal:02d}"[:8]
    return make_gb_iban(sort_code, account), account


def build_accounts(profile: ProfileSpec) -> list[dict[str, Any]]:
    pid = profile.profile_id
    accounts: list[dict[str, Any]] = []

    def add(
        *,
        suffix: str,
        name: str,
        kind: str,
        subtype: str,
        currency: str,
        bank: str,
        template: str | None,
        cadence: str,
        ordinal: int,
        opening_statement_minor: int,
        fx_account: bool = False,
        has_statements: bool = True,
    ) -> None:
        raw_iban, account_number = _account_identity(profile, ordinal)
        # Investment accounts use the same NORD IBAN namespace but are not
        # statement-producing in this corpus.
        blob = {
            "account_key": f"{pid}-{suffix}",
            "profile_id": pid,
            "name": name,
            "kind": kind,
            "subtype": subtype,
            "currency": currency,
            "institution": bank,
            "bank": bank,
            "template": template,
            "balance_sign": 1 if kind == "asset" else -1,
            "iban": raw_iban,
            "ibans": [raw_iban],
            "iban_masked": mask_iban(raw_iban),
            "bic": NORD_BIC if bank == NORD_BANK else ATLAS_BIC,
            "account_number": account_number,
            "opening_balance_statement_minor": opening_statement_minor,
            "opening_balance_ledger_minor": opening_statement_minor
            if kind == "asset"
            else -opening_statement_minor,
            "statement_cadence": cadence,
            "has_statements": has_statements,
            "fx_account": fx_account,
            "asset_class": None
            if kind == "liability"
            else ("investment" if subtype == "investment" else "cash"),
        }
        accounts.append(blob)

    add(
        suffix="eur-checking",
        name=f"{NORD_BANK} Girokonto {mask_iban(_account_identity(profile, 1)[0])}",
        kind="asset",
        subtype="checking",
        currency="EUR",
        bank=NORD_BANK,
        template=NORD_TEMPLATE,
        cadence="monthly",
        ordinal=1,
        opening_statement_minor=profile.opening_checking_minor,
    )
    add(
        suffix="eur-savings",
        name=f"{NORD_BANK} Sparkonto {mask_iban(_account_identity(profile, 2)[0])}",
        kind="asset",
        subtype="savings",
        currency="EUR",
        bank=NORD_BANK,
        template=NORD_TEMPLATE,
        cadence="quarterly",
        ordinal=2,
        opening_statement_minor=profile.opening_savings_minor,
    )
    if profile.fx_currency and profile.opening_fx_minor is not None:
        add(
            suffix=f"fx-{profile.fx_currency.lower()}",
            name=f"{ATLAS_BANK} FX Account {profile.fx_currency}",
            kind="asset",
            subtype="cash",
            currency=profile.fx_currency,
            bank=ATLAS_BANK,
            template=ATLAS_CURRENT_TEMPLATE,
            cadence="quarterly",
            ordinal=3,
            opening_statement_minor=profile.opening_fx_minor,
            fx_account=True,
        )
    if profile.opening_credit_minor is not None:
        add(
            suffix="eur-credit",
            name=f"{ATLAS_BANK} Credit Card {mask_iban(_account_identity(profile, 4)[0])}",
            kind="liability",
            subtype="credit_card",
            currency="EUR",
            bank=ATLAS_BANK,
            template=ATLAS_CREDIT_TEMPLATE,
            cadence="monthly",
            ordinal=4,
            opening_statement_minor=profile.opening_credit_minor,
        )
    add(
        suffix="investment",
        name=f"{NORD_BANK} Wertpapierdepot {mask_iban(_account_identity(profile, 5)[0])}",
        kind="asset",
        subtype="investment",
        currency="EUR",
        bank=NORD_BANK,
        template=None,
        cadence="none",
        ordinal=5,
        opening_statement_minor=0,
        has_statements=False,
    )
    return accounts


# ---------------------------------------------------------------------------
# Securities and holdings
# ---------------------------------------------------------------------------

SECURITIES: tuple[dict[str, Any], ...] = (
    {
        "symbol": "SYN-EQ-EU",
        "name": "Synthetic Europe Equity ETF",
        "asset_class": "equity",
        "currency": "EUR",
        "price_minor": 8425,
    },
    {
        "symbol": "SYN-EQ-US",
        "name": "Synthetic North America Equity ETF",
        "asset_class": "equity",
        "currency": "USD",
        "price_minor": 13240,
    },
    {
        "symbol": "SYN-EQ-UK",
        "name": "Synthetic UK Equity Fund",
        "asset_class": "equity",
        "currency": "GBP",
        "price_minor": 5120,
    },
    {
        "symbol": "SYN-BD-EU",
        "name": "Synthetic Euro Government Bond ETF",
        "asset_class": "bond",
        "currency": "EUR",
        "price_minor": 9875,
    },
    {
        "symbol": "SYN-BD-US",
        "name": "Synthetic US Treasury Bond ETF",
        "asset_class": "bond",
        "currency": "USD",
        "price_minor": 10050,
    },
    {
        "symbol": "SYN-FUND-RE",
        "name": "Synthetic European Property Fund",
        "asset_class": "real_estate",
        "currency": "EUR",
        "price_minor": 15420,
    },
    {
        "symbol": "SYN-FUND-MIX",
        "name": "Synthetic Balanced Multi Asset Fund",
        "asset_class": "fund",
        "currency": "EUR",
        "price_minor": 11230,
    },
    {
        "symbol": "SYN-CRYPTO",
        "name": "Synthetic Digital Asset Basket",
        "asset_class": "crypto",
        "currency": "EUR",
        "price_minor": 21500,
    },
)
SECURITY_BY_SYMBOL: dict[str, dict[str, Any]] = {
    item["symbol"]: item for item in SECURITIES
}

HOLDING_SPECS: dict[str, tuple[tuple[str, str], ...]] = {
    "P01": (
        ("SYN-EQ-EU", "30"),
        ("SYN-BD-EU", "25"),
        ("SYN-FUND-MIX", "40"),
        ("SYN-FUND-RE", "25"),
        ("SYN-CRYPTO", "1.5"),
    ),
    "P02": (
        ("SYN-EQ-US", "25"),
        ("SYN-EQ-EU", "40"),
        ("SYN-BD-US", "15"),
        ("SYN-FUND-MIX", "30"),
    ),
    "P03": (
        ("SYN-EQ-UK", "20"),
        ("SYN-EQ-EU", "25"),
        ("SYN-BD-EU", "30"),
        ("SYN-FUND-RE", "18"),
    ),
    "P04": (
        ("SYN-EQ-US", "18"),
        ("SYN-EQ-EU", "35"),
        ("SYN-BD-EU", "40"),
        ("SYN-CRYPTO", "2"),
    ),
    "P05": (
        ("SYN-EQ-US", "20"),
        ("SYN-FUND-MIX", "30"),
        ("SYN-BD-EU", "20"),
    ),
    "P06": (
        ("SYN-EQ-EU", "50"),
        ("SYN-BD-EU", "30"),
        ("SYN-FUND-RE", "20"),
    ),
    "P07": (
        ("SYN-EQ-UK", "30"),
        ("SYN-EQ-EU", "50"),
        ("SYN-BD-EU", "35"),
        ("SYN-FUND-MIX", "25"),
    ),
    "P08": (
        ("SYN-EQ-EU", "22"),
        ("SYN-BD-EU", "18"),
        ("SYN-FUND-MIX", "20"),
    ),
    "P09": (
        ("SYN-EQ-US", "40"),
        ("SYN-EQ-EU", "55"),
        ("SYN-BD-EU", "45"),
        ("SYN-BD-US", "30"),
        ("SYN-FUND-MIX", "50"),
        ("SYN-FUND-RE", "20"),
        ("SYN-CRYPTO", "2"),
    ),
    "P10": (
        ("SYN-EQ-UK", "25"),
        ("SYN-EQ-EU", "40"),
        ("SYN-BD-EU", "50"),
        ("SYN-FUND-MIX", "30"),
        ("SYN-CRYPTO", "1.5"),
    ),
}


def build_holdings(profile: ProfileSpec, fx_table: Any) -> list[dict[str, Any]]:
    holdings: list[dict[str, Any]] = []
    for symbol, quantity_text in HOLDING_SPECS[profile.profile_id]:
        security = SECURITY_BY_SYMBOL[symbol]
        quantity = Decimal(quantity_text)
        price_minor = int(security["price_minor"])
        currency = str(security["currency"])
        value_minor = int(
            (quantity * Decimal(price_minor)).to_integral_value(rounding=ROUND_HALF_UP)
        )
        price_base_minor = fx_table.convert_minor(price_minor, currency, "EUR", AS_OF)
        value_base_minor = fx_table.convert_minor(value_minor, currency, "EUR", AS_OF)
        quantity_scaled = int(
            (quantity * Decimal(1_000_000)).to_integral_value(rounding=ROUND_HALF_UP)
        )
        holdings.append(
            {
                "holding_id": f"holding-{profile.profile_id}-{symbol.lower()}",
                "profile_id": profile.profile_id,
                "account_key": f"{profile.profile_id}-investment",
                "symbol": symbol,
                "name": security["name"],
                "asset_class": security["asset_class"],
                "currency": currency,
                "quantity": f"{quantity:.4f}",
                "quantity_scaled": quantity_scaled,
                "price_minor": price_minor,
                "price_currency": currency,
                "price_base_minor": price_base_minor,
                "price_as_of": AS_OF.isoformat(),
                "price_source": "synthetic_fixture",
                "value_minor": value_minor,
                "value_base_minor": value_base_minor,
            }
        )
    return holdings


# ---------------------------------------------------------------------------
# Goals (all in EUR; horizons align with target dates from as-of 2026-12-22)
# ---------------------------------------------------------------------------

GOAL_HORIZONS: tuple[int, ...] = (3, 6, 12)
GOAL_TARGET_DATES: dict[int, date] = {
    3: date(2027, 3, 22),
    6: date(2027, 6, 22),
    12: date(2027, 12, 22),
}

GOAL_SPECS: dict[str, tuple[tuple[str, int, int], ...]] = {
    "P01": (
        ("Emergency fund top-up", 800000, 520000),
        ("Summer travel fund", 600000, 210000),
        ("Home deposit", 4500000, 1800000),
    ),
    "P02": (
        ("Tax reserve", 500000, 320000),
        ("Kitchen renovation", 1200000, 700000),
        ("Home deposit", 6000000, 2800000),
    ),
    "P03": (
        ("Emergency buffer", 600000, 360000),
        ("Electric car fund", 2500000, 900000),
        ("Sabbatical fund", 1800000, 650000),
    ),
    "P04": (
        ("Emergency buffer", 900000, 710000),
        ("Travel fund", 700000, 300000),
        ("Investment property deposit", 8000000, 3200000),
    ),
    "P05": (
        ("Emergency buffer", 500000, 270000),
        ("Wedding fund", 1500000, 550000),
        ("Home deposit", 3500000, 1200000),
    ),
    "P06": (
        ("Repair reserve", 450000, 330000),
        ("Holiday fund", 500000, 180000),
        ("Home deposit", 5000000, 2200000),
    ),
    "P07": (
        ("Emergency buffer", 750000, 450000),
        ("Study fund", 950000, 320000),
        ("Home deposit", 5500000, 2400000),
    ),
    "P08": (
        ("Emergency buffer", 500000, 250000),
        ("Travel fund", 450000, 150000),
        ("Car replacement", 2000000, 700000),
    ),
    "P09": (
        ("Emergency buffer", 1000000, 680000),
        ("Sabbatical fund", 1500000, 900000),
        ("Home deposit", 6000000, 6100000),
    ),
    "P10": (
        ("Emergency buffer", 1200000, 760000),
        ("Travel fund", 650000, 260000),
        ("Home deposit", 7000000, 3500000),
    ),
}


def build_goals(profile: ProfileSpec) -> list[dict[str, Any]]:
    goals: list[dict[str, Any]] = []
    for number, (name, target_minor, current_minor) in enumerate(
        GOAL_SPECS[profile.profile_id], start=1
    ):
        horizon = GOAL_HORIZONS[number - 1]
        goals.append(
            {
                "goal_id": f"goal-{profile.profile_id}-{number:02d}",
                "profile_id": profile.profile_id,
                "name": name,
                "currency": "EUR",
                "target_amount_minor": target_minor,
                "current_amount_minor": current_minor,
                "current_saved_minor": current_minor,
                "target_date": GOAL_TARGET_DATES[horizon].isoformat(),
                "horizon_months": horizon,
                "monthly_contribution_minor": 0,
            }
        )
    return goals


def accounts_by_profile() -> dict[str, list[dict[str, Any]]]:
    return {spec.profile_id: build_accounts(spec) for spec in PROFILES}
