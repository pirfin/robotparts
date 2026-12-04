from __future__ import annotations

import re
import unicodedata
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GLOSSARY_DIR = PROJECT_ROOT / "datos" / "glosario"

_BINARY_EXTS = {
    ".xlsx", ".xls", ".xlsm", ".xlsb", ".pdf", ".doc", ".docx",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico",
    ".zip", ".rar", ".7z", ".exe", ".dll", ".db", ".sqlite",
    ".gdk", ".gbk", ".fdb", ".apk", ".pyc",
}

_cached_sig: tuple[tuple[str, float, int], ...] = ()
_cached_groups: list[tuple[str, ...]] = []


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    without = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9\s\-]", " ", without).strip()


def _is_plain_text_file(path: Path) -> bool:
    if not path.is_file():
        return False
    name_up = path.name.upper()
    if name_up == "LEEME.TXT" or path.name.startswith(("~$", ".")):
        return False
    if path.suffix.lower() in _BINARY_EXTS:
        return False
    try:
        sample = path.read_bytes()[:8192]
    except OSError:
        return False
    if not sample or b"\x00" in sample:
        return False
    printable = sum(1 for b in sample if b in (9, 10, 13) or 32 <= b <= 126 or b >= 128)
    return (printable / len(sample)) >= 0.85


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="ignore")


def _load_groups_from_folder() -> list[tuple[str, ...]]:
    global _cached_sig, _cached_groups
    GLOSSARY_DIR.mkdir(parents=True, exist_ok=True)
    text_files = sorted(p for p in GLOSSARY_DIR.rglob("*") if _is_plain_text_file(p))
    sig = tuple((str(p), p.stat().st_mtime, p.stat().st_size) for p in text_files)
    if sig == _cached_sig and _cached_groups:
        return _cached_groups

    groups: list[tuple[str, ...]] = []
    for path in text_files:
        try:
            content = _decode_text(path.read_bytes())
        except Exception:
            continue
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(("#", "//")):
                continue
            line = re.sub(r"^[\-\*\•\►]+\s*", "", line)
            parts = re.split(r"[,;|\t=:]|->", line)
            terms = tuple(dict.fromkeys(_norm(t) for t in parts if _norm(t)))
            if len(terms) >= 2:
                groups.append(terms)

    _cached_sig = sig
    _cached_groups = groups
    return groups


def reload_glossary() -> int:
    global _cached_sig
    _cached_sig = ()
    return len(_load_groups_from_folder())


def _term_matches_query(term: str, norm_q: str) -> bool:
    if f" {term} " in norm_q:
        return True
    if len(term) >= 4 and term.endswith("s") and f" {term[:-1]} " in norm_q:
        return True
    if len(term) >= 4 and f" {term}s " in norm_q:
        return True
    return False


def expand_slang_terms(query: str) -> list[str]:
    """
    Expands Venezuelan truck slang using all plain-text files inside datos/glosario/.
    Automatically picks up edits without restarting.
    """
    groups = _load_groups_from_folder()
    norm_q = f" {_norm(query)} "
    expansions: list[str] = []
    seen: set[str] = set()

    for group in groups:
        if any(_term_matches_query(term, norm_q) for term in group):
            for alt in group:
                if alt and f" {alt} " not in norm_q and alt not in seen:
                    seen.add(alt)
                    expansions.append(alt)

    return expansions


def expand_token_synonyms(query: str, tokens: list[str]) -> dict[str, list[str]]:
    """
    Maps each query token to its slang synonyms from datos/glosario/.
    Used for precise AND-matching so a synonym only satisfies the token that triggered it.
    """
    groups = _load_groups_from_folder()
    norm_q = f" {_norm(query)} "
    token_syns: dict[str, list[str]] = {t: [] for t in tokens}

    for group in groups:
        # Check which query tokens appear in a matching term of this group
        matched_tokens_in_group: list[str] = []
        for term in group:
            if _term_matches_query(term, norm_q):
                term_words = set(term.split())
                for tok in tokens:
                    if (
                        tok in term_words
                        or (len(tok) > 3 and tok.endswith("s") and tok[:-1] in term_words)
                        or (len(tok) >= 3 and f"{tok}s" in term_words)
                    ):
                        if tok not in matched_tokens_in_group:
                            matched_tokens_in_group.append(tok)
        if not matched_tokens_in_group:
            continue
        for tok in matched_tokens_in_group:
            bucket = token_syns[tok]
            for alt in group:
                if alt and alt != tok and alt not in bucket:
                    bucket.append(alt)

    return token_syns
