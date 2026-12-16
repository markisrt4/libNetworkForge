"""Regression checks for packaged Explorer branding."""

from pathlib import Path

from networkforge.explorer import __file__ as explorer_file


def test_brand_tokens() -> None:
    root = Path(str(explorer_file)).parent / "static"
    tokens = (root / "brand.css").read_text(encoding="utf-8")
    for token in (
        "--forge-blue: #0A6DFF;",
        "--forge-hotmetal: #F5B841;",
        "--forge-text: #dfe6f0;",
        "--term-command: #4db8ff;",
    ):
        assert token in tokens
    html = (root / "index.html").read_text(encoding="utf-8")
    assert "/assets/brand.css" in html
    assert "M.R. TechForge" in html
    assert 'theme: "dark"' in (root / "app.js").read_text(encoding="utf-8")
