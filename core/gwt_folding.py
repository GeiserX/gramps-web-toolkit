"""Punctuation-preserving text folds shared by the standalone tools.

These are separate rules. Normalization form, mark removal, whitespace and the
order of casing affect matches. None of them is the ledger's stored-key rule.
"""
import re
import unicodedata


def casefold_spaces(text):
    text = unicodedata.normalize('NFD', (text or '').casefold())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def upper_spaces(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip().upper()


def lower_spaces(s):
    # drop the accent marks only: 'Ángel' matches 'Angel', and a Cyrillic or Greek name keeps its letters
    s = ''.join(c for c in unicodedata.normalize('NFKD', s or '') if not unicodedata.combining(c)).lower()
    return ' '.join(s.split())


def lower_trimmed(text):
    text = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in text if not unicodedata.combining(c)).lower().strip()


def lower_plain(text):
    text = unicodedata.normalize('NFD', (text or '').lower())
    return ''.join(c for c in text if unicodedata.category(c) != 'Mn')


def lower_name(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
