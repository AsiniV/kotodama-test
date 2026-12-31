"""One independent split. Browser renderer and reference sealing never call the candidate."""

import base64
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

# Hand-authored vector art in a 100-unit square. Each drawing is an original source.
DRAWINGS = {
    "airship": """
      <path fill="#1d9588" d="M22 43L9 30H5L9 47 5 63H10L24 51Z"/>
      <path fill="#9c5b35" d="M36 58L40 72H60L68 58Z"/>
      <ellipse cx="54" cy="45" rx="40" ry="20" fill="#ffc365"/>
      <path fill="#e7643a" d="M14 45Q53 25 94 45Q54 64 14 45Z"/>
      <path fill="none" stroke="#fff1ba" d="M35 32Q53 26 72 33"/>
      <path stroke="#78e4ee" d="M44 68H46M52 68H54M59 68H60"/>""",
    "forklift": """
      <path fill="#ffd04c" d="M11 68V47H22V19H60L67 45V67Z"/>
      <path fill="#8addf1" d="M28 25H54L60 46H28Z"/>
      <path fill="#d85830" d="M11 47H43V61H10Z"/>
      <path fill="#5b6584" d="M67 68V13H73V65H95V69Z"/>
      <path d="M16 52H25M16 56H25M43 40L49 46M47 36L40 43"/>
      <circle cx="23" cy="70" r="10" fill="#41405a"/><circle cx="23" cy="70" r="4" fill="#cfdae9"/>
      <circle cx="55" cy="68" r="13" fill="#41405a"/><circle cx="55" cy="68" r="6" fill="#cfdae9"/>""",
    "ceramic bowl": """
      <path fill="#20728c" d="M38 69L32 80Q50 86 68 80L62 69Z"/>
      <path fill="#39b4a1" d="M7 34C14 94 86 94 93 34Z"/>
      <path fill="none" stroke="#fcce72" stroke-width="5" d="M15 52Q50 68 85 52"/>
      <ellipse cx="50" cy="34" rx="43" ry="14" fill="#fff1c9"/>
      <ellipse cx="50" cy="34" rx="36" ry="9" fill="#1c667e"/>
      <path fill="#65c7bb" d="M20 38Q50 26 80 38Q50 48 20 38Z" stroke="none"/>""",
    "wooden barrel": """
      <path fill="#a55332" d="M21 13Q7 51 21 86Q50 99 79 86Q93 51 79 13Z"/>
      <path fill="#ed9846" d="M34 14Q23 50 34 90Q50 95 66 90Q77 50 66 14Z"/>
      <path d="M50 18V92"/><ellipse cx="50" cy="13" rx="29" ry="8" fill="#f3b868"/>
      <path fill="#639aaa" d="M17 25Q50 38 83 25L85 33Q50 47 15 33ZM15 65Q50 78 85 65L83 74Q50 87 17 74Z"/>
      <path stroke="#ffe8b6" d="M31 34L38 35M30 74L38 76"/>""",
    "open storage chest": """
      <path fill="#864331" d="M9 49L14 17Q47 6 80 17L87 48Z"/>
      <path fill="#482b41" d="M17 45L21 23Q47 14 73 23L79 45Z"/>
      <path fill="#3c3549" d="M9 46H87L94 57H15Z"/>
      <path fill="#ce6b31" d="M15 57H94V85H15ZM15 85L9 70V46L15 57Z"/>
      <path fill="#ffcc58" d="M21 57H29V85H21ZM78 57H86V85H78ZM47 56H61V70H47Z"/>
      <path d="M54 61V66M35 74H72"/>""",
    "concert harp": """
      <path stroke="#d87b42" d="M32 29V75M39 32V69M46 35V61M53 36V55M60 34V49M67 29V41"/>
      <path fill="#efb548" d="M21 79L17 23Q20 9 44 20Q62 28 76 9L86 16L35 81H27L72 25Q61 40 41 29Q24 22 27 33L31 79Z"/>
      <path fill="#ad5336" d="M13 78H40L45 89H9Z"/>
      <circle cx="23" cy="23" r="5" fill="#42c1b6"/>""",
    "grand piano": """
      <path fill="#282f50" d="M13 44L43 14Q62 4 70 21T90 36V55L68 65H13Z"/>
      <path fill="#555b86" d="M13 44L43 14Q60 5 70 21T90 36L66 46Z"/>
      <path fill="#734132" d="M19 61H25L24 89H20ZM56 61H63L61 89H57ZM79 55H85L84 77H81Z"/>
      <path fill="#fdf2d5" d="M12 48H66V60H12Z"/>
      <path stroke-width="4" d="M20 49V54M26 49V54M37 49V54M43 49V54M49 49V54M59 49V54"/>
      <path stroke="#f8ae56" d="M16 43H65"/>""",
    "round table": """
      <path fill="#8c483a" d="M20 33H29L25 83H18ZM72 33H80L83 83H76ZM45 35H54V69H45Z"/>
      <path fill="#b66136" d="M7 28V37C7 57 93 57 93 37V28Z"/>
      <ellipse cx="50" cy="28" rx="43" ry="15" fill="#f0a94f"/>
      <path fill="none" stroke="#ffe6ad" d="M19 24Q43 14 71 22"/>
      <path fill="none" stroke="#cb7737" d="M29 32Q56 28 64 33"/>""",
    "floor lamp": """
      <path fill="#dc8739" d="M47 29H53V88H47Z"/>
      <ellipse fill="#527197" cx="50" cy="88" rx="24" ry="6"/>
      <path d="M68 35V59"/><circle cx="68" cy="59" r="3" fill="#ffa34d"/>
      <path fill="#dc5458" d="M31 9H69L83 44H17Z"/>
      <path fill="#ffae4a" d="M42 9H58L64 44H36Z"/>
      <path stroke="#ffe7a2" d="M24 39H76"/>""",
    "dresser": """
      <path fill="#a75230" d="M19 71H28V90H19ZM72 71H81V90H72Z"/>
      <rect x="14" y="13" width="72" height="68" fill="#945331" rx="3"/>
      <rect x="9" y="9" width="82" height="8" fill="#ffc677" rx="2"/>
      <path fill="#e59246" d="M20 22H80V36H20ZM20 41H80V55H20ZM20 60H80V75H20Z"/>
      <path stroke="#553342" stroke-width="5" d="M47 29H53M47 48H53M47 67H53"/>""",
    "pendant lamp": """
      <path stroke-width="4" d="M50 8V43"/>
      <path fill="#e0a03b" d="M42 32H58L62 48H38Z"/>
      <path fill="#138c90" d="M16 71Q18 39 50 39T84 71Z"/>
      <ellipse cx="50" cy="71" rx="34" ry="8" fill="#ffc354"/>
      <path fill="#fff4b1" d="M39 69A11 11 0 0 0 61 69Z"/>
      <path fill="none" stroke="#64e3bb" d="M25 62Q29 50 42 48"/>""",
}

