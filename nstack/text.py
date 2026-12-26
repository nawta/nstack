"""Whether a text holds anything that a person can see, and whether two texts are the same."""
import hashlib
import unicodedata

# Characters that Unicode counts as letters or signs and that show as nothing.
BLANK = "\u115f\u1160\u3164\uffa0\u2800"


def visible(text):
    return any(unicodedata.category(char)[0] in "LNPS" and char not in BLANK for char in text)


def fingerprint(text):
    """What tells the same text, apart from white space. It is taken before redaction, which can turn two texts into one."""
    return hashlib.sha256(" ".join(text.split()).encode(errors="surrogatepass")).hexdigest()
