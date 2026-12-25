"""S8.20.03: what a picture says about its own origin. Pictures are made here."""
import io

import pytest
from fastapi import HTTPException
from PIL import Image, PngImagePlugin

from app.media_evidence import describe
from test_case_bundle import MATE, _as, client  # noqa: F401


def picture(kind="JPEG", exif=None, **more):
    out = io.BytesIO()
    Image.new("RGB", (8, 6), "red").save(out, kind, **({"exif": exif} if exif else {}), **more)
    return out.getvalue()


def camera():
    exif = Image.Exif()
    exif[0x010F], exif[0x0131] = "TEST Maker", "<img src=x>\x00"
    exif.get_ifd(0x8769)[0x9003] = "2025:05:12 14:03:00"
    exif.get_ifd(0x8825).update({1: "S", 2: (33.0, 30.0, 0.0), 3: "E", 4: (151.0, 0.0, 36.0)})
    return exif


def test_camera_data_is_listed_as_written():
    d = describe(picture(exif=camera()))
    assert {e["name"]: e["value"] for e in d["entries"]} == {"Camera maker": "TEST Maker", "Software": "<img src=x>", "Taken (as written)": "2025:05:12 14:03:00"}
    assert d["place"] == {"latitude": -33.5, "longitude": 151.01} and (d["format"], d["width"], d["height"]) == ("JPEG", 8, 6)


def test_nothing_inside_is_not_a_finding():
    d = describe(picture())
    assert d["entries"] == [] and d["place"] is None and not d["content_credentials"] and "says nothing" in d["note"]


def test_png_text_credentials_and_bad_place():
    text = PngImagePlugin.PngInfo()
    text.add_text("parameters", "TEST generator prompt " + "x" * 500)
    d = describe(picture("PNG", pnginfo=text) + b"\x00\x00\x00\x10jumb\x00\x00\x00\x1ejumdc2pa")
    assert d["entries"][0]["name"] == "Text in the file: parameters" and d["entries"][0]["value"].endswith("…")
    assert d["content_credentials"] and "not checked" in d["not_read"][0]
    exif = camera()
    exif.get_ifd(0x8825)[2] = (999.0, 0.0, 0.0)
    d = describe(picture(exif=exif))
    assert d["place"] is None and d["place_unreadable"]


@pytest.mark.parametrize("data", [b"", b"text", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20, b"II*\x00" + b"\x00" * 40])
def test_other_files_are_refused(data):
    with pytest.raises(HTTPException) as err:
        describe(data)
    assert err.value.status_code == 415


def test_damaged_camera_data_does_not_hide_the_rest():
    whole = picture(exif=camera())
    at = whole.index(b"Exif\x00\x00") + 6
    d = describe(whole[:at] + b"\xff" * 12 + whole[at + 12:])
    assert d["format"] == "JPEG" and d["entries"] == []


def test_only_the_case_team(client):  # noqa: F811
    cid = client.post("/api/v1/cases", json={"title": "Picture case"}).json()["id"]
    r = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("p.jpg", picture(exif=camera()))})
    url = f"/api/v1/cases/{cid}/evidence/files/{r.json()['id']}/media"
    assert client.get(url).json()["entries"][0]["value"] == "TEST Maker"
    _as(None, MATE)
    assert client.get(url).status_code in (403, 404)