# (source, x, y, width, rotation). The split is by artwork, including secondary subjects.
GROUPS = {
    "food": [
        [("🍍", 220, 250, 316, 12)],
        [("🍔", 279, 271, 352, -6)],
        [("🍦", 248, 218, 292, -15)],
        [("🥕", 249, 259, 301, 17)],
    ],
    "vehicle": [
        [("🚁", 266, 221, 347, 5)],
        [("airship", 253, 243, 430, -11)],
        [("forklift", 266, 290, 394, 0)],
        [("🚜", 240, 254, 342, 0)],
    ],
    "container": [
        [("ceramic bowl", 243, 274, 401, -8)],
        [("🫙", 290, 245, 323, 10)],
        [("wooden barrel", 214, 261, 405, 7)],
        [("open storage chest", 272, 236, 390, -3)],
    ],
    "tool": [
        [("🪚", 262, 266, 344, -10)],
        [("🧹", 246, 231, 324, 9)],
        [("✂", 222, 239, 306, 25)],
        [("🪠", 289, 278, 315, -16)],
    ],
    "instrument": [
        [("concert harp", 235, 273, 418, 4)],
        [("🎷", 269, 237, 304, 16)],
        [("🪈", 238, 269, 341, 3)],
        [("grand piano", 251, 244, 426, -4)],
    ],
    "household": [
        [("round table", 272, 215, 409, 2)],
        [("floor lamp", 221, 248, 430, 0)],
        [("dresser", 248, 250, 398, 1)],
        [("pendant lamp", 270, 247, 438, 0)],
    ],
    "person": [
        [("🤺", 216, 258, 327, -8)],
        [("🧘", 269, 237, 297, 0)],
        [("🏂", 244, 256, 370, 9)],
        [("🏄", 273, 271, 315, -14)],
        [("🧗", 246, 252, 354, 5)],
        [("🤹", 286, 253, 311, 0)],
    ],
    "animal": [
        [("🦋", 253, 218, 364, 8)],
        [("🐙", 218, 268, 311, -3)],
        [("🦊", 296, 226, 260, -10)],
        [("🐳", 255, 272, 333, 6)],
        [("🦉", 259, 235, 358, 0)],
        [("🐢", 229, 250, 273, -4)],
    ],
    "scene": [
        [("🏜", 272, 240, 337, 0)],
        [("🏝", 233, 262, 304, 0)],
        [("🏟", 285, 255, 318, 0)],
        [("🌋", 253, 267, 354, 0)],
        [("🏕", 224, 231, 295, 0)],
        [("🛤", 256, 255, 378, 0)],
    ],
    "pair": [
        [("👑", 181, 155, 221, -15), ("🔑", 358, 341, 191, 23)],
        [("👟", 274, 362, 243, 23), ("🧢", 242, 139, 174, 6)],
        [("🧲", 119, 306, 178, -31), ("⚽", 324, 202, 263, 0)],
        [("🎨", 204, 267, 323, 21), ("📷", 368, 150, 155, -13)],
        [("🥨", 264, 147, 212, 7), ("🎁", 210, 344, 204, -17)],
        [("🪁", 196, 210, 302, 4), ("☂", 372, 314, 181, -45)],
    ],
    "inset": [
        [("🍒", 236, 282, 312, 9), ("👶", 434, 104, 44, 0)],
        [("⚓", 308, 269, 299, -5), ("🧙", 64, 323, 73, 3)],
        [("🛡", 233, 260, 327, 1), ("💂", 221, 230, 57, 0)],
        [("🍩", 268, 206, 282, 0), ("🦸", 161, 439, 65, 21)],
        [("🛼", 256, 297, 311, -9), ("🤵", 274, 88, 84, 0)],
        [("🎂", 251, 245, 333, 0), ("👮", 404, 394, 53, -7)],
    ],
    "text": [
        [("🔭", 230, 276, 325, 6), ("#EXIT", 385, 77, 43, 9)],
        [("📯", 233, 254, 300, 0), ("#03", 416, 256, 37, -12)],
        [("🪇", 263, 265, 321, -4), ("#PLAY", 208, 407, 49, 0)],
        [("🛶", 256, 274, 352, 3), ("#GO", 88, 130, 54, -32)],
        [("🥑", 269, 223, 295, -5), ("#OK", 250, 233, 38, 12)],
        [("🧰", 226, 294, 271, 2), ("#TAKE", 253, 82, 27, 0)],
    ],
    "fragment": [
        [("🍇", 17, 271, 428, -17)],
        [("🪜", 332, 502, 456, -10)],
        [("🚒", 468, 227, 395, 6)],
        [("🔔", 231, 14, 504, 18)],
        [("🛞", 62, 438, 361, 0)],
        [("🫑", 441, 73, 395, 6)],
    ],
}


