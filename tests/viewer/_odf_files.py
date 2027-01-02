"""Small OpenDocument files for tests, written the way LibreOffice writes them."""
from __future__ import annotations

import zipfile
from pathlib import Path

_NAMES = "".join(f' xmlns:{prefix}="{uri}"' for prefix, uri in (
    ("office", "urn:oasis:names:tc:opendocument:xmlns:office:1.0"),
    ("style", "urn:oasis:names:tc:opendocument:xmlns:style:1.0"),
    ("text", "urn:oasis:names:tc:opendocument:xmlns:text:1.0"),
    ("table", "urn:oasis:names:tc:opendocument:xmlns:table:1.0"),
    ("draw", "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"),
    ("fo", "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"),
    ("svg", "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"),
    ("presentation", "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"),
    ("xlink", "http://www.w3.org/1999/xlink"),
))

STYLES = (
    '<style:style style:name="Heading" style:family="paragraph"><style:text-properties fo:font-weight="bold"/></style:style>'
    '<style:style style:name="Heading_20_1" style:family="paragraph" style:parent-style-name="Heading">'
    '<style:text-properties fo:font-size="18pt" fo:color="#1f4e79"/></style:style>'
)
AUTOMATIC = (
    '<style:style style:name="Centered" style:family="paragraph"><style:paragraph-properties fo:text-align="center"/></style:style>'
    '<style:style style:name="NewPage" style:family="paragraph"><style:paragraph-properties fo:break-before="page"/></style:style>'
    '<style:style style:name="Bold" style:family="text"><style:text-properties fo:font-weight="bold" fo:color="#ff0000"/></style:style>'
    '<style:style style:name="Italic" style:family="text"><style:text-properties fo:font-style="italic" style:text-underline-style="solid"/></style:style>'
    '<style:style style:name="Up" style:family="text"><style:text-properties style:text-position="super 58%"/></style:style>'
    '<style:style style:name="Yellow" style:family="table-cell"><style:table-cell-properties fo:background-color="#ffff00"/></style:style>'
    '<text:list-style style:name="Numbers"><text:list-level-style-number text:level="1" style:num-format="1"/>'
    '<text:list-level-style-bullet text:level="2"/></text:list-style>'
)


def write_odf(path: Path, body: str, *, kind: str = "text", automatic: str = AUTOMATIC, **members: bytes) -> str:
    """Write *body* as the content of a document of *kind*; *members* are pictures in ``Pictures``."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("styles.xml", f"<office:document-styles{_NAMES}><office:styles>{STYLES}</office:styles></office:document-styles>")
        archive.writestr(
            "content.xml",
            f"<office:document-content{_NAMES}><office:automatic-styles>{automatic}</office:automatic-styles>"
            f"<office:body><office:{kind}>{body}</office:{kind}></office:body></office:document-content>")
        for name, data in members.items():
            archive.writestr(f"Pictures/{name}.png", data)
    return str(path)


TEXT_BODY = (
    '<text:sequence-decls><text:sequence-decl text:name="Table"/></text:sequence-decls>'
    '<text:h text:style-name="Heading_20_1" text:outline-level="1">Yearly Report</text:h>'
    '<text:p text:style-name="Centered">Written by <text:span text:style-name="Bold">Ada &lt;b&gt;</text:span> and '
    '<text:span text:style-name="Italic">Grace</text:span>, E=mc<text:span text:style-name="Up">2</text:span>'
    '<text:s text:c="3"/>end<text:line-break/>next'
    '<text:note text:note-class="footnote"><text:note-citation>1</text:note-citation><text:note-body>'
    '<text:p>A foot note.</text:p></text:note-body></text:note></text:p>'
    '<text:list text:style-name="Numbers"><text:list-item><text:p>First</text:p><text:list><text:list-item>'
    '<text:p>Inner</text:p></text:list-item></text:list></text:list-item><text:list-item><text:p>Second</text:p></text:list-item></text:list>'
    '<text:section text:name="S"><table:table><table:table-column table:number-columns-repeated="3"/>'
    '<table:table-header-rows><table:table-row><table:table-cell><text:p>City</text:p></table:table-cell>'
    '<table:table-cell table:number-columns-spanned="2"><text:p>Sales</text:p></table:table-cell><table:covered-table-cell/>'
    '</table:table-row></table:table-header-rows><table:table-row><table:table-cell table:style-name="Yellow"><text:p>Oslo</text:p></table:table-cell>'
    '<table:table-cell table:number-columns-repeated="2"><text:p>7</text:p></table:table-cell></table:table-row></table:table></text:section>'
    '<text:p><text:a xlink:href="https://example.com/?a=1&amp;b=2">site</text:a> <text:a xlink:href="javascript:alert(1)">bad</text:a></text:p>'
    '<text:p text:style-name="NewPage">Chapter two</text:p>'
    '<text:p><draw:frame svg:width="5cm"><draw:image xlink:href="Pictures/dot.png"/></draw:frame>'
    '<draw:frame><draw:image xlink:href="../../etc/passwd.png"/></draw:frame></text:p>'
)


def _frame(x: int, width: int, inner: str, attributes: str = "") -> str:
    return (f'<draw:frame svg:x="{x}cm" svg:y="5cm" svg:width="{width}cm" svg:height="8cm"{attributes}>'
            f"<draw:text-box>{inner}</draw:text-box></draw:frame>")


SLIDES_BODY = (
    '<draw:page draw:name="page1"><draw:frame presentation:class="title" svg:y="1cm" svg:height="2cm"><draw:text-box>'
    '<text:p>Plans &amp; Goals</text:p></draw:text-box></draw:frame>'
    + _frame(15, 10, '<text:p>Right column</text:p>')
    + _frame(1, 12, '<text:list text:style-name="Numbers"><text:list-item><text:p>Left '
                    '<text:span text:style-name="Bold">column</text:span></text:p></text:list-item></text:list>')
    + _frame(1, 3, '<text:p>Page footer</text:p>', ' presentation:class="footer"')
    + '<draw:g><draw:custom-shape svg:x="2cm" svg:y="15cm" svg:width="4cm" svg:height="2cm"><text:p>Box below</text:p></draw:custom-shape></draw:g>'
    '<presentation:notes><draw:frame><draw:text-box><text:p>Say hello.</text:p></draw:text-box></draw:frame></presentation:notes></draw:page>'
    '<draw:page draw:name="Only a name"/>'
)
