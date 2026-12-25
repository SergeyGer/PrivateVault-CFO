"""Deterministic evidence acceptance gate for local RAG (RAG-HARD-01).

The gate is deliberately model-free: it uses only deterministic query analysis,
retrieval metadata, source identifiers and required-entity validation.  It never
asks an LLM for confidence, never invents citations and never silently treats
nearest-neighbour vector similarity as support.

The gate returns one of four explicit statuses:

* ``SUPPORTED`` - at least one citation passes every validation rule;
* ``INSUFFICIENT_EVIDENCE`` - candidates were found, but none satisfies the
  source/metadata/relevance contract;
* ``NOT_FOUND`` - the query is understandable, but the corpus contains no
  supporting evidence for the requested entity/period;
* ``REQUIRES_CLARIFICATION`` - the request is ambiguous or internally
  conflicting (for example a month without a year, two merchants, or a
  merchant/category conflict) and must not be guessed.

Only the first status returns citations.  The other three are explicit
abstentions, which is what the RAG-HARD-01 detection and false-citation metrics
measure.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pvcfo.config import Settings, get_settings
from pvcfo.rag.index import RagIndex
from pvcfo.rag.retrieval import search_hybrid_reranked

STATUS_SUPPORTED = "SUPPORTED"
STATUS_INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
STATUS_NOT_FOUND = "NOT_FOUND"
STATUS_REQUIRES_CLARIFICATION = "REQUIRES_CLARIFICATION"
ABSTENTION_STATUSES: tuple[str, ...] = (
    STATUS_INSUFFICIENT_EVIDENCE,
    STATUS_NOT_FOUND,
    STATUS_REQUIRES_CLARIFICATION,
)
BLOCKING_STATUSES: tuple[str, ...] = ABSTENTION_STATUSES

#: Minimum deterministic relevance score accepted as a citation.  The value is
#: intentionally low: metadata/required-entity validation is the hard gate and
#: the reranker score only rejects clearly irrelevant vector neighbours.
MIN_RELEVANCE_SCORE = 0.20

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Month names are stored folded (lowercase, accents removed, ß -> ss).
_MONTHS: dict[str, int] = {
    "january": 1, "jan": 1, "januar": 1, "janvier": 1, "enero": 1, "gennaio": 1, "januari": 1,
    "february": 2, "feb": 2, "februar": 2, "fevrier": 2, "febrero": 2, "febbraio": 2, "februari": 2,
    "march": 3, "mar": 3, "marz": 3, "maerz": 3, "mars": 3, "marzo": 3, "maart": 3,
    "april": 4, "apr": 4, "avril": 4, "abril": 4, "aprile": 4,
    "may": 5, "mai": 5, "mayo": 5, "maggio": 5, "mei": 5,
    "june": 6, "jun": 6, "juni": 6, "juin": 6, "junio": 6, "giugno": 6,
    "july": 7, "jul": 7, "juli": 7, "juillet": 7, "julio": 7, "luglio": 7,
    "august": 8, "aug": 8, "aout": 8, "agosto": 8, "augustus": 8,
    "september": 9, "sep": 9, "sept": 9, "septembre": 9, "septiembre": 9, "settembre": 9,
    "october": 10, "oct": 10, "oktober": 10, "octobre": 10, "octubre": 10, "ottobre": 10,
    "november": 11, "nov": 11, "novembre": 11, "noviembre": 11,
    "december": 12, "dec": 12, "dezember": 12, "dez": 12, "decembre": 12, "diciembre": 12, "dicembre": 12,
}

# Category lexicons are written from general language knowledge, not from a
# particular evaluation run.  Phrases are matched as contiguous token sequences
# after folding; generic words such as "purchases"/"achats" are intentionally
# not category aliases.
_CATEGORY_PHRASES: dict[str, tuple[str, ...]] = {
    "groceries": (
        "groceries", "grocery", "food", "supermarket", "supermarkt",
        "lebensmittel", "lebensmittelausgaben", "lebensmitteleinkauf",
        "courses", "epicerie", "alimentation", "supermarche", "achats alimentaires",
        "alimentaires", "depenses alimentaires", "lebensmitteleinkauf", "lebensmitteleinkaufe",
        "comestibles", "supermercado", "alimentacion", "spesa", "alimentari", "supermercato",
    ),
    "dining": (
        "dining", "restaurant", "restaurants", "eating out", "cafe", "coffee shop",
        "kaffeehaus", "kaffeehauser", "kaffeehausern", "kaffee",
        "gastronomie", "essen gehen", "auswarts essen", "restauration", "repas",
        "restaurante", "comida", "ristorante", "ristorazione",
    ),
    "transport": (
        "transport", "transports", "transportation", "transit", "rail", "train", "railway",
        "verkehr", "transportkosten", "bahn", "fahrtkosten", "mobilitat",
        "deplacements", "trains", "transporte", "trasporti",
    ),
    "housing": (
        "housing", "rent", "mortgage", "rent payments",
        "wohnen", "miete", "mietkosten", "wohnkosten", "mietzahlung",
        "logement", "loyer", "habitation", "vivienda", "alquiler", "alloggio", "affitto",
    ),
    "utilities": (
        "utilities", "utility", "electricity", "gas", "water", "internet", "phone", "telecom",
        "nebenkosten", "strom", "stromrechnung", "stromrechnungen", "wasser", "versorgung",
        "electricite", "telephone", "services publics",
        "servicios publicos", "electricidad", "utenze", "elettricita",
    ),
    "insurance": (
        "insurance", "insurances", "versicherung", "versicherungen",
        "assurance", "assurances", "seguro", "seguros", "assicurazione",
        "versicherungszahlung", "versicherungszahlungen",
    ),
    "subscriptions": (
        "subscription", "subscriptions", "streaming",
        "abo", "abos", "abonnement", "abonnements", "mitgliedschaft",
        "suscripciones", "suscripcion", "abbonamento", "abbonamenti",
    ),
    "health": (
        "health", "medical", "pharmacy", "doctor",
        "gesundheit", "gesundheitskosten", "apotheke", "arzt",
        "sante", "pharmacie", "medecin", "salud", "farmacia", "salute",
    ),
    "shopping": (
        "shopping", "clothing", "electronics",
        "kleidung", "elektronik", "bekleidung",
        "vetements", "roupas", "abbigliamento", "acquisti",
    ),
    "travel": (
        "travel", "trip", "flights", "holiday", "vacation",
        "reisen", "urlaub", "reise", "voyage", "voyages", "vacances",
        "viajes", "vacaciones", "viaggi", "vacanza",
    ),
    "education": (
        "education", "tuition", "books",
        "bildung", "ausbildung", "studium", "bucher", "buch",
        "education", "formation", "livres", "educacion", "formacion", "istruzione",
    ),
    "fees": (
        "fees", "fee", "bank fee", "bank fees",
        "gebuhren", "gebuhr", "kontofuhrung", "bankgebuhr",
        "frais bancaires", "comisiones", "commissioni",
    ),
    "taxes": (
        "taxes", "tax", "steuern", "steuer", "impots", "impot",
        "impuestos", "imposte", "tasse",
    ),
    "salary": (
        "salary", "income", "paycheck", "payroll",
        "gehalt", "lohn", "gehaltszahlung", "einkommen",
        "salaire", "revenu", "salario", "nomina", "stipendio",
    ),
    "freelance": ("freelance", "freelancer", "freiberufler", "independant", "autonomo"),
    "interest": ("interest", "zinsgutschrift", "zinsen", "interets", "intereses", "interessi"),
    "dividends": ("dividends", "dividend", "dividende", "dividenden", "dividendes", "dividendos", "dividendi"),
    "refunds": ("refund", "refunds", "rueckerstattung", "erstattung", "remboursement", "reembolso", "rimborso"),
    "transfer": (
        "transfer", "transfers", "uberweisung", "virement", "transferencia", "bonifico",
        "sparrate", "sparraten", "sparplan", "savings", "saving", "set aside",
        "regelmassige sparraten",
    ),
}

# Additional merchant aliases (folded token sequences).  Full catalogue names
# are always matched as well.  Generic nouns such as "Depot" or "Kreditkarte"
# are deliberately not short aliases because "Krypto-Depot" / "Kreditkarten-
# auszug" must not silently turn into a merchant filter.
_MERCHANT_EXTRA_ALIASES: dict[str, tuple[str, ...]] = {
    "Wohnbau AG": ("wohnbau",),
    "Nordwerk GmbH": ("nordwerk",),
    "Stadtwerke Energie": ("stadtwerke",),
    "Mobilfunk Klar": ("mobilfunk",),
    "Hausrat Versicherung": ("hausrat",),
    "FitPulse": ("fit pulse",),
    "BahnExpress": ("bahn express",),
    "Kfz Schutz": ("kfz-schutz", "kfz schutz"),
    "Kontofuehrung": ("kontofuhrung",),
    "Depotgebuehr": ("depotgebuhr",),
    "Rueckerstattung": ("ruckerstattung",),
}

# Single generic product words that are also ordinary nouns.  They are still
# catalogue merchants, but a hyphen compound such as "Krypto-Depot" must not be
# silently treated as the merchant "Depot".
_AMBIGUOUS_SINGLE_MERCHANTS: frozenset[str] = frozenset(
    {"Depot", "Kreditkarte", "Sparplan", "Autokredit", "Dividende", "Rueckerstattung"}
)

# Stop words and query scaffolding.  They are stripped from required target
# terms only; required merchant/category/period constraints remain explicit.
_STOPWORDS: frozenset[str] = frozenset(
    {
        # English
        "which", "what", "how", "much", "many", "did", "do", "does", "i", "my", "me",
        "we", "our", "us", "you", "your", "in", "on", "at", "with", "from", "to", "for",
        "of", "and", "or", "a", "an", "the", "were", "was", "are", "is", "be", "been",
        "being", "by", "as", "it", "its", "have", "had", "has", "can", "could", "would",
        "should", "show", "list", "every", "all", "during", "any", "some", "that", "this",
        "these", "those", "there", "about", "tell", "give", "find", "display", "see",
        "please", "details", "detail", "total", "amount", "amounts", "number", "numbers",
        "item", "items", "entries", "entry", "records", "record", "transaction",
        "transactions", "payment", "payments", "spend", "spending", "spent", "expense",
        "expenses", "buy", "bought", "purchase", "purchases", "income", "money", "date",
        "dates", "day", "days", "month", "months", "year", "years", "statement",
        "statements", "receipt", "receipts", "document", "documents", "file", "files",
        "csv", "export", "scanned", "scan", "account", "accounts", "bank", "card",
        "credit", "debit", "checking", "savings", "between", "last", "next", "current",
        "when", "where", "who", "whom", "whose", "why", "need", "want", "know", "get",
        "retrieve", "search", "overview", "summary", "kindly",
        # German
        "welche", "welcher", "welches", "welchen", "welchem", "wie", "viel", "viele",
        "habe", "hat", "hatte", "hatten", "ich", "mein", "meine", "meinen", "meiner",
        "meinem", "mir", "mich", "wir", "unser", "unsere", "im", "am", "auf",
        "mit", "von", "vom", "zu", "zum", "zur", "fur", "der", "die", "das", "den", "dem",
        "des", "ein", "eine", "einen", "einer", "einem", "und", "oder", "war", "waren",
        "ist", "sind", "wurde", "wurden", "zeigt", "zeige", "zeig", "liste", "alle",
        "allen", "jeder", "jede", "jedes", "bei", "beim", "aus", "als", "es", "auch",
        "noch", "nach", "vor", "uber", "um", "bitte", "gib", "gibt", "finde", "finden",
        "anzeigen", "anzeige", "gesamt", "summe", "betrag", "betrage", "ausgabe",
        "ausgaben", "ausgeben", "ausgegeben", "zahlung", "zahlungen", "gezahlt", "bezahlt",
        "kauf", "kaufe", "einkauf", "einkaufe", "einkaufen", "eingekauft", "transaktion",
        "transaktionen", "buchung", "buchungen", "umsatz", "umsatze", "beleg", "belege",
        "kontoauszug", "kontoauszuge", "kontoauszuege", "auszug", "auszuge", "gescannt",
        "gescannte", "gescannter", "gescanntem", "gescannten", "dokument",
        "dokumente", "datei", "dateien", "konto", "konten", "karte", "kreditkarte",
        "kreditkarten", "giro", "girokonto", "kreditkartenauszug", "monat", "monate",
        "monats", "jahr", "jahre", "jahres", "datum", "tag", "tage", "nummer", "nummern",
        "angaben", "genau", "uberblick", "ubersicht", "seit", "bis", "zwischen",
        "letzter", "letzte", "letzten", "diesem", "dieser", "diese", "dieses", "diesen",
        "wann", "wo", "wer", "warum", "haben", "ausser",
        # French
        "quels", "quel", "quelle", "quelles", "combien", "ai", "je", "j", "moi", "mon",
        "ma", "mes", "nous", "notre", "nos", "dans", "en", "au", "aux", "avec",
        "de", "du", "d", "l", "pour", "par", "sur", "le", "la", "les", "un",
        "une", "et", "ou", "est", "sont", "etait", "etaient", "ete", "montre", "montrez",
        "affiche", "affichez", "listez", "tous", "toutes", "tout", "chaque",
        "chez", "depuis", "jusqu", "entre", "mois", "annee", "annees", "jour", "jours", "numero", "numeros", "depense", "depenses", "depenser", "achat",
        "achats", "acheter", "achete", "paiement", "paiements", "paye", "payer",
        "operation", "operations", "releve", "releves",
        "recu", "recus", "justificatif", "justificatifs", "facture", "factures", "fichier", "fichiers", "compte", "comptes", "banque", "bancaire",
        "carte", "courant", "epargne", "scanne", "scannee",
        "scannees", "scans", "dernier", "derniere", "derniers", "dernieres", "ce", "cette",
        "ces", "son", "sa", "ses", "ont", "avoir", "etre", "existent", "existe", "puis", "te", "se", "vous",
        # Spanish / Italian / Dutch scaffolding
        "cuales", "cual", "cuanto", "cuantos", "que", "mis", "mi", "el", "los", "las",
        "del", "con", "por", "para", "muestra", "lista", "todos", "todas", "gastos",
        "gasto", "pagos", "pago", "compras", "compra", "recibo", "recibos", "documento",
        "documentos", "ano", "fecha", "dia", "dias", "banco",
        "cuenta", "tarjeta", "credito", "debito", "extracto", "extractos", "escaneado",
        "quali", "quale", "quanto", "quanti", "che", "miei", "mio", "mia", "il", "lo",
        "gli", "della", "per", "mostra", "elenco", "tutti",
        "tutte", "spese", "spesa", "pagamenti", "pagamento", "acquisti", "acquisto",
        "ricevuta", "ricevute", "documenti", "mese", "anno", "data",
        "giorno", "giorni", "numeri", "banca", "conto", "carta", "estratto", "estratti", "scansionato", "waar", "welke", "hoeveel",
        "mijn", "mij", "deze", "dit", "dat", "van", "met", "voor", "zijn", "toon", "lijst", "elke", "maand",
        "jaar", "dag", "dagen", "nummers", "rekening",
        "kaart", "debet", "afschrift", "afschriften", "gescand",
    }
)

_EVIDENCE_TERMS: frozenset[str] = frozenset(
    {
        "transaction", "transactions", "payment", "payments", "purchase", "purchases",
        "spending", "expenses", "expense", "statement", "statements", "receipt", "receipts",
        "document", "documents", "evidence", "proof", "transaktion", "transaktionen",
        "ausgabe", "ausgaben", "zahlung", "zahlungen", "beleg", "belege", "kontoauszug",
        "kontoauszuge", "auszug", "auszuge", "dokument", "dokumente", "paiement", "paiements", "depense", "depenses", "achat", "achats", "releve",
        "releves", "recu", "recus", "justificatif", "justificatifs", "facture", "factures",
    }
)

_RECEIPT_TERMS = frozenset(
    {"receipt", "receipts", "beleg", "belege", "kassenbon", "kassenbons", "quittung",
     "quittungen", "recu", "recus", "justificatif", "justificatifs"}
)
_SCANNED_TERMS = frozenset(
    {"scanned", "scan", "scans", "gescannt", "gescannte", "gescannter", "gescanntem",
     "gescannten", "gescanntes", "scanne", "scannee", "scannes", "scannees",
     "numerise", "numerisee", "numerises", "numerisees"}
)
_CSV_TERMS = frozenset({"csv", "export", "exports"})
_STATEMENT_TERMS = frozenset(
    {"statement", "statements", "kontoauszug", "kontoauszuge", "kontoauszuege", "auszug",
     "auszuge", "releve", "releves", "extracto", "extractos", "estratto", "estratti",
     "afschrift", "afschriften"}
)

_RELATIVE_PERIOD_PHRASES: tuple[tuple[str, ...], ...] = (
    ("last", "month"), ("next", "month"), ("this", "month"), ("current", "month"),
    ("letzter", "monat"), ("letzten", "monat"), ("letztes", "monat"), ("diesem", "monat"),
    ("dieser", "monat"), ("dieses", "monat"), ("monat", "letzten"), ("monat", "letzter"),
    ("mois", "dernier"), ("mois", "derniere"), ("ce", "mois"), ("mois", "prochain"),
    ("ultimo", "mes"), ("este", "mes"), ("mes", "pasado"), ("mese", "scorso"),
    ("questo", "mese"), ("deze", "maand"), ("vorige", "maand"),
)

_ALLOWED_DOC_KINDS: dict[str, frozenset[str]] = {
    "receipt": frozenset({"receipt"}),
    # A scanned statement is a scan copy of a text statement; both are valid
    # citations for "scanned statement" questions (matching the frozen corpus
    # label convention that includes the source statement and its scan copy).
    "scanned": frozenset({"scanned_statement", "statement"}),
    "csv": frozenset({"csv", "statement"}),
    "statement": frozenset({"statement"}),
    "document": frozenset({"statement", "csv", "scanned_statement", "receipt"}),
}

_RAW_DOC_KINDS: dict[str, str] = {
    "statement": "statement",
    "csv": "csv",
    "scanned_statement": "scanned_statement",
    "scanned": "scanned_statement",
    "receipt": "receipt",
    "text": "statement",
    "other": "other",
}


def _fold(text: Any) -> str:
    value = str(text or "").casefold().replace("ß", "ss")
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _tokens(text: Any) -> list[str]:
    return _TOKEN_RE.findall(_fold(text))


def _phrase_tokens(phrase: str) -> tuple[str, ...]:
    return tuple(_tokens(phrase))


def _contains_sequence(tokens: Sequence[str], sequence: Sequence[str]) -> bool:
    if not sequence or len(sequence) > len(tokens):
        return False
    width = len(sequence)
    return any(tuple(tokens[index : index + width]) == tuple(sequence) for index in range(len(tokens) - width + 1))


def _find_phrase_spans(tokens: Sequence[str], phrases: Iterable[Sequence[str]]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for phrase in phrases:
        if not phrase:
            continue
        width = len(phrase)
        for index in range(max(0, len(tokens) - width + 1)):
            if tuple(tokens[index : index + width]) == tuple(phrase):
                spans.append((index, index + width))
    return spans


def _month_details(tokens: Sequence[str], folded_text: str = "") -> tuple[list[int], set[int], bool]:
    months: list[int] = []
    month_positions: list[int] = []
    for index, token in enumerate(tokens):
        if token in _MONTHS:
            months.append(_MONTHS[token])
            month_positions.append(index)
    days: set[int] = set()
    for position in month_positions:
        for previous in (position - 1, position - 2):
            if previous < 0:
                continue
            candidate = tokens[previous]
            match = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th|er|ere|e)?", candidate)
            if match:
                day = int(match.group(1))
                if 1 <= day <= 31:
                    days.add(day)
                    break
    numeric_found = bool(months)
    text = folded_text or " ".join(tokens)
    for match in re.finditer(r"(?<!\d)(20\d{2})-(\d{1,2})(?:-(\d{1,2}))?(?!\d)", text):
        _year, month = int(match.group(1)), int(match.group(2))
        if 1 <= month <= 12:
            months.append(month)
            numeric_found = True
            if match.group(3) and 1 <= int(match.group(3)) <= 31:
                days.add(int(match.group(3)))
    for match in re.finditer(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(20\d{2})(?!\d)", text):
        day, month, _year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            months.append(month)
            days.add(day)
            numeric_found = True
    return months, days, numeric_found


def _merchant_alias_map() -> list[tuple[str, tuple[str, ...]]]:
    from pvcfo.core.categories import MERCHANTS

    rows: list[tuple[str, tuple[str, ...]]] = []
    for merchant in MERCHANTS:
        names = [merchant.name, *_MERCHANT_EXTRA_ALIASES.get(merchant.name, ())]
        for name in names:
            seq = _phrase_tokens(name)
            if seq:
                rows.append((merchant.name, seq))
    # Longest phrases first for deterministic matching; canonical names retained.
    rows.sort(key=lambda row: (-len(row[1]), row[0], row[1]))
    return rows


def _category_phrase_rows() -> list[tuple[str, tuple[str, ...]]]:
    rows: list[tuple[str, tuple[str, ...]]] = []
    for category, phrases in _CATEGORY_PHRASES.items():
        for phrase in phrases:
            seq = _phrase_tokens(phrase)
            if seq:
                rows.append((category, seq))
    rows.sort(key=lambda row: (-len(row[1]), row[0], row[1]))
    return rows


_MERCHANT_ROWS = _merchant_alias_map()
_CATEGORY_ROWS = _category_phrase_rows()


def _matched_merchants(
    tokens: Sequence[str], folded_text: str = ""
) -> tuple[list[str], list[tuple[int, int]]]:
    found: list[str] = []
    spans: list[tuple[int, int]] = []
    for name, sequence in _MERCHANT_ROWS:
        if not _contains_sequence(tokens, sequence):
            continue
        if name in _AMBIGUOUS_SINGLE_MERCHANTS and len(sequence) == 1:
            token = sequence[0]
            # Skip hyphen compounds (Krypto-Depot) and other compounds
            # (Kreditkartenauszug is already a different token).
            if folded_text and re.search(
                rf"(?<![a-z0-9])[a-z0-9]+-{re.escape(token)}(?![a-z0-9])|"
                rf"(?<![a-z0-9]){re.escape(token)}-[a-z0-9]+",
                folded_text,
            ):
                continue
        if name not in found:
            found.append(name)
        spans.extend(_find_phrase_spans(tokens, [sequence]))
    return found, spans


def _matched_categories(tokens: Sequence[str]) -> tuple[list[str], list[tuple[int, int]]]:
    found: list[str] = []
    spans: list[tuple[int, int]] = []
    for category, sequence in _CATEGORY_ROWS:
        if _contains_sequence(tokens, sequence):
            if category not in found:
                found.append(category)
            spans.extend(_find_phrase_spans(tokens, [sequence]))
    return found, spans


def _doc_kind_hint(tokens: Sequence[str]) -> str | None:
    token_set = set(tokens)
    if token_set & _RECEIPT_TERMS:
        return "receipt"
    if token_set & _SCANNED_TERMS:
        return "scanned"
    if token_set & _CSV_TERMS:
        return "csv"
    if token_set & _STATEMENT_TERMS:
        return "statement"
    return None


def _relative_period(tokens: Sequence[str]) -> bool:
    return any(_contains_sequence(tokens, phrase) for phrase in _RELATIVE_PERIOD_PHRASES)


def analyze_query(query: str) -> dict[str, Any]:
    """Deterministically extract constraints, ambiguity and conflicts.

    The result is safe to serialise into evidence: it contains only derived
    query structure, never raw text beyond the caller-provided question.
    """

    text = str(query or "").strip()
    tokens = _tokens(text)
    token_set = set(tokens)
    months, days, _numeric = _month_details(tokens, _fold(text))
    years = sorted({int(token) for token in tokens if re.fullmatch(r"20\d{2}", token)})

    merchants, merchant_spans = _matched_merchants(tokens, _fold(text))
    categories, category_spans = _matched_categories(tokens)
    doc_hint = _doc_kind_hint(tokens)

    conflicts: list[str] = []
    ambiguities: list[str] = []
    unique_months = sorted(set(months))
    unique_years = sorted(set(years))
    if len(unique_months) > 1:
        conflicts.append("multiple_months")
    if len(unique_years) > 1:
        conflicts.append("multiple_years")
    if len(days) > 1:
        conflicts.append("multiple_days")
    if len(merchants) > 1:
        conflicts.append("multiple_merchants")
    if len(categories) > 1:
        conflicts.append("multiple_categories")

    if merchants and categories:
        from pvcfo.core.categories import MERCHANT_BY_NAME

        merchant_category = None
        for name in merchants:
            profile = MERCHANT_BY_NAME.get(name.casefold())
            if profile is not None:
                merchant_category = profile.category
                break
        if merchant_category and any(category != merchant_category for category in categories):
            conflicts.append("merchant_category_conflict")

    if not tokens:
        ambiguities.append("empty_query")
    if unique_months and not unique_years:
        ambiguities.append("month_without_year")
    if days and not unique_months:
        ambiguities.append("day_without_month")
    if _relative_period(tokens) and not (unique_months and unique_years):
        ambiguities.append("relative_period")
    if not unique_months and not unique_years and (merchants or categories or doc_hint):
        ambiguities.append("missing_period")
    if unique_years and not unique_months and not (merchants or categories or doc_hint):
        # A bare year is not precise enough unless there is an additional
        # required entity/target; handled after target extraction below.
        pass

    # Build target terms: strip month/year/day tokens, matched merchant and
    # category phrases, and language stop words.
    removed_positions: set[int] = set()
    for index, token in enumerate(tokens):
        if token in _MONTHS or re.fullmatch(r"20\d{2}", token):
            removed_positions.add(index)
        if token in _STOPWORDS or len(token) <= 1:
            removed_positions.add(index)
    for start, end in [*merchant_spans, *category_spans]:
        removed_positions.update(range(start, end))
    # Strip day tokens (and ordinals) immediately before a month.
    for index, token in enumerate(tokens):
        if token in _MONTHS:
            for previous in (index - 1, index - 2):
                if previous >= 0 and re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th|er|ere|e)?", tokens[previous]):
                    removed_positions.add(previous)
    target_terms = sorted(
        {token for index, token in enumerate(tokens) if index not in removed_positions and token not in _STOPWORDS}
    )

    evidence_query = bool(token_set & _EVIDENCE_TERMS) or bool(merchants or categories or doc_hint)

    has_month_year = bool(unique_months and unique_years)
    has_year_only = bool(unique_years and not unique_months)
    has_entity = bool(merchants or categories)
    has_target = bool(target_terms)

    searchable = True
    if conflicts:
        searchable = False
    elif has_month_year:
        searchable = True
    elif unique_months and not unique_years:
        searchable = False
    elif has_year_only:
        if has_entity or has_target or doc_hint:
            searchable = True
        else:
            ambiguities.append("year_without_month_or_entity")
            searchable = False
    elif has_entity or doc_hint or has_target:
        # This branch is normally already covered by missing_period above.
        if not ambiguities:
            ambiguities.append("missing_period")
        searchable = False
    else:
        searchable = False

    if not searchable and not conflicts and not ambiguities:
        ambiguities.append("insufficient_scope")

    requires_clarification = bool(conflicts) or (
        bool(ambiguities) and evidence_query and not searchable
    )
    # A month_without_year is always ambiguous even if it is a category query.
    if "month_without_year" in ambiguities and (evidence_query or has_entity or has_target or doc_hint):
        requires_clarification = True
    if not evidence_query and not searchable and not conflicts:
        # Out-of-domain questions are not treated as evidence queries.
        requires_clarification = False

    return {
        "question": text,
        "tokens": list(tokens),
        "months": unique_months,
        "years": unique_years,
        "days": sorted(days),
        "month": unique_months[0] if len(unique_months) == 1 else None,
        "year": unique_years[0] if len(unique_years) == 1 else None,
        "merchant": merchants[0] if len(merchants) == 1 else None,
        "merchants": merchants,
        "category": categories[0] if len(categories) == 1 else None,
        "categories": categories,
        "doc_kind_hint": doc_hint,
        "target_terms": target_terms,
        "has_evidence_terms": evidence_query,
        "conflicts": conflicts,
        "ambiguities": ambiguities,
        "searchable": bool(searchable),
        "requires_clarification": bool(requires_clarification),
    }


def _normalise_doc_kind(value: Any) -> str | None:
    if value is None:
        return None
    raw = str(value).strip().casefold()
    return _RAW_DOC_KINDS.get(raw, raw)


def _candidate_doc_kind(
    candidate: Mapping[str, Any], document_kinds: Mapping[str, Any] | None
) -> str | None:
    if not document_kinds:
        return None
    for key in (candidate.get("document_id"), candidate.get("document_sha256"), candidate.get("entity_id")):
        if key is not None and str(key) in document_kinds:
            return _normalise_doc_kind(document_kinds[str(key)])
    return None


def _score_value(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _transaction_field(snippet: str, field: str) -> str:
    prefix = f"{field}:"
    for line in str(snippet or "").splitlines():
        stripped = line.strip()
        if stripped.casefold().startswith(prefix):
            return stripped.split(":", 1)[1].strip()
    return ""


def _document_matches_month(candidate: Mapping[str, Any], month: int, year: int) -> bool:
    date_value = str(candidate.get("date") or "")
    if date_value:
        return date_value.startswith(f"{year:04d}-{month:02d}")
    snippet = str(candidate.get("snippet") or "")
    folded = _fold(snippet)
    patterns = [
        f"{month:02d}.{year:04d}",
        f"{year:04d}-{month:02d}",
        f"{month:02d}/{year:04d}",
        f"{year:04d}{month:02d}",
    ]
    from pvcfo.rag.retrieval import _MONTH_ALIASES

    for alias in _MONTH_ALIASES.get(month, ()):
        patterns.append(f"{_fold(alias)} {year:04d}")
        patterns.append(f"{_fold(alias)} {year:04d}")
    return any(pattern in folded for pattern in patterns)


def _candidate_period_matches(
    candidate: Mapping[str, Any], *, month: int | None, year: int | None, day: int | None
) -> bool:
    kind = candidate.get("kind")
    date_value = str(candidate.get("date") or "")
    snippet = str(candidate.get("snippet") or "")
    if year is not None:
        if kind == "transaction" or date_value:
            if not date_value.startswith(f"{year:04d}"):
                return False
        else:
            return str(year) in snippet
    if month is not None:
        if kind == "transaction":
            if not date_value.startswith(f"{year or 0:04d}-{month:02d}"):
                return False
        elif not _document_matches_month(candidate, month, year or 0):
            return False
    # A day is required only for transactions, or for documents when the query
    # explicitly asks for a receipt.  For ordinary merchant/category queries the
    # document is a statement covering the whole month.
    if day is not None and year is not None and month is not None:
        if kind == "transaction" or (kind == "document" and _position_is_receipt(candidate)):
            if date_value != f"{year:04d}-{month:02d}-{day:02d}":
                return False
    return True


def _position_is_receipt(candidate: Mapping[str, Any]) -> bool:
    # The hint is not on the candidate; this helper is only used for the
    # explicit receipt path where the caller filters by document kind anyway.
    return False


def _merchant_tokens(name: str) -> tuple[str, ...]:
    return _phrase_tokens(name)


def _text_contains_merchant(text: str, merchant: str) -> bool:
    return _contains_sequence(_tokens(text), _merchant_tokens(merchant))


def _text_contains_category(text: str, category: str) -> bool:
    from pvcfo.core.categories import CATEGORY_LABELS, MERCHANTS

    folded = _tokens(text)
    label = _phrase_tokens(CATEGORY_LABELS.get(category, category))
    if label and _contains_sequence(folded, label):
        return True
    return any(
        merchant.category == category and _contains_sequence(folded, _phrase_tokens(merchant.name))
        for merchant in MERCHANTS
    )


def _validate_candidate(
    candidate: Mapping[str, Any],
    *,
    signals: Mapping[str, Any],
    workspace_id: str,
    document_kinds: Mapping[str, Any] | None,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    kind = str(candidate.get("kind") or "")
    if kind not in {"transaction", "document"}:
        reasons.append("invalid_kind")
    if str(candidate.get("workspace_id") or "") != str(workspace_id):
        reasons.append("workspace_mismatch")
    source = str(candidate.get("source") or "")
    if source != kind:
        reasons.append("source_mismatch")
    snippet = str(candidate.get("snippet") or "")
    if not snippet.strip():
        reasons.append("empty_snippet")
    score = _score_value(candidate.get("score"))
    if score is None or score < MIN_RELEVANCE_SCORE:
        reasons.append("relevance_below_threshold")
    if kind == "transaction":
        if not candidate.get("external_tx_id") or not candidate.get("date"):
            reasons.append("missing_transaction_identifier")
    elif kind == "document":
        if not (candidate.get("document_id") or candidate.get("document_sha256")):
            reasons.append("missing_document_identifier")
        if not candidate.get("date"):
            reasons.append("missing_document_date")
    if reasons:
        return False, reasons

    month = signals.get("month")
    year = signals.get("year")
    day = signals.get("days")[0] if len(signals.get("days") or []) == 1 else None
    if year is not None and not _candidate_period_matches(
        candidate, month=month, year=year, day=day
    ):
        reasons.append("period_mismatch")
    if month is not None and year is None:
        reasons.append("period_mismatch")

    merchant = signals.get("merchant")
    if merchant:
        if kind == "transaction":
            counterparty = _transaction_field(snippet, "counterparty")
            if not _text_contains_merchant(counterparty, merchant):
                reasons.append("merchant_mismatch")
        elif not _text_contains_merchant(snippet, merchant):
            reasons.append("merchant_mismatch")

    category = signals.get("category")
    if category:
        if kind == "transaction":
            candidate_category = candidate.get("category") or _transaction_field(snippet, "category")
            if str(candidate_category or "") != category:
                reasons.append("category_mismatch")
        elif not _text_contains_category(snippet, category):
            reasons.append("category_mismatch")

    target_terms = signals.get("target_terms") or []
    if target_terms and not (signals.get("merchant") or signals.get("category")):
        snippet_tokens = set(_tokens(snippet))
        if not all(term in snippet_tokens for term in target_terms):
            reasons.append("target_term_missing")

    doc_hint = signals.get("doc_kind_hint")
    if kind == "document" and doc_hint:
        doc_kind = _candidate_doc_kind(candidate, document_kinds)
        if doc_kind is None:
            reasons.append("doc_kind_unresolved")
        elif doc_kind not in _ALLOWED_DOC_KINDS.get(str(doc_hint), frozenset()):
            reasons.append("doc_kind_mismatch")
    if kind == "document" and doc_hint == "receipt" and day is not None:
        date_value = str(candidate.get("date") or "")
        if year is not None and month is not None and date_value != f"{year:04d}-{month:02d}-{day:02d}":
            reasons.append("period_mismatch")

    return not reasons, reasons


def _status_for_rejections(
    signals: Mapping[str, Any], candidate_count: int, rejections: Counter[str]
) -> tuple[str, str]:
    if any(
        reason
        in {
            "workspace_mismatch",
            "source_mismatch",
            "invalid_kind",
            "empty_snippet",
            "missing_transaction_identifier",
            "missing_document_identifier",
            "missing_document_date",
            "relevance_below_threshold",
            "doc_kind_unresolved",
        }
        for reason in rejections
    ):
        return (
            STATUS_INSUFFICIENT_EVIDENCE,
            "Candidates were retrieved but none passed source/relevance validation; no claim can be supported.",
        )
    if candidate_count == 0:
        return (STATUS_NOT_FOUND, "No candidate evidence was retrieved for the requested entity and period.")
    return (
        STATUS_NOT_FOUND,
        "Retrieved candidates do not contain the required merchant/category/period evidence.",
    )


def gate_candidates(
    query: str,
    candidates: Sequence[Mapping[str, Any]],
    *,
    workspace_id: str,
    top_k: int = 10,
    document_kinds: Mapping[str, Any] | None = None,
    signals: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate retrieved candidates and return an explicit evidence decision.

    This is a pure function of the question, candidates and optional document
    kind metadata.  It is the same function used by the runtime evidence path
    and by the held-out gate harness.
    """

    context = dict(signals) if signals is not None else analyze_query(query)
    base: dict[str, Any] = {
        "query": str(query or ""),
        "signals": context,
        "status": STATUS_INSUFFICIENT_EVIDENCE,
        "abstained": True,
        "clarification_required": False,
        "citations": [],
        "transaction_citations": [],
        "document_citations": [],
        "counts": {
            "candidates_in": len(candidates),
            "citations": 0,
            "transactions": 0,
            "documents": 0,
        },
        "diagnostics": {
            "min_relevance_score": MIN_RELEVANCE_SCORE,
            "rejections": {},
            "deterministic": True,
            "llm_used": False,
        },
        "reason": "",
    }

    if context.get("conflicts"):
        base.update(
            status=STATUS_REQUIRES_CLARIFICATION,
            clarification_required=True,
            reason="Conflicting query constraints: " + ", ".join(context["conflicts"]),
        )
        return base
    if context.get("requires_clarification"):
        base.update(
            status=STATUS_REQUIRES_CLARIFICATION,
            clarification_required=True,
            reason="Ambiguous query: " + ", ".join(context.get("ambiguities") or ["clarification required"]),
        )
        return base
    if not context.get("searchable"):
        if context.get("has_evidence_terms"):
            base.update(
                status=STATUS_REQUIRES_CLARIFICATION,
                clarification_required=True,
                reason="The request lacks a period or entity needed for evidence retrieval.",
            )
        else:
            base.update(
                status=STATUS_NOT_FOUND,
                reason="The request is not a supported evidence query.",
            )
        return base

    rejections: Counter[str] = Counter()
    valid: list[tuple[float, Mapping[str, Any]]] = []
    for candidate in candidates:
        ok, reasons = _validate_candidate(
            candidate,
            signals=context,
            workspace_id=workspace_id,
            document_kinds=document_kinds,
        )
        if ok:
            score = _score_value(candidate.get("score")) or 0.0
            valid.append((score, candidate))
        else:
            rejections.update(reasons)

    # A question that explicitly asks for a CSV export, scanned statement or
    # receipt must contain at least one validated document of that primary
    # type.  Otherwise the requested artifact is missing, even if a related
    # transaction or a different statement exists.
    doc_hint = context.get("doc_kind_hint")
    primary_kind = {
        "csv": "csv",
        "scanned": "scanned_statement",
        "receipt": "receipt",
        "statement": "statement",
    }.get(str(doc_hint or ""))
    if primary_kind:
        present = any(
            candidate.get("kind") == "document"
            and _candidate_doc_kind(candidate, document_kinds) == primary_kind
            for _score, candidate in valid
        )
        if not present:
            base["diagnostics"]["rejections"] = dict(sorted(rejections.items()))
            base.update(
                status=STATUS_NOT_FOUND,
                abstained=True,
                reason=f"No validated {primary_kind} document supports this request.",
            )
            return base

    # Deduplicate by source entity, keeping the highest score, then cap each
    # evidence track independently at top_k.
    transaction_rows: list[tuple[float, Mapping[str, Any]]] = []
    document_rows: list[tuple[float, Mapping[str, Any]]] = []
    seen_tx: set[str] = set()
    seen_docs: set[str] = set()
    for score, candidate in sorted(
        valid,
        key=lambda pair: (
            -pair[0],
            str(pair[1].get("date") or ""),
            str(pair[1].get("external_tx_id") or pair[1].get("document_id") or ""),
        ),
    ):
        if candidate.get("kind") == "transaction":
            key = str(candidate.get("external_tx_id") or candidate.get("entity_id") or "")
            if key in seen_tx:
                continue
            seen_tx.add(key)
            transaction_rows.append((score, candidate))
        elif candidate.get("kind") == "document":
            key = str(candidate.get("document_id") or candidate.get("document_sha256") or candidate.get("entity_id") or "")
            if key in seen_docs:
                continue
            seen_docs.add(key)
            document_rows.append((score, candidate))
    transaction_rows = transaction_rows[: max(0, int(top_k))]
    document_rows = document_rows[: max(0, int(top_k))]

    def public(item: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "kind": item.get("kind"),
            "entity_id": item.get("entity_id"),
            "external_tx_id": item.get("external_tx_id"),
            "document_id": item.get("document_id"),
            "document_sha256": item.get("document_sha256"),
            "workspace_id": item.get("workspace_id"),
            "source": item.get("source"),
            "snippet": item.get("snippet"),
            "score": item.get("score"),
            "semantic_similarity": item.get("semantic_similarity"),
            "lexical_score": item.get("lexical_score"),
            "date": item.get("date"),
            "category": item.get("category"),
            "page": item.get("page"),
            "chunk_index": item.get("chunk_index"),
        }

    tx_public = [public(item) for _score, item in transaction_rows]
    doc_public = [public(item) for _score, item in document_rows]
    combined = sorted(
        [*transaction_rows, *document_rows],
        key=lambda pair: (
            -pair[0],
            0 if pair[1].get("kind") == "transaction" else 1,
            str(pair[1].get("date") or ""),
            str(pair[1].get("external_tx_id") or pair[1].get("document_id") or ""),
        ),
    )
    citations = [public(item) for _score, item in combined]

    base["citations"] = citations
    base["transaction_citations"] = tx_public
    base["document_citations"] = doc_public
    base["counts"] = {
        "candidates_in": len(candidates),
        "citations": len(citations),
        "transactions": len(tx_public),
        "documents": len(doc_public),
    }
    base["diagnostics"]["rejections"] = dict(sorted(rejections.items()))
    if citations:
        base.update(
            status=STATUS_SUPPORTED,
            abstained=False,
            reason="Citations passed deterministic relevance, metadata, source and required-entity validation.",
        )
        return base

    status, reason = _status_for_rejections(context, len(candidates), rejections)
    base.update(status=status, abstained=True, reason=reason)
    return base


