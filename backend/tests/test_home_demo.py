import re
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_public_demo_defaults_to_accessible_2d_and_names_timeline_replay():
    html = (FRONTEND / "products.html").read_text(encoding="utf-8")
    demo = re.search(r'<section class="wrap" id="traceDemo" hidden>.*?</section>', html, re.S)
    assert demo
    view_group = re.search(r'<div class="ff-seg" role="group" aria-label="View">(.*?)</div>', demo.group(0), re.S)
    assert view_group
    buttons = re.findall(r'<button[^>]*data-view="([^"]+)"[^>]*>(.*?)</button>', view_group.group(1))
    assert [(view, re.sub(r"<[^>]+>", "", label)) for view, label in buttons] == [
        ("2d", "2D graph"),
        ("3d", "3D spatial"),
        ("4d", "Timeline replay"),
    ]
    assert 'data-view="2d" class="on" aria-pressed="true"' in view_group.group(1)
    assert 'data-view="3d" aria-pressed="false"' in view_group.group(1)
    assert 'data-view="4d" aria-pressed="false"' in view_group.group(1)
    assert "4D replay" not in view_group.group(1)
    assert "The graph opens in 2D" in demo.group(0)
    assert "Select a wallet or labeled transfer" in demo.group(0)
    assert "Illustrative visualisation · not live data" in demo.group(0)

    loader = (FRONTEND / "ffloader.js").read_text(encoding="utf-8")
    assert "demo.classList.contains('ff-ready')" in loader
    assert 'demo.querySelector(\'[data-view="2d"]\')' in loader
    assert "button.click()" in loader
    assert "button.setAttribute('aria-pressed'" in loader


def test_demo_preserves_node_and_edge_selection_to_the_detail_inspector():
    source = (FRONTEND / "src" / "fundflow3d.js").read_text(encoding="utf-8")
    html = (FRONTEND / "products.html").read_text(encoding="utf-8")
    assert "lbl.addEventListener('click', () => openNode(n))" in source
    assert "pill.addEventListener('click', () => openEdge(e, i))" in source
    assert "ray.intersectObjects(pickables)[0]" in source and "openNode(hit.object.userData.node)" in source
    assert "function openNode(n)" in source and "function openEdge(e, i)" in source
    assert 'class="ff-drawer" aria-label="Investigation details"' in html
