"""Readable HTML for LaTeX formulas, without a browser engine or a math library.

The result uses Unicode symbols with superscripts and subscripts, which covers
what README files and notebooks usually contain.  It is an approximation: a
fraction becomes ``(a + b)/c`` and a matrix ``[a  b; c  d]``.  Commands that are
not known stay in the text as they were written.
"""
from __future__ import annotations

import html
import re
from typing import Optional

#: Longer formulas are shown as their source.
MAX_FORMULA_CHARS = 20_000
MAX_DEPTH = 40

_SYMBOLS: dict[str, str] = dict(
    alpha="α", beta="β", gamma="γ", delta="δ", epsilon="ϵ", varepsilon="ε", zeta="ζ", eta="η",
    theta="θ", vartheta="ϑ", iota="ι", kappa="κ", mu="μ", nu="ν", xi="ξ", pi="π", varpi="ϖ",
    rho="ρ", varrho="ϱ", sigma="σ", varsigma="ς", tau="τ", upsilon="υ", phi="ϕ", varphi="φ",
    chi="χ", psi="ψ", omega="ω", Gamma="Γ", Delta="Δ", Theta="Θ", Lambda="Λ", Xi="Ξ", Pi="Π",
    Sigma="Σ", Upsilon="Υ", Phi="Φ", Psi="Ψ", Omega="Ω", sum="∑", prod="∏", coprod="∐",
    int="∫", iint="∬", iiint="∭", oint="∮", partial="∂", nabla="∇", infty="∞", hbar="ℏ",
    ell="ℓ", Re="ℜ", Im="ℑ", aleph="ℵ", emptyset="∅", varnothing="∅", forall="∀", exists="∃",
    nexists="∄", neg="¬", lnot="¬", times="×", cdot="·", div="÷", pm="±", mp="∓", ast="∗",
    star="⋆", circ="∘", bullet="•", oplus="⊕", ominus="⊖", otimes="⊗", odot="⊙", dagger="†",
    cap="∩", cup="∪", setminus="∖", wedge="∧", land="∧", vee="∨", lor="∨", leq="≤", le="≤",
    geq="≥", ge="≥", neq="≠", ne="≠", ll="≪", gg="≫", approx="≈", equiv="≡", cong="≅",
    sim="∼", simeq="≃", propto="∝", subset="⊂", supset="⊃", subseteq="⊆", supseteq="⊇",
    notin="∉", ni="∋", mid="|", parallel="∥", perp="⊥", to="→", rightarrow="→", leftarrow="←",
    gets="←", leftrightarrow="↔", Rightarrow="⇒", Leftarrow="⇐", Leftrightarrow="⇔",
    implies="⟹", iff="⟺", mapsto="↦", longrightarrow="⟶", uparrow="↑", downarrow="↓",
    langle="⟨", rangle="⟩", lfloor="⌊", rfloor="⌋", lceil="⌈", rceil="⌉", lvert="|", rvert="|",
    lVert="‖", rVert="‖", Vert="‖", vert="|", ldots="…", dots="…", cdots="⋯", vdots="⋮",
    ddots="⋱", prime="′", angle="∠", triangle="△", therefore="∴", because="∵", checkmark="✓",
    degree="°", lbrace="{", rbrace="}", models="⊨", vdash="⊢", top="⊤", bot="⊥",
)
_SYMBOLS["in"] = "∈"
_SYMBOLS["lambda"] = "λ"
_FUNCTIONS = frozenset(
    "sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln lg exp lim limsup liminf "
    "max min sup inf arg argmax argmin det dim ker deg gcd Pr mod bmod".split()
)
_SPACES = {
    ",": " ", ":": " ", ";": " ", " ": " ", "quad": "\u2003", "qquad": "\u2003\u2003", "!": "",
    "enspace": "\u2002", "thinspace": " ",
}
_ACCENTS = dict(
    hat="\u0302", widehat="\u0302", bar="\u0304", overline="\u0305", vec="\u20d7", dot="\u0307",
    ddot="\u0308", tilde="\u0303", widetilde="\u0303", check="\u030c", underline="\u0332",
)
_DOUBLE_STRUCK = {"R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ", "P": "ℙ", "H": "ℍ", "E": "𝔼", "1": "𝟙"}
_UPRIGHT = frozenset({"text", "textrm", "mathrm", "operatorname", "mbox", "textnormal", "mathsf", "mathtt", "texttt"})
_BOLD = frozenset({"mathbf", "textbf", "boldsymbol", "bm", "pmb"})
_SAME = frozenset({"mathcal", "mathscr", "mathfrak", "mathit", "textit", "emph", "boxed", "displaystyle"})
_IGNORED = frozenset({
    "left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "displaystyle",
    "textstyle", "limits", "nolimits", "nonumber", "notag", "scriptstyle",
})
_BRACKETS = {"pmatrix": "()", "bmatrix": "[]", "vmatrix": "||", "Vmatrix": "‖‖", "Bmatrix": "{}", "matrix": "[]",
             "smallmatrix": "[]", "array": "[]"}

