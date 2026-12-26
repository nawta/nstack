"""Whether a text holds anything that a person can see."""
import unicodedata

# Characters that Unicode counts as letters or signs and that show as nothing.
BLANK = "\u115f\u1160\u3164\uffa0\u2800"


def visible(text):
    return any(unicodedata.category(char)[0] in "LNPS" and char not in BLANK for char in text)
