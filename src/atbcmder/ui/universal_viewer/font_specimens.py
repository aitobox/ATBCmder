"""Sample texts for judging a font in many scripts, and its spacing of letter pairs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Collection

DEFAULT_PREVIEW_TEXT = "The quick brown fox jumps over the lazy dog 1234567890 敏捷的棕狐跃过懒狗"


@dataclass(frozen=True)
class Specimen:
    """A sample text.  *name* is the name of the language in that language."""

    name: str
    text: str

    def supported_by(self, codepoints: Collection[int]) -> bool:
        """True when the font itself has the letters, so that no other font steps in."""
        return all(ord(char) in codepoints for char in self.text if char.isalpha())


#: Shown under the translated word for kerning.
KERNING = Specimen("", "AVAVA WAVE Tyre Yo To Te Ta Wa We P. F, L’ LT Ty ry r. “A” f) fi ffl 1971 7.4")

SPECIMENS: tuple[Specimen, ...] = (
    Specimen("English", "Sphinx of black quartz, judge my vow. 0123456789"),
    Specimen("Français", "Voix ambiguë d’un cœur qui, au zéphyr, préfère les jattes de kiwis."),
    Specimen("Deutsch", "Zwölf Boxkämpfer jagen Viktor quer über den großen Sylter Deich."),
    Specimen("Polski", "Zażółć gęślą jaźń. Pchnąć w tę łódź jeża lub ośm skrzyń fig."),
    Specimen("Türkçe", "Pijamalı hasta yağız şoföre çabucak güvendi. İIıi"),
    Specimen("Tiếng Việt", "Tất cả mọi người đều được tự do và bình đẳng về nhân phẩm."),
    Specimen("Ελληνικά", "Ξεσκεπάζω την ψυχοφθόρα βδελυγμία."),
    Specimen("Русский", "Съешь же ещё этих мягких французских булок, да выпей чаю."),
    Specimen("Українська", "Чуєш їх, доцю, га? Кумедна ж ти, прощайся без ґольфів!"),
    Specimen("简体中文", "天地玄黄，宇宙洪荒。日月盈昃，辰宿列张。敏捷的棕狐跃过懒狗。"),
    Specimen("繁體中文", "天地玄黃，宇宙洪荒。日月盈昃，辰宿列張。敏捷的棕狐躍過懶狗。"),
    Specimen("日本語", "いろはにほへと ちりぬるを カタカナ 永遠の東京、国際化。"),
    Specimen("한국어", "키스의 고유조건은 입술끼리 만나야 하고 특별한 기술은 필요치 않다."),
    Specimen("العربية", "نص حكيم له سر قاطع وذو شأن عظيم مكتوب على ثوب أخضر."),
    Specimen("עברית", "דג סקרן שט בים מאוכזב ולפתע מצא חברה."),
    Specimen("हिन्दी", "ऋषियों को सताने वाले दुष्ट राक्षसों के राजा रावण का सर्वनाश।"),
    Specimen("ไทย", "เป็นมนุษย์สุดประเสริฐเลิศคุณค่า กว่าบรรดาฝูงสัตว์เดรัจฉาน"),
)