_TOKEN_RE = re.compile(r"\\[a-zA-Z]+\*?|\\.|[{}^_&~]|[a-zA-Z]+|\s+|.", re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_SIMPLE_RE = re.compile(r"^(?:[\d.]+|.[\u0300-\u036f\u20d7]?)$")


def latex_to_html(source: str) -> str:
    """Safe inline HTML for the formula *source* (given without its delimiters)."""
    if len(source) <= MAX_FORMULA_CHARS:
        try:
            return _Converter(source).convert()
        except RecursionError:
            pass
    return html.escape(source)


class _Converter:
    def __init__(self, source: str) -> None:
        self._tokens = _TOKEN_RE.findall(source.strip())
        self._pos = 0
        self._depth = 0

    def convert(self) -> str:
        out = []
        while self._pos < len(self._tokens):
            out.append(self._run())
            if self._pos < len(self._tokens):  # an unmatched closing brace
                self._pos += 1
        return re.sub(r" {2,}", " ", "".join(out)).strip(" ")

    def _peek(self) -> str:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else ""

    def _skip_space(self) -> None:
        while self._peek().isspace():
            self._pos += 1

    def _run(self, stop: Optional[str] = None) -> str:
        """Everything up to the closing brace, or up to the token *stop*."""
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise RecursionError
        out = []
        while self._pos < len(self._tokens):
            token = self._tokens[self._pos]
            if token == "}" or token == stop:
                break
            out.append(self._atom())
        self._depth -= 1
        return "".join(out)

    def _argument(self) -> str:
        """The next group or single token."""
        self._skip_space()
        token = self._peek()
        if not token or token == "}":
            return ""
        if token == "{":
            self._pos += 1
            inner = self._run()
            self._pos += 1
            return inner
        if token.isalpha() and len(token) > 1:  # x^ab raises only the a
            self._tokens[self._pos] = token[1:]
            return f"<i>{token[0]}</i>"
        return self._atom()

    def _raw_argument(self) -> str:
        """The source text of the next group, for names and plain text."""
        self._skip_space()
        if self._peek() != "{":
            return _TAG_RE.sub("", self._argument())
        self._pos += 1
        depth, parts = 1, []
        while self._pos < len(self._tokens):
            token = self._tokens[self._pos]
            self._pos += 1
            depth += (token == "{") - (token == "}")
            if depth == 0:
                break
            parts.append(token)
        return "".join(parts)

    def _atom(self) -> str:
        token = self._tokens[self._pos]
        self._pos += 1
        if token == "{":
            inner = self._run()
            self._pos += 1
            return inner
        if token in "^_":
            tag = "sup" if token == "^" else "sub"
            return f"<{tag}>{self._argument()}</{tag}>"
        if token.isspace() or token == "~":
            return " "
        if token == "&":
            return "\u2003"
        if token == "'":
            return "′"
        if token == "-":
            return "−"
        if not token.startswith("\\"):
            return f"<i>{token}</i>" if token.isascii() and token.isalpha() else html.escape(token)
        return self._command(token[1:].rstrip("*") or "*")

    def _command(self, name: str) -> str:
        if name == "\\":
            return "<br>"
        if name in _SPACES:
            return _SPACES[name]
        if name in _SYMBOLS:
            return html.escape(_SYMBOLS[name])
        if name in _FUNCTIONS:
            return f"{name} " if self._peek()[:1].isalnum() else name
        if name in _IGNORED:
            if name in ("left", "right") and self._peek() == ".":
                self._pos += 1
            return ""
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            return f"{_grouped(self._argument())}/{_grouped(self._argument())}"
        if name in ("binom", "dbinom", "tbinom"):
            top, bottom = self._argument(), self._argument()
            return f"C({top}, {bottom})"
        if name == "sqrt":
            degree = ""
            if self._peek() == "[":
                self._pos += 1
                degree = f"<sup>{self._run(stop=']')}</sup>"
                self._pos += 1
            return f"{degree}√{_grouped(self._argument())}"
        if name in _ACCENTS:
            inner = self._argument()
            plain = _TAG_RE.sub("", inner)
            return f"<i>{plain}{_ACCENTS[name]}</i>" if len(plain) == 1 else _grouped(inner) + _ACCENTS[name]
        if name in _UPRIGHT:
            return html.escape(self._raw_argument())
        if name in _BOLD:
            return f"<b>{self._argument()}</b>"
        if name == "mathbb":
            return "".join(_DOUBLE_STRUCK.get(char, html.escape(char)) for char in self._raw_argument())
        if name in _SAME:
            return self._argument()
        if name == "begin":
            return self._environment(self._raw_argument().rstrip("*"))
        if name in ("end", "label", "tag"):
            self._raw_argument()
            return ""
        return html.escape(name if not name.isalpha() else f"\\{name}")

    def _environment(self, name: str) -> str:
        if name == "array" and self._peek() == "{":
            self._raw_argument()  # the column layout
        inner = self._run(stop="\\end")
        if self._peek() == "\\end":
            self._pos += 1
            self._raw_argument()
        brackets = _BRACKETS.get(name)
        rows = [row.strip(" \u2003") for row in inner.split("<br>")]
        rows = [row for row in rows if row]
        if brackets:
            return brackets[0] + "; ".join(rows) + brackets[1]
        return ("{ " if name == "cases" else "") + "<br>".join(rows)


def _grouped(inner: str) -> str:
    """*inner* in parentheses, unless it is a single name or number."""
    return inner if _SIMPLE_RE.match(_TAG_RE.sub("", inner)) else f"({inner})"
