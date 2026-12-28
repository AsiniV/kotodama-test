"""One fixed box per connection. Only numeric dimensions and a palette color reach Blender."""
import re

SOCKET = "/run/kotodama-blender/blender.sock"
MAX_SECONDS = 30
MAX_BYTES = 256 * 1024
EXPORT_SETTINGS = {
    "export_format": "GLB", "export_yup": True, "export_animations": False, "export_texcoords": False,
}


def check_request(job: dict) -> None:
    if (job.keys() != {"job_id", "deadline", "box"}
            or not isinstance(job["job_id"], str) or not re.fullmatch("[0-9a-f]{32}", job["job_id"])
            or type(job["deadline"]) is not float or not 0 < job["deadline"] < float("inf")):
        raise ValueError("Invalid Blender request")
    box = job["box"]
    if (not isinstance(box, dict) or box.keys() != {"dimensions_m", "color"}
            or not isinstance(box["color"], str) or not re.fullmatch("#[0-9a-fA-F]{6}", box["color"])
            or not isinstance(box["dimensions_m"], list) or len(box["dimensions_m"]) != 3
            or any(type(v) not in (int, float) or not 0.001 <= v <= 100 for v in box["dimensions_m"])):
        raise ValueError("Invalid box")
