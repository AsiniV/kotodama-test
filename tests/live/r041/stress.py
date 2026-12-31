"""Development only. Change locations, lettering, size and contact using old source families."""

import base64
import hashlib
import json
import sys
from pathlib import Path

DRAW = """([main, side, x, y, size, alpha, kind]) => {
 const panel=document.createElement("canvas");
 panel.width=panel.height=512;
 const ctx=panel.getContext("2d");
 if(!alpha){ctx.fillStyle="#eadcce";ctx.fillRect(0,0,512,512)}
 ctx.textAlign="center";ctx.textBaseline="middle";
 function icon(g,x,y,w){ctx.font=w+'px "Noto Color Emoji"';ctx.fillText(g,x,y)}
 if(kind==="fragment") icon(main,x,y,size);
 else {
    icon(main,kind==="pair" ? 160 : 256,250,242);
    if(kind==="text"){
      ctx.fillStyle="#522968";ctx.font="bold "+size+"px sans-serif";ctx.fillText(side,x,y)
    } else icon(side,x,y,size);
 }
 return panel.toDataURL("image/png").split(",")[1];
}"""


def generate(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700, exist_ok=False)
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for kind, glyph, side, x, y, size, alpha in [
            ("inset", "🍐", "👩", 449, 411, 40, True),
            ("inset", "🚕", "👨", 58, 243, 80, False),
            ("inset", "🫖", "👩", 283, 54, 46, True),
            ("inset", "🪓", "👸", 89, 433, 34, False),
            ("text", "🍓", "OPEN", 100, 64, 32, False),
            ("text", "🎸", "7B", 460, 261, 38, True),
            ("text", "🪛", "STOP", 385, 430, 50, False),
            ("text", "🪣", "MAP", 180, 95, 20, True),
            ("pair", "🔨", "🍕", 369, 204, 220, False),
            ("pair", "🪑", "🍐", 410, 350, 131, True),
            ("fragment", "🧺", "", 15, 303, 351, False),
            ("fragment", "🎻", "", 299, 7, 333, True),
        ]:
            args = [glyph, side, x, y, size, alpha, kind]
            data = base64.b64decode(page.evaluate(DRAW, args))
            digest = hashlib.sha256(data).hexdigest()
            with (folder / digest).open("xb") as file:
                file.write(data)
            print(json.dumps({"png": digest, "category": kind, "expected": "hold", "split": "stress"}))
        browser.close()


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
