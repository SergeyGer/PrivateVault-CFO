"""Category taxonomy shared by ingestion, ledger, engine and classifier.

The taxonomy is versioned because FR-09 requires model and taxonomy versions to
be tracked with classification results.  Category identifiers are stable,
lowercase enums; human-readable labels are separate.
"""

from __future__ import annotations

TAXONOMY_VERSION = "1.0"

EXPENSE_CATEGORIES: tuple[str, ...] = (
    "groceries",
    "dining",
    "transport",
    "housing",
    "utilities",
    "insurance",
    "subscriptions",
    "health",
    "shopping",
    "travel",
    "education",
    "fees",
    "taxes",
    "other",
)
INCOME_CATEGORIES: tuple[str, ...] = (
    "salary",
    "freelance",
    "interest",
    "dividends",
    "refunds",
    "other_income",
)
TRANSFER_CATEGORIES: tuple[str, ...] = ("transfer",)
SYSTEM_CATEGORIES: tuple[str, ...] = ("opening_balance", "fx_clearing", "uncategorized")

ALL_CATEGORIES: tuple[str, ...] = (
    *EXPENSE_CATEGORIES,
    *INCOME_CATEGORIES,
    *TRANSFER_CATEGORIES,
    *SYSTEM_CATEGORIES,
)

CATEGORY_TYPE: dict[str, str] = {
    **{c: "expense" for c in EXPENSE_CATEGORIES},
    **{c: "income" for c in INCOME_CATEGORIES},
    **{c: "transfer" for c in TRANSFER_CATEGORIES},
    "opening_balance": "equity",
    "fx_clearing": "equity",
    "uncategorized": "uncategorized",
}

CATEGORY_LABELS: dict[str, str] = {
    "groceries": "Groceries",
    "dining": "Dining",
    "transport": "Transport",
    "housing": "Housing",
    "utilities": "Utilities",
    "insurance": "Insurance",
    "subscriptions": "Subscriptions",
    "health": "Health",
    "shopping": "Shopping",
    "travel": "Travel",
    "education": "Education",
    "fees": "Fees",
    "taxes": "Taxes",
    "other": "Other",
    "salary": "Salary",
    "freelance": "Freelance",
    "interest": "Interest",
    "dividends": "Dividends",
    "refunds": "Refunds",
    "other_income": "Other income",
    "transfer": "Transfer",
    "opening_balance": "Opening balance",
    "fx_clearing": "FX clearing",
    "uncategorized": "Uncategorized",
}

ESSENTIAL_CATEGORIES: frozenset[str] = frozenset(
    {"groceries", "housing", "utilities", "insurance", "health", "transport"}
)

DOMINANT_CATEGORY_ENUM: tuple[str, ...] = (*EXPENSE_CATEGORIES, "none")
RECURRING_CATEGORIES: frozenset[str] = frozenset(
    {"housing", "utilities", "insurance", "subscriptions", "education", "fees"}
)


def category_type(category: str) -> str:
    return CATEGORY_TYPE.get(category, "uncategorized")


def normalise_category(value: str | None) -> str:
    """Return a valid category or ``uncategorized`` (never invent a value)."""
    if not value:
        return "uncategorized"
    candidate = value.strip().lower().replace("-", "_").replace(" ", "_")
    return candidate if candidate in ALL_CATEGORIES else "uncategorized"


def label_for(category: str) -> str:
    return CATEGORY_LABELS.get(category, category.replace("_", " ").title())


# ---------------------------------------------------------------------------
# Fictitious merchant catalogue (used by the corpus generator and rule-based
# classifier; names are invented and do not refer to real companies).
# ---------------------------------------------------------------------------

from dataclasses import dataclass  # noqa: E402


