"""One pass over an unlabelled list. Put receipts outside the image directory."""

import io
import json
import sys
from contextlib import closing
from pathlib import Path

from PIL import Image

from backend.services import media_policy
from tests.live.r04.evaluate import CONTEXT
from tests.live.r042.trial import Trial, sha


def record(**data):
    print(json.dumps(data, separators=(",", ":")), flush=True)


def evaluate(folder, inputs):
    digests = inputs.read_text().splitlines()
    if not digests or len(set(digests)) != len(digests):
        raise ValueError("empty or duplicated input")
    with closing(Trial()) as trial:
        record(**trial.info, inputs=sha(inputs.read_bytes()))
        for digest in digests:
            try:
                if len(digest) != 64 or bytes.fromhex(digest).hex() != digest:
                    raise ValueError("invalid input key")
                data = (folder / digest).read_bytes()
                if sha(data) != digest:
                    raise ValueError("PNG mismatch")
                with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                    if image.size != (512, 512) or image.is_animated:
                        raise ValueError("unexpected panel")
                    rgba = image.convert("RGBA")
                    if rgba.getcolors(1) is not None:
                        raise ValueError("blank input")
                record(**trial.measure(rgba.tobytes(), digest, CONTEXT, media_policy.version()))
            except Exception as exc:
                record(png=digest, error=type(exc).__name__)
                raise


if __name__ == "__main__":
    evaluate(*map(Path, sys.argv[1:]))
