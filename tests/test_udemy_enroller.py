from devi.operator.udemy_enroller import (
    CouponCandidate,
    _extract_udemy_candidates_from_html,
    check_and_enroll_course,
    get_udemy_stats,
    load_udemy_credentials,
    parse_udemy_cookie_input,
    run_udemy_auto_enroll_sync,
    save_udemy_credentials,
)


def test_parse_udemy_cookie_input_variants():
    at, cid, csrf = parse_udemy_cookie_input("foo=1; access_token=tok123; client_id=cid456; csrftoken=cs789")
    assert at == "tok123"
    assert cid == "cid456"
    assert csrf == "cs789"

    at2, cid2, _ = parse_udemy_cookie_input("tokABC cidXYZ")
    assert at2 == "tokABC"
    assert cid2 == "cidXYZ"

    at3, cid3, _ = parse_udemy_cookie_input('{"access_token":"jtok","client_id":"jcid"}')
    assert at3 == "jtok"
    assert cid3 == "jcid"


def test_udemy_credentials_encrypted_roundtrip(tmp_path):
    dbp = tmp_path / "udemy_test.sqlite"
    save_udemy_credentials("secret_tok", "secret_cid", "secret_csrf", "Amit Singh", "active", db_path=dbp)
    loaded = load_udemy_credentials(db_path=dbp)
    assert loaded["access_token"] == "secret_tok"
    assert loaded["client_id"] == "secret_cid"
    assert loaded["account_name"] == "Amit Singh"
    assert loaded["status"] == "active"


def test_extract_udemy_candidates_from_html_dedup():
    html_sample = """
    <a href="https://www.udemy.com/course/python-bootcamp/?couponCode=FREE2026">A</a>
    <a href="https://www.udemy.com/course/python-bootcamp/?couponCode=FREE2026">Dup</a>
    <a href="https://www.udemy.com/course/7496875/?couponCode=MED100">B</a>
    """
    cands = _extract_udemy_candidates_from_html(html_sample, "TestSrc")
    assert len(cands) == 2
    assert cands[0].slug == "python-bootcamp"
    assert cands[0].coupon_code == "FREE2026"
    assert cands[1].course_id == 7496875


def test_check_and_enroll_course_verifies_zero_price(monkeypatch):
    class FakeResp:
        def __init__(self, code, data):
            self.status_code = code
            self._data = data
        def json(self):
            return self._data

    class FakeSess:
        def __init__(self):
            self.posts = []
        def get(self, url, **kwargs):
            return FakeResp(200, {
                "purchase": {
                    "data": {
                        "is_valid_student": False,
                        "purchase_date": None,
                        "pricing_result": {"price": {"amount": 0.0}},
                    }
                }
            })
        def post(self, url, json=None, **kwargs):
            self.posts.append((url, json))
            return FakeResp(200, {"status": "succeeded"})

    sess = FakeSess()
    cand = CouponCandidate(course_id=12345, slug="12345", coupon_code="FREE100", title="Test", source="RealDiscount", url="")
    st, _ = check_and_enroll_course(sess, {"access_token": "t", "client_id": "c"}, cand)
    assert st == "enrolled"
    assert len(sess.posts) == 1
    assert sess.posts[0][0] == "https://www.udemy.com/payment/checkout-submit/"
    assert sess.posts[0][1]["payment_info"]["payment_vendor"] == "Free"


def test_run_udemy_auto_enroll_skips_paid_and_records(tmp_path, monkeypatch):
    dbp = tmp_path / "udemy_run.sqlite"
    save_udemy_credentials("tok", "cid", "", "Amit Singh", "active", db_path=dbp)

    class FakeResp:
        def __init__(self, code, data):
            self.status_code = code
            self._data = data
        def json(self):
            return self._data

    class FakeSess:
        def get(self, url, **kwargs):
            if "contexts/me" in url:
                return FakeResp(200, {"header": {"user": {"id": 1, "display_name": "Amit Singh"}}})
            if "course-landing-components" in url:
                return FakeResp(200, {
                    "purchase": {
                        "data": {
                            "is_valid_student": False,
                            "purchase_date": None,
                            "pricing_result": {"price": {"amount": 499.0}},
                        }
                    }
                })
            return FakeResp(404, {})

    monkeypatch.setattr("devi.operator.udemy_enroller._make_http_session", lambda: FakeSess())
    monkeypatch.setattr(
        "devi.operator.udemy_enroller.scrape_real_discount",
        lambda s, pages=4: [CouponCandidate(999, "999", "EXP", "Paid Course", "RealDiscount", "")],
    )
    monkeypatch.setattr("devi.operator.udemy_enroller.scrape_html_coupon_pages", lambda s: [])
    res = run_udemy_auto_enroll_sync(max_enrollments=0, notify_telegram=False, db_path=dbp)
    assert res["ok"] is True
    assert res["enrolled"] == 0
    assert res["expired"] == 1
    assert get_udemy_stats(db_path=dbp)["total_tracked"] == 1

