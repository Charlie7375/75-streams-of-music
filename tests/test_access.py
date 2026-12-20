"""access.foreign_write: 남의 웹 페이지가 브라우저를 시켜 보내는 «바꾸는 요청»만 막는가(2026-12-14)."""
import unittest

import _util  # noqa: F401  (sys.path·시험 환경)
from app import access

HOST = "192.168.1.20:1975"


class ForeignWrite(unittest.TestCase):
    def fw(self, method="POST", path="/api/control/toggle", **h):
        headers = {"host": HOST} | {k.replace("_", "-"): v for k, v in h.items()}
        return access.foreign_write(path, method, headers)

    def test_same_origin_browser(self):
        # 75 화면에서 누른 재생 단추: 브라우저가 같은 출처라고 적는다
        self.assertFalse(self.fw(origin=f"http://{HOST}", sec_fetch_site="same-origin"))

    def test_no_headers_curl(self):
        # curl·맥 앱·배포 확인처럼 브라우저가 아닌 프로그램은 Origin·Sec-Fetch-Site 를 보내지 않는다
        self.assertFalse(access.foreign_write("/api/control/toggle", "POST", {"host": HOST}))
        self.assertFalse(access.foreign_write("/api/control/toggle", "POST", {}))

    def test_sec_fetch_site_none(self):
        # 주소창에 직접 친 것(none)은 남의 페이지가 아니다
        self.assertFalse(self.fw(sec_fetch_site="none"))

    def test_other_origin(self):
        self.assertTrue(self.fw(origin="http://evil.example"))
        self.assertTrue(self.fw(origin="http://192.168.1.20:8080"))     # 같은 컴퓨터라도 포트가 다르면 남이다
        self.assertTrue(self.fw(origin="null"))                           # 샌드박스 iframe·파일에서 온 요청

    def test_origin_without_host(self):
        # Origin 은 있는데 Host 가 없으면 견줄 수 없다 — 막는다
        self.assertTrue(access.foreign_write("/api/play", "POST", {"origin": f"http://{HOST}"}))

    def test_cross_site_and_same_site(self):
        self.assertTrue(self.fw(sec_fetch_site="cross-site"))
        self.assertTrue(self.fw(sec_fetch_site="same-site"))              # 같은 집 안의 다른 서버(다른 포트)
        # Origin 이 같아 보여도 브라우저가 cross-site 라고 적으면 막는다
        self.assertTrue(self.fw(origin=f"http://{HOST}", sec_fetch_site="cross-site"))

    def test_safe_methods_pass(self):
        for m in ("GET", "HEAD", "OPTIONS", "get"):
            self.assertFalse(self.fw(method=m, origin="http://evil.example", sec_fetch_site="cross-site"), m)

    def test_other_writes_checked(self):
        for m in ("PUT", "DELETE", "PATCH"):
            self.assertTrue(self.fw(method=m, origin="http://evil.example"), m)

    def test_no_extension_exemption(self):
        # 75 에는 브라우저 확장 길(/api/tidalweb 등)이 없다: 확장 주소에서 온 바꾸는 요청도 막는다
        self.assertTrue(self.fw(path="/api/tidalweb", origin="chrome-extension://abcdef", sec_fetch_site="cross-site"))
        self.assertTrue(self.fw(path="/api/play", origin="chrome-extension://abcdef"))

    def test_case_and_spaces(self):
        self.assertFalse(self.fw(origin=f" HTTP://{HOST.upper()} ", sec_fetch_site=" Same-Origin "))


if __name__ == "__main__":
    unittest.main()
