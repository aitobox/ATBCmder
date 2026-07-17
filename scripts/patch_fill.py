with open('scripts/fill_translations.py', 'r') as f:
    content = f.read()

import_block = """from scripts.pl_pl_extra import _PL_PL_EXTRA
from scripts.hu_hu_extra import _HU_HU_EXTRA

_PL.update(_PL_PL_EXTRA)
_HU.update(_HU_HU_EXTRA)

"""

if '_PL.update(_PL_PL_EXTRA)' not in content:
    content = content.replace('def _get_lang_translations', import_block + 'def _get_lang_translations')

with open('scripts/fill_translations.py', 'w') as f:
    f.write(content)