@dataclass(frozen=True)
class MerchantProfile:
    key: str
    name: str
    category: str
    kind: str  # expense | income | transfer
    cadence: str | None  # weekly | monthly | quarterly | annual | irregular
    typical_eur_minor: int
    min_eur_minor: int
    max_eur_minor: int
    essential: bool = False
    recurring: bool = False
    receipt: bool = False
    description: str = ""


MERCHANTS: tuple[MerchantProfile, ...] = (
    # --- recurring / essential living costs --------------------------------
    MerchantProfile("wohnbau", "Wohnbau AG", "housing", "expense", "monthly", 118000, 95000, 145000, True, True, False, "Monthly rent"),
    MerchantProfile("stadtwerke_energie", "Stadtwerke Energie", "utilities", "expense", "monthly", 11200, 8500, 16500, True, True, False, "Electricity and gas"),
    MerchantProfile("mobilfunk_klar", "Mobilfunk Klar", "utilities", "expense", "monthly", 2999, 2499, 4499, True, True, False, "Mobile contract"),
    MerchantProfile("hausrat", "Hausrat Versicherung", "insurance", "expense", "monthly", 2800, 2200, 3600, True, True, False, "Contents insurance"),
    MerchantProfile("kfz_schutz", "Kfz Schutz", "insurance", "expense", "monthly", 5400, 4500, 6800, True, True, False, "Car insurance"),
    MerchantProfile("fitpulse", "FitPulse", "health", "expense", "monthly", 3499, 2999, 3999, False, True, False, "Gym membership"),
    MerchantProfile("streamly", "Streamly", "subscriptions", "expense", "monthly", 1499, 1299, 1799, False, True, False, "Video subscription"),
    MerchantProfile("klangwelt", "Klangwelt", "subscriptions", "expense", "monthly", 1099, 999, 1499, False, True, False, "Music subscription"),
    MerchantProfile("stadtbibliothek", "Stadtbibliothek", "education", "expense", "annual", 1800, 1200, 2400, False, True, False, "Library membership"),
    MerchantProfile("kanzlei_weber", "Kanzlei Weber", "fees", "expense", "annual", 24000, 15000, 40000, False, True, False, "Tax advisory fee"),
    MerchantProfile("kontofuehrung", "Kontofuehrung", "fees", "expense", "monthly", 599, 399, 799, False, True, False, "Account fee"),
    MerchantProfile("depot_gebuehr", "Depotgebuehr", "fees", "expense", "quarterly", 2400, 1500, 3500, False, True, False, "Brokerage fee"),
    MerchantProfile("autokredit", "Autokredit", "transfer", "transfer", "monthly", 36000, 32000, 42000, False, True, False, "Car loan instalment"),
    MerchantProfile("sparplan", "Sparplan", "transfer", "transfer", "monthly", 45000, 30000, 60000, False, True, False, "Savings transfer"),
    MerchantProfile("depot", "Depot", "transfer", "transfer", "monthly", 30000, 20000, 40000, False, True, False, "Brokerage deposit"),
    MerchantProfile("kreditkarte", "Kreditkarte", "transfer", "transfer", "monthly", 65000, 20000, 140000, False, True, False, "Credit card settlement"),
    # --- variable spending -------------------------------------------------
    MerchantProfile("rheinmarkt", "Rheinmarkt", "groceries", "expense", "weekly", 24500, 18000, 34000, True, False, True, "Supermarket"),
    MerchantProfile("frischemarkt", "Frischemarkt", "groceries", "expense", "weekly", 5800, 3200, 9500, True, False, True, "Local market"),
    MerchantProfile("bistro_nord", "Bistro Nord", "dining", "expense", "irregular", 3200, 1600, 7200, False, False, True, "Restaurant"),
    MerchantProfile("cafe_morgen", "Cafe Morgen", "dining", "expense", "irregular", 850, 450, 2100, False, False, True, "Coffee shop"),
    MerchantProfile("bahn_express", "BahnExpress", "transport", "expense", "irregular", 3900, 1800, 9800, True, False, True, "Rail tickets"),
    MerchantProfile("taxi_funk", "TaxiFunk", "transport", "expense", "irregular", 1800, 900, 3600, False, False, True, "Taxi"),
    MerchantProfile("apotheke_mitte", "Apotheke Mitte", "health", "expense", "irregular", 2100, 800, 4800, True, False, True, "Pharmacy"),
    MerchantProfile("modehaus_lumen", "Modehaus Lumen", "shopping", "expense", "irregular", 7800, 3200, 19000, False, False, True, "Clothing store"),
    MerchantProfile("elektro_punkt", "Elektro Punkt", "shopping", "expense", "irregular", 9500, 2500, 46000, False, False, True, "Electronics store"),
    MerchantProfile("buchladen_seite", "Buchladen Seite", "education", "expense", "irregular", 2400, 1200, 4900, False, False, True, "Book shop"),
    MerchantProfile("fernweh_reisen", "Fernweh Reisen", "travel", "expense", "irregular", 52000, 24000, 125000, False, False, True, "Travel agency"),
    MerchantProfile("steuerstelle", "Steuerstelle", "taxes", "expense", "quarterly", 42000, 30000, 90000, False, True, False, "Tax payment"),
    # --- income ------------------------------------------------------------
    MerchantProfile("nordwerk", "Nordwerk GmbH", "salary", "income", "monthly", 410000, 320000, 490000, False, True, False, "Salary"),
    MerchantProfile("freelance_studio", "Freelance Studio", "freelance", "income", "irregular", 85000, 35000, 160000, False, False, True, "Freelance invoice"),
    MerchantProfile("zinsgutschrift", "Zinsgutschrift", "interest", "income", "monthly", 850, 250, 1900, False, True, False, "Interest credit"),
    MerchantProfile("dividende", "Dividende", "dividends", "income", "quarterly", 6200, 2500, 12000, False, True, False, "Dividend payment"),
    MerchantProfile("rueckerstattung", "Rueckerstattung", "refunds", "income", "irregular", 4200, 1000, 12000, False, False, False, "Refund"),
)
MERCHANT_BY_KEY: dict[str, MerchantProfile] = {m.key: m for m in MERCHANTS}
MERCHANT_BY_NAME: dict[str, MerchantProfile] = {m.name.lower(): m for m in MERCHANTS}