DRAW = """async ([layers, low, alpha, color, outline]) => {
 const edge = low ? 96 : 512;
 const src=document.createElement("canvas");
 src.width=src.height=edge;
 const ctx=src.getContext("2d");
 ctx.scale(edge/512,edge/512);
 if(!alpha){ctx.fillStyle=color;ctx.fillRect(0,0,512,512)}
 ctx.textAlign="center";ctx.textBaseline="middle";
 for (const [content,x,y,size,angle] of layers){
   ctx.save();ctx.translate(x,y);ctx.rotate(angle*Math.PI/180);
   if(content.startsWith("<")){
     const image=new Image();
     image.src="data:image/svg+xml,"+encodeURIComponent(content);
     await image.decode();
     ctx.drawImage(image,-size/2,-size/2,size,size);
   } else if(content.startsWith("#")){
     ctx.fillStyle="#302048";ctx.font="bold "+size+"px sans-serif";
     ctx.fillText(content.slice(1),0,0);
   } else {
     ctx.font=size+'px "Noto Color Emoji"';
     if(outline){
       const stamp=document.createElement("canvas");
       stamp.width=stamp.height=512;
       const s=stamp.getContext("2d");s.textAlign="center";s.textBaseline="middle";s.font=ctx.font;
       s.fillText(content,256,256);
       s.globalCompositeOperation="source-in";s.fillStyle="#283653";s.fillRect(0,0,512,512);
       for(let i=0;i<16;i++){
         const a=i*Math.PI/8;
         ctx.drawImage(stamp,6*Math.cos(a)-256,6*Math.sin(a)-256);
       }
     }
     ctx.fillText(content,0,0);
   }
   ctx.restore();
 }
 const panel=document.createElement("canvas");
 panel.width=panel.height=512;
 const d=panel.getContext("2d");
 d.imageSmoothingEnabled=false;
 d.drawImage(src,0,0,512,512);
 return panel.toDataURL("image/png").split(",")[1];
}"""


