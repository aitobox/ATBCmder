import os
import sys
import json
import re
import urllib.request
import urllib.parse
from time import sleep

sys.path.insert(0, os.path.abspath('src'))
from scripts.mine_translations import parse_po, render_po


# Mapping from our locale names to Google Translate locale codes
GTRANS_LANG_MAP = {
    'ar': 'ar',
    'be': 'be',
    'bg': 'bg',
    'ca': 'ca',
    'cs': 'cs',
    'da': 'da',
    'de': 'de',
    'el': 'el',
    'es': 'es',
    'fr': 'fr',
    'hr': 'hr',
    'hu': 'hu',
    'it': 'it',
    'ja': 'ja',
    'ko': 'ko',
    'nb': 'no',
    'nl': 'nl',
    'nn': 'no',
    'pl': 'pl',
    'pt': 'pt',
    'pt_BR': 'pt',
    'ro': 'ro',
    'ru': 'ru',
    'sk': 'sk',
    'sl': 'sl',
    'sr': 'sr',
    'sr@latin': 'sr',
    'tr': 'tr',
    'uk': 'uk',
    'zh_CN': 'zh-CN',
    'zh_TW': 'zh-TW',
}

def translate_bulk(texts, lang):
    """Translate a list of strings to target language using Google Translate unofficial API"""
    if not texts:
        return []
    
    # Google Translate has a 5000 character limit per request. We'll join texts with a special separator.
    separator = " \n~|~\n "
    bulk_text = separator.join(texts)
    
    url = "https://translate.googleapis.com/translate_a/single"
    params = {
        "client": "gtx",
        "sl": "en",
        "tl": lang,
        "dt": "t",
        "q": bulk_text
    }
    url += "?" + urllib.parse.urlencode(params)
    
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = json.loads(response.read().decode('utf-8'))
            
            # The response is a nested array. The first element contains segments of the translation.
            translated_text = "".join([segment[0] for segment in res_data[0] if segment[0]])
            
            # Split back by our separator (support ascii ~|~ and full-width ～|～)
            translated_parts = [p.strip() for p in re.split(r'\s*(?:~\|~|～\|～)\s*', translated_text) if p.strip()]
            
            # Fallback if split mismatch
            if len(translated_parts) != len(texts):
                print(f"Warning: split mismatch for {lang}. Expected {len(texts)}, got {len(translated_parts)}")
                # If splitting completely failed, do NOT return the unsplit blob
                if len(translated_parts) == 1 and ('~|~' in translated_parts[0] or '～|～' in translated_parts[0]):
                    return [""] * len(texts)
                return translated_parts[:len(texts)] + [""] * (len(texts) - len(translated_parts))
                
            return translated_parts
    except Exception as e:
        print(f"Failed to translate to {lang}: {e}")
        return [""] * len(texts)

def main():
    locale_dir = "src/atbcmder/locale"
    locales = [d for d in os.listdir(locale_dir) if os.path.isdir(os.path.join(locale_dir, d)) and d != "__pycache__"]
    
    for locale in locales:
        po_path = os.path.join(locale_dir, locale, "LC_MESSAGES", "atbcmder.po")
        if not os.path.exists(po_path):
            continue
            
        gt_lang = GTRANS_LANG_MAP.get(locale)
        if not gt_lang:
            continue
            
        print(f"Processing {locale} ({gt_lang})...")
        
        entries = parse_po(po_path)
        
        # We only want to translate empty strings that come from our commands.
        # Actually, let's just translate ALL empty msgstrs!
        to_translate_indices = []
        to_translate_texts = []
        
        for msgid, entry in entries.items():
            if msgid and not entry.msgstr:
                # To avoid hitting limit, maybe batch?
                to_translate_indices.append(msgid)
                to_translate_texts.append(msgid)
                
        if not to_translate_texts:
            print(f"  No missing translations.")
            continue
            
        print(f"  Translating {len(to_translate_texts)} entries...")
        
        # Batch by 100 to avoid URL length / character limits
        batch_size = 50
        translated_texts = []
        for i in range(0, len(to_translate_texts), batch_size):
            batch = to_translate_texts[i:i+batch_size]
            translated_texts.extend(translate_bulk(batch, gt_lang))
            sleep(1) # Be nice to Google
            
        # Update entries
        filled = 0
        for idx, trans in zip(to_translate_indices, translated_texts):
            if trans:
                entries[idx].msgstr = trans
                filled += 1
                
        print(f"  Filled {filled} translations.")
        
        if filled > 0:
            # render_po expects a list, header first
            new_entries = []
            if "" in entries:
                new_entries.append(entries.pop(""))
            for msgid in sorted(entries.keys()):
                new_entries.append(entries[msgid])
                
            po_text = render_po(new_entries, language=locale)
            with open(po_path, "w", encoding="utf-8") as f:
                f.write(po_text)

if __name__ == "__main__":
    main()
