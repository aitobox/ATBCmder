"""Hypothesis strategies shared by property tests across domains.

Plain ``st.text()`` draws code points almost uniformly, so the characters that break
number parsing (the 128 that ``str.isdigit()`` accepts and ``int()`` rejects, such as
``²`` and ``①``) turn up about once in 9,000 characters. These strategies mix them in on
purpose, next to ASCII and non-ASCII decimal digits, so a property meets them every run.
"""

from hypothesis import strategies as st

#: ASCII digits, Arabic-Indic and N'Ko decimal digits (int() accepts them), and
#: superscript, subscript and circled digits (isdigit() is true, int() raises).
DIGITISH = "0123456789٣߁" "²³¹⁰₂①⑩"


def digitish_text(*, exclude: str = "", **kwargs) -> st.SearchStrategy[str]:
    """Any text, with digits and digit look-alikes drawn about half the time."""
    alphabet = st.one_of(
        st.characters(blacklist_categories=("Cs",), blacklist_characters=exclude),
        st.sampled_from([c for c in DIGITISH if c not in exclude]),
    )
    return st.text(alphabet=alphabet, **kwargs)