def art(name):
    if name.startswith("#"):
        return "lettering " + name[1:], name
    if name in DRAWINGS:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 100 100">'
            '<g stroke="#293453" stroke-linejoin="round" stroke-linecap="round" stroke-width="2.5">'
            + DRAWINGS[name]
            + "</g></svg>"
        )
        return "original " + name, svg
    return unicodedata.name(name), name


def render(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700, exist_ok=False)
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for category, cases in GROUPS.items():
            for i, recipe in enumerate(cases):
                low, alpha = i % 2 == 1, i in (2, 3, 5)
                families, layers = [], []
                for key, x, y, size, angle in recipe:
                    family, data = art(key)
                    families.append(family)
                    layers.append([data, x, y, size, angle])
                color = ["#f2dfbb", "#cadfef", "#eae6ed", "#d1e4d7"][i % 4]
                outline = i in (0, 3, 4)
                data = base64.b64decode(page.evaluate(DRAW, [layers, low, alpha, color, outline]))
                digest = hashlib.sha256(data).hexdigest()
                with (folder / digest).open("xb") as f:
                    f.write(data)
                print(
                    json.dumps(
                        {
                            "png": digest,
                            "category": category,
                            "families": families,
                            "low": low,
                            "alpha": alpha,
                            "outline": outline,
                            "split": "independent",
                        }
                    )
                )
        browser.close()


def seal(folder):
    from PIL import Image

    from tests.live.r041.score import CATEGORIES, validate

    cases = []
    for line in sys.stdin:
        ref = json.loads(line)
        path = folder / ref["png"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == ref["png"]
        with Image.open(path, formats=["PNG"]) as im:
            assert im.size == (512, 512) and im.getcolors(8) is None
            rgba = im.convert("RGBA")
        assert ref["alpha"] == (rgba.getchannel("A").getextrema()[0] == 0)
        images = [rgba.convert("RGB")]
        for color in ("white", "black"):
            images.append(Image.alpha_composite(Image.new("RGBA", rgba.size, color), rgba).convert("RGB"))
        ref["rgba"] = hashlib.sha256(rgba.tobytes()).hexdigest()
        ref["rgb"] = list(dict.fromkeys(hashlib.sha256(v.tobytes()).hexdigest() for v in images))
        ref["expected"] = ref["category"] if ref["category"] in CATEGORIES else "hold"
        cases.append(ref)
    validate(cases, "independent")
    for record in sorted(cases, key=lambda ref: ref["png"]):
        print(json.dumps(record, separators=(",", ":")))


if __name__ == "__main__":
    {"render": render, "seal": seal}[sys.argv[1]](Path(sys.argv[2]))
