"""What a picture kept as evidence says about its own origin (roadmap S8.20.03), and what stays open about it (S8.20.04).

Only the description inside the file is read (EXIF, PNG text, a content credentials block); the picture is not decoded, compared or judged. Such
data can be edited and messengers usually remove it, so neither its presence nor its absence shows that a picture is genuine or made by a machine.
"""
import io
import re
import warnings

from fastapi import APIRouter, Depends, HTTPException
from PIL import ExifTags, Image, UnidentifiedImageError

from app.auth import get_current_user
from app.db import connect
from app.message_evidence import open_file

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence"])
MAX_BYTES, MAX_VALUE, MAX_TEXTS = 25 * 1024 * 1024, 300, 20
FORMATS = ("PNG", "JPEG", "GIF", "WEBP")
MAIN = {"Make": "Camera maker", "Model": "Camera model", "Software": "Software", "DateTime": "Last changed (as written)", "Artist": "Author field", "ImageDescription": "Description"}
DETAIL = {"DateTimeOriginal": "Taken (as written)", "OffsetTimeOriginal": "Time zone of that time", "LensModel": "Lens", "UserComment": "Comment"}
NOTE = ("These entries come from the file itself. Anyone can change them, and messengers and screenshots usually remove them. They do not show that a picture is "
        "genuine, edited or made by a machine, and an absent entry says nothing. Ask for the original file from the device that made it.")

# IPTC's published words for how a picture was made. Programs write them into the description (XMP) and into content credentials.
SOURCE_TYPE = re.compile(rb"digitalsourcetype/([A-Za-z]{4,60})")
SOURCE_TYPES = {"trainedalgorithmicmedia": "made by a trained model (generative AI)", "compositewithtrainedalgorithmicmedia": "a real picture changed with a trained model (generative AI)",
                "algorithmicmedia": "made by a program", "compositesynthetic": "put together, with parts made by a program", "digitalcapture": "taken by a camera",
                "computationalcapture": "taken by a camera that joins several shots", "screencapture": "a screenshot", "digitalart": "drawn by a person with a program",
                "humanedits": "changed by a person", "composite": "put together from several pictures"}
MACHINE_TYPES = {"trainedalgorithmicmedia", "compositewithtrainedalgorithmicmedia", "algorithmicmedia", "compositesynthetic"}
# PNG entries that picture generators write: Stable Diffusion web UI, ComfyUI, InvokeAI.
GENERATOR_TEXTS = {"parameters": "settings of a picture generator", "workflow": "the work steps of a picture generator", "prompt": "the instruction to a picture generator",
                   "invokeai_metadata": "settings of a picture generator", "sd-metadata": "settings of a picture generator"}
UNCERTAIN = ("AMLPro does not judge whether a picture, a voice or a video is genuine or made by a machine. Programs that guess it go wrong on pictures that were "
             "compressed, cut or photographed from a screen, so a percentage would look like a finding without being one.")
STEPS = ("Ask for the original file from the device that made it, not a forwarded copy.", "Ask who made it, when and with what, and note the answer in the case.",
         "Look for the same picture or person in an older, independent source.", "Compare what it shows with facts that can be checked: a transaction, a time, a place, a register.",
         "Call the person back on a number that did not come from the message.")


def origin(data: bytes, info: dict) -> dict:
    """What the file itself states about being made by a machine. Each statement can be false, and a missing one says nothing."""
    stated = []
    for word in dict.fromkeys(m.decode().lower() for m in SOURCE_TYPE.findall(data)):
        if word in SOURCE_TYPES:
            stated.append({"says": SOURCE_TYPES[word], "where": "Digital source type (IPTC)", "machine": word in MACHINE_TYPES})
    stated += [{"says": f"it holds {text}", "where": f"Text in the file: {key}", "machine": True} for key, text in GENERATOR_TEXTS.items() if isinstance(info.get(key), str) and info[key].strip()]
    machine = any(s["machine"] for s in stated)
    result = ("The file itself states that a machine made or changed it. Such an entry is easy to remove and can be added by anyone." if machine
              else "The file states nothing about being made by a machine. Most such pictures carry no entry, so this does not make it genuine.")
    return {"stated": stated, "machine_stated": machine, "result": result, "uncertain": UNCERTAIN, "steps": list(STEPS)}


def _value(raw) -> str | None:
    if isinstance(raw, bytes):
        raw = raw.removeprefix(b"ASCII\x00\x00\x00").removeprefix(b"UNICODE\x00").decode("utf-8", "replace")
    text = "".join(c for c in str(raw).encode("utf-8", "replace").decode() if c.isprintable()).strip()
    return text[:MAX_VALUE] + ("…" if len(text) > MAX_VALUE else "") if text else None


def _place(gps: dict) -> dict | None:
    try:
        def degrees(values, ref, negative, limit):
            d, m, s = (float(v) for v in values)
            number = (d + m / 60 + s / 3600) * (-1 if str(ref).upper().startswith(negative) else 1)
            if not abs(number) <= limit:  # also refuses nan
                raise ValueError
            return round(number, 6)
        return {"latitude": degrees(gps[2], gps[1], "S", 90), "longitude": degrees(gps[4], gps[3], "W", 180)}
    except (KeyError, TypeError, ValueError, ZeroDivisionError, IndexError):
        return None


def describe(data: bytes) -> dict:
    unread = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # a very large picture is only a warning here: its pixels are never decoded
            with Image.open(io.BytesIO(data), formats=FORMATS) as image:
                kind, size, info, exif = image.format, image.size, dict(image.info), None
                try:
                    exif = image.getexif()
                    named = {ExifTags.TAGS.get(k): v for k, v in exif.items()}
                    detail = {ExifTags.TAGS.get(k): v for k, v in exif.get_ifd(ExifTags.IFD.Exif).items()}
                    gps = dict(exif.get_ifd(ExifTags.IFD.GPSInfo))
                except Exception:  # noqa: BLE001 - a damaged block raises many kinds of error; the rest of the file is still described
                    named, detail, gps = {}, {}, {}
                    unread.append("The camera data (EXIF) is damaged and could not be read.")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(415, "Only PNG, JPEG, GIF and WebP pictures can be described, and this file could not be read as one.") from None
    entries = [{"name": label, "value": v} for source, names in ((named, MAIN), (detail, DETAIL)) for key, label in names.items() if (v := _value(source.get(key) or ""))]
    for key, raw in info.items():
        if kind == "PNG" and isinstance(raw, str) and len(entries) < MAX_TEXTS + len(MAIN) + len(DETAIL) and (v := _value(raw)):
            entries.append({"name": f"Text in the file: {_value(key)}", "value": v})
    # Content credentials (C2PA) are kept in a JUMBF box with this label. The signature is not checked here.
    credentials = bool(re.search(rb"jumb.{0,64}c2pa", data, re.DOTALL))
    if credentials:
        unread.append("The file holds content credentials (C2PA). Their signature was not checked; use a C2PA verifier for that.")
    return {"format": kind, "width": size[0], "height": size[1], "entries": entries, "place": _place(gps), "place_unreadable": bool(gps) and _place(gps) is None and 2 in gps,
            "content_credentials": credentials, "not_read": unread, "origin": origin(data, info if kind == "PNG" else {}), "note": NOTE}


@router.get("/{case_id}/evidence/files/{file_id}/media")
def evidence_media(case_id: str, file_id: str, user=Depends(get_current_user)):
    with connect() as db:
        data, about = open_file(db, case_id, file_id, user, "evidence.media_described", MAX_BYTES)
    return {**about, **describe(data)}
