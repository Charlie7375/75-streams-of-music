"""75 아이콘 만들기(2026-12-16).

tools/icon75.html 이 별이 소용돌이치는 파란 바탕을 그리고 한가운데에 금색 «75»를 넣는다. 그림을 잘라 늘리지 않고
붓질부터 다시 그리므로 어떤 크기로도 선명하다. 2048 로 그린 뒤 줄인다(가장자리가 매끄럽다).

    python3 tools/make_icon.py            # 글자 크기는 icon75.html 의 size(그림 너비 대비, 기본 0.36)

만드는 파일: web/icon-1024.png, web/icon-512.png, web/icon-180.png, web/icon.svg(그림을 품은 SVG).
파일 이름은 그대로 둔다: 로그인 화면·매니페스트가 이 이름을 쓴다. 머리 없는 크롬(Google Chrome)과 Pillow 가 있어야 한다.
"""
from __future__ import annotations

import base64
import io
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
S = 2048


def render(size: int, extra: str = "") -> Image.Image:
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "icon.png"
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                        f"--window-size={size},{size}", "--virtual-time-budget=30000", f"--user-data-dir={tmp}/prof",
                        f"--screenshot={png}", (ROOT / "tools" / "icon75.html").as_uri() + f"?w={size}{extra}"],
                       check=True, capture_output=True, timeout=180)
        im = Image.open(png).convert("RGB")
    if im.size != (size, size):
        sys.exit(f"그림 크기가 틀립니다: {im.size}")
    return im


def main() -> None:
    extra = "".join(f"&{a}" for a in sys.argv[1:])          # 예: size=0.32
    art = render(S, extra)
    web = ROOT / "web"
    # 홈 화면·앱 아이콘은 모서리를 운영체제가 둥글게 깎는다: 네모 그대로
    for n in (1024, 512, 180):
        art.resize((n, n), Image.LANCZOS).save(web / f"icon-{n}.png", optimize=True)
    # 브라우저 탭·로그인 화면 아이콘(SVG): 둥근 모서리, 그림은 JPEG 로 품어 가볍게
    buf = io.BytesIO()
    art.resize((384, 384), Image.LANCZOS).save(buf, "JPEG", quality=86)
    b64 = base64.b64encode(buf.getvalue()).decode()
    (web / "icon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 512 512">\n'
        '  <clipPath id="r"><rect width="512" height="512" rx="112"/></clipPath>\n'
        f'  <image width="512" height="512" clip-path="url(#r)" href="data:image/jpeg;base64,{b64}"/>\n'
        '</svg>\n', encoding="utf-8")
    print("만듦:", *(web / f"icon-{n}.png" for n in (1024, 512, 180)), web / "icon.svg", f"(svg {len(b64) // 1024}KB)")


if __name__ == "__main__":
    main()
