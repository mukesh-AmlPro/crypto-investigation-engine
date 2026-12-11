"""S1.9: the OFAC XML parser refuses entity expansion and external entities."""
import pytest
from defusedxml import DefusedXmlException

from app.intel import sanctions

BOMB = b"""<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">]>
<sdnList><publshInformation><Publish_Date>&lol2;</Publish_Date></publshInformation></sdnList>"""
XXE = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><sdnList>&e;</sdnList>"""


@pytest.mark.parametrize("payload", [BOMB, XXE])
def test_dangerous_xml_is_refused(payload):
    with pytest.raises(DefusedXmlException):
        sanctions.parse_sdn_xml(payload)


def test_normal_xml_still_parses():
    out = sanctions.parse_sdn_xml(b"<sdnList><publshInformation><Publish_Date>12/11/2026</Publish_Date></publshInformation></sdnList>")
    assert out is not None
