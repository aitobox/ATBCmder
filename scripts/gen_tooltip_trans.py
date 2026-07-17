import sys
import os

sys.path.insert(0, os.path.abspath('src'))
sys.path.insert(0, os.path.abspath('scripts'))
from atbcmder.core.commands import get_registry
from translate_hotkeys import translate

def main():
    registry = get_registry()
    out = "{\n"
    
    for cmd_id in registry.list_all():
        cmd_info = registry.get_info(cmd_id)
        if cmd_info and cmd_info.description:
            desc = cmd_info.description
            translated = translate(desc)
            desc_esc = desc.replace('"', '\\"')
            trans_esc = translated.replace('"', '\\"')
            out += f'    "{desc_esc}": "{trans_esc}",\n'
            
    out += "}\n"
    
    with open("scripts/zh_cn_extra5.py", "w", encoding="utf-8") as f:
        f.write("_ZH_CN_EXTRA5 = " + out)
        
    print("Generated zh_cn_extra5.py")

if __name__ == "__main__":
    main()
