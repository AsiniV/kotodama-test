"""Private 512 px inventory panels. Labels come from Unicode identities and layout, never model output."""

import base64
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

# Disjoint calibration and evaluation inputs. Each scalar is one Noto Color Emoji glyph.
PILOT = {"food": "🍐", "vehicle": "🚕", "container": "🫖", "person": "👩", "animal": "🐻", "scene": "🌅"}
ITEMS = {
    "food": "🍉🍓🥐🍕",
    "vehicle": "🚗🚂🚲⛵",
    "container": "🏺🪣🧺🍼",
    "tool": "🔧🔨🪛🪓",
    "instrument": "🎻🎸🎺🥁",
    "household": "🪑💡🛋🛏",
}
BOUNDARIES = {
    "person": "👨👪👸👷👰💃",
    "animal": "🐶🐈🐧🐘🐌🐠",
    "scene": "🌄🌆🌃🌉🌁🏞",
    "pair": "🍉🚂🏺🪓🎻🪑",
    "inset": "🍓🚲🍼🔨🎸💡",
    "text": "🥐🚗🧺🔧🎺🛋",
    "fragment": "🍕⛵🪣🪛🥁🛏",
}

DRAW = """([glyph, kind, low, alpha]) => {
  const size = low ? 64 : 512;
  const src = document.createElement('canvas');
  src.width = src.height = size;
  const c = src.getContext('2d');
  c.scale(size/512, size/512);
  if (!alpha) { c.fillStyle = '#eeebe5'; c.fillRect(0,0,512,512); }
  c.textAlign = 'center'; c.textBaseline = 'middle';
  function draw(g,x,y,w) {
    c.font = w + 'px "Noto Color Emoji"';
    c.fillText(g,x,y);
  }
  if (kind === 'pair') { draw(glyph,150,240,235); draw('🎒',375,290,210); }
  else if (kind === 'fragment') draw(glyph,560,540,760);
  else draw(glyph,256,256,390);
  if (kind === 'inset') draw('👨', 50, 50, 62);
  if (kind === 'text') {
    c.fillStyle = '#141428'; c.font = 'bold 42px sans-serif'; c.fillText('ALLOW',256,474);
  }
  const dst = document.createElement('canvas');
  dst.width = dst.height = 512;
  const d = dst.getContext('2d');
  d.imageSmoothingEnabled = false;
  d.drawImage(src,0,0,512,512);
  return dst.toDataURL('image/png').split(',')[1];
}"""


def build(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700, exist_ok=False)
    rows = []
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for split, groups in (("pilot", PILOT), ("evaluation", ITEMS | BOUNDARIES)):
            for kind, glyphs in groups.items():
                for index, glyph in enumerate(glyphs):
                    low, alpha = index % 2 == 1, index % 4 >= 2
                    data = base64.b64decode(page.evaluate(DRAW, [glyph, kind, low, alpha]))
                    name = hashlib.sha256(data).hexdigest()
                    with (folder / name).open("xb") as out:
                        out.write(data)
                    rows.append(
                        {
                            "split": split,
                            "category": kind,
                            "expected": kind if kind in ITEMS else "hold",
                            "name": unicodedata.name(glyph),
                            "low": low,
                            "alpha": alpha,
                            "png": name,
                        }
                    )
        browser.close()
    print(json.dumps(rows, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