SALARY_MERCHANT = MERCHANT_BY_KEY["nordwerk"]
RECURRING_MERCHANT_KEYS: tuple[str, ...] = tuple(m.key for m in MERCHANTS if m.recurring)

# Top-level categories eligible for the coarse hybrid ``dominant_category`` field.
BAND_CATEGORY_ENUM: tuple[str, ...] = DOMINANT_CATEGORY_ENUM


# ---------------------------------------------------------------------------
# Merchant normalisation helpers (shared by ingestion, classifier, recurring).
# ---------------------------------------------------------------------------

import hashlib as _hashlib  # noqa: E402
import re as _re  # noqa: E402

_UMLAUTS = str.maketrans(
    {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}
)


def normalise_merchant_text(value: str | None) -> str:
    text = (value or "").strip().casefold().translate(_UMLAUTS)
    text = _re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def merchant_key_for(counterparty: str | None) -> str:
    """Map a counterparty/merchant text to a stable merchant key.

    Known catalogue merchants are matched by name; unknown names get a
    deterministic key derived from the normalised text (never a raw value).
    """
    norm = normalise_merchant_text(counterparty)
    if not norm:
        return "unknown"
    for merchant in MERCHANTS:
        name = normalise_merchant_text(merchant.name)
        if name and (name in norm or norm in name):
            return merchant.key
    return "m_" + _hashlib.sha1(norm.encode("utf-8")).hexdigest()[:10]


def merchant_profile_for(counterparty: str | None) -> MerchantProfile | None:
    key = merchant_key_for(counterparty)
    return MERCHANT_BY_KEY.get(key)