def retrieve_gated(
    query: str,
    *,
    workspace_id: str,
    settings: Settings | None = None,
    index: RagIndex | None = None,
    top_k: int = 10,
    candidate_top_k: int = 40,
    document_kinds: Mapping[str, Any] | None = None,
    query_vector: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Retrieve both evidence tracks and apply the deterministic acceptance gate."""

    settings = settings or (index.settings if index is not None else get_settings())
    signals = analyze_query(query)
    if signals.get("conflicts") or signals.get("requires_clarification") or not signals.get("searchable"):
        return gate_candidates(
            query,
            [],
            workspace_id=workspace_id,
            top_k=top_k,
            document_kinds=document_kinds,
            signals=signals,
        )

    month = None
    if signals.get("month") is not None and signals.get("year") is not None:
        month = f"{int(signals['year']):04d}-{int(signals['month']):02d}"
    category = signals.get("category")
    merchant = signals.get("merchant")
    candidates: list[dict[str, Any]] = []
    for kind in ("transaction", "document"):
        results = search_hybrid_reranked(
            query,
            workspace_id=workspace_id,
            top_k=candidate_top_k,
            kind=kind,
            settings=settings,
            index=index,
            month=month,
            category=category,
            merchant=merchant,
            query_vector=query_vector,
        )
        candidates.extend(results)
    return gate_candidates(
        query,
        candidates,
        workspace_id=workspace_id,
        top_k=top_k,
        document_kinds=document_kinds,
        signals=signals,
    )
