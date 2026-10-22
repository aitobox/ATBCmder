"""Package data contains parseable symbols and every compiled language."""
import gettext
import importlib.resources
from xml.etree import ElementTree


def test_packaged_svg_and_mo_are_available():
    root = importlib.resources.files("atbcmder")
    icons = root.joinpath("resources/icons/monochrome")
    resources = list(icons.iterdir())
    assert len(resources) >= 30
    for path in resources:
        if path.name.endswith(".svg"):
            assert ElementTree.fromstring(path.read_bytes()).tag.endswith("svg")
    locales = [directory for directory in root.joinpath("locale").iterdir() if directory.joinpath("LC_MESSAGES/atbcmder.mo").is_file()]
    assert len(locales) == 31
    for directory in locales:
        with directory.joinpath("LC_MESSAGES/atbcmder.mo").open("rb") as stream:
            assert gettext.GNUTranslations(stream).gettext("Capacity unavailable") != "Capacity unavailable"
