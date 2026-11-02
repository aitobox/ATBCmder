"""Platform-specific integrations for ATBCmder."""
import sys

if sys.platform == "darwin":
    from atbcmder.platform.macos_color_tags import (  # noqa: F401
        MACOS_FINDER_TAG_ORDER,
        MACOS_FINDER_TAGS,
        get_canonical_tag_name,
        get_color_tags,
        get_primary_tag,
        localize_tag_name,
    )
