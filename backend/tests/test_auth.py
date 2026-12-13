"""Stage 3: demo login, token checks and server-side roles, from every angle a request can fail."""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app import auth, main
from conftest import PEOPLE, account
from app.auth import ALGORITHM, AUDIENCE, ISSUER, SECRET, issue_token, load_secret
from app.domain_packs import sample_path
from app.views import filter_for_focus
from app.quality import analyse
from app.domain_packs import load_packs

client = TestClient(main.app)
SAMPLE = (main.SAMPLE_PATH).read_bytes()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def claims(**overrides) -> dict:
    now = datetime.now(timezone.utc)
    admin = account("admin")
    base = {"iss": ISSUER, "aud": AUDIENCE, "sub": str(admin.id), "org": str(admin.org_id), "ver": 0,
            "role": "Admin", "focus": "All", "iat": now, "exp": now + timedelta(hours=1)}
    return {k: v for k, v in {**base, **overrides}.items() if v is not None}


def assert_401(response, phrase: str = "sign in"):
    assert response.status_code == 401, response.text
    assert response.headers["www-authenticate"] == "Bearer"
    assert phrase in response.json()["detail"].lower()


# Login -----------------------------------------------------------------------------------

def login(email: str, password: str):
    return client.post("/api/login", json={"email": email, "password": password})


@pytest.mark.parametrize("who, role, focus", [
    ("admin", "Admin", "All"), ("analyst", "Analyst", "Finance"), ("viewer", "Viewer", "Operations")])
def test_each_role_can_sign_in(who, role, focus):
    response = login(*PEOPLE[who][:2])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 8 * 3600
    assert (body["user"]["role"], body["user"]["focus"]) == (role, focus)
    me = client.get("/api/me", headers=bearer(body["access_token"]))
    assert me.status_code == 200 and me.json() == body["user"]


def test_email_is_case_and_space_insensitive():
    assert login("  Admin@Example.com ", PEOPLE["admin"][1]).status_code == 200


def test_wrong_password_and_unknown_user_get_the_same_answer():
    wrong = login(PEOPLE["admin"][0], PEOPLE["analyst"][1])
    unknown = login("mallory@example.com", PEOPLE["admin"][1])
    assert_401(wrong, "incorrect")
    assert wrong.json() == unknown.json(), "the response must not reveal which emails have accounts"


@pytest.mark.parametrize("body", [
    {}, {"email": "admin@example.com"}, {"email": "", "password": "x"},
    {"email": "admin@example.com", "password": "x" * 257}, {"email": "a" * 255, "password": "x"}])
def test_malformed_login_requests_are_refused_before_hashing(body):
    assert client.post("/api/login", json=body).status_code == 422


def test_too_many_parallel_logins_get_429(monkeypatch):
    class Full:
        def acquire(self, timeout):
            return False
    monkeypatch.setattr(auth, "_hash_slots", Full())
    response = login(*PEOPLE["admin"][:2])
    assert response.status_code == 429 and response.headers["retry-after"] == "2"


# Tokens ----------------------------------------------------------------------------------

@pytest.mark.parametrize("headers", [
    {}, {"Authorization": ""}, {"Authorization": "Bearer"}, {"Authorization": "Token abc"},
    {"Authorization": "Basic YWRtaW46YWRtaW4tZGVtbw=="}, {"Authorization": "Bearer not.a.jwt"}])
def test_missing_or_malformed_tokens_are_401(headers):
    assert_401(client.get("/api/me", headers=headers))


@pytest.mark.parametrize("token_kind", [
    "other_secret", "alg_none", "wrong_audience", "wrong_issuer", "unknown_user", "old_version", "non_numeric_user",
    "missing_exp", "missing_sub", "other_organisation", "too_long", "tampered"])
def test_forged_or_invalid_tokens_are_401(token_kind):
    tokens = {
        "other_secret": lambda: jwt.encode(claims(), "x" * 48, algorithm=ALGORITHM),
        "alg_none": lambda: jwt.encode(claims(), None, algorithm="none"),
        "wrong_audience": lambda: jwt.encode(claims(aud="someone-else"), SECRET, algorithm=ALGORITHM),
        "wrong_issuer": lambda: jwt.encode(claims(iss="someone-else"), SECRET, algorithm=ALGORITHM),
        "unknown_user": lambda: jwt.encode(claims(sub="999999"), SECRET, algorithm=ALGORITHM),
        "old_version": lambda: jwt.encode(claims(ver=7), SECRET, algorithm=ALGORITHM),
        "non_numeric_user": lambda: jwt.encode(claims(sub="admin"), SECRET, algorithm=ALGORITHM),
        "missing_exp": lambda: jwt.encode(claims(exp=None), SECRET, algorithm=ALGORITHM),
        "missing_sub": lambda: jwt.encode(claims(sub=None), SECRET, algorithm=ALGORITHM),
        "other_organisation": lambda: jwt.encode(claims(org="999"), SECRET, algorithm=ALGORITHM),
        "too_long": lambda: "a" * 3000,
        # A real viewer token whose payload was edited to say admin: the signature no longer matches.
        "tampered": lambda: (lambda h, p, s: ".".join([h, jwt.utils.base64url_encode(
            jwt.utils.base64url_decode(p).replace(b'"Viewer"', b'"Admin"')).decode(), s]))(
            *issue_token(account("viewer"))[0].split(".")),
    }
    assert_401(client.get("/api/me", headers=bearer(tokens[token_kind]())))


def test_expired_token_says_so():
    past = datetime.now(timezone.utc) - timedelta(hours=9)
    token, _ = issue_token(account("admin"), now=past)
    assert_401(client.get("/api/me", headers=bearer(token)), "expired")


def test_role_comes_from_the_server_not_from_the_token():
    # Validly signed, but claims Admin for the viewer account: the server uses the account's real role.
    token = jwt.encode(claims(sub=str(account("viewer").id), role="Admin", focus="All"), SECRET, algorithm=ALGORITHM)
    assert client.get("/api/me", headers=bearer(token)).json()["role"] == "Viewer"
    assert client.post("/api/check", headers=bearer(token), content=SAMPLE).status_code == 403


# Permissions -----------------------------------------------------------------------------

def test_permissions_per_role():
    assert account("admin").permissions == {"view_results", "run_checks", "propose_rules", "manage_rules", "manage_users"}
    assert account("analyst").permissions == {"view_results", "run_checks", "propose_rules"}
    assert account("viewer").permissions == {"view_results"}
    with pytest.raises(ValueError):
        auth.require("run_chekcs")  # a typo in an endpoint fails at startup, not silently


def test_check_needs_sign_in_and_the_run_permission(admin, analyst, viewer):
    assert_401(client.post("/api/check", content=SAMPLE))
    forbidden = client.post("/api/check", headers=viewer, content=SAMPLE)
    assert forbidden.status_code == 403 and "Viewer" in forbidden.json()["detail"]
    assert client.post("/api/check", headers=analyst, content=SAMPLE).status_code == 200
    assert client.post("/api/check", headers=admin, content=SAMPLE).status_code == 200


def test_refused_requests_never_take_the_analysis_slot(viewer):
    assert main.analysis_lock.acquire(blocking=False)  # simulate a long check in progress
    try:
        assert client.post("/api/check", content=SAMPLE).status_code == 401  # not 503
        assert client.post("/api/check", headers=viewer, content=SAMPLE).status_code == 403
    finally:
        main.analysis_lock.release()


def test_samples_need_sign_in_but_any_role_may_download(viewer):
    assert_401(client.get("/api/sample.csv"))
    assert_401(client.get("/api/samples/supplier.csv"))
    assert client.get("/api/sample.csv", headers=viewer).status_code == 200
    pack = client.get("/api/samples/supplier.csv", headers=viewer)
    assert pack.status_code == 200 and pack.content == sample_path("supplier").read_bytes()
    assert client.get("/api/samples/unknown.csv", headers=viewer).status_code == 404


def test_health_stays_public():
    assert client.get("/health").status_code == 200 and client.head("/health").status_code == 200


def test_cors_preflight_allows_the_authorization_header():
    ok = client.options("/api/me", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
                                            "Access-Control-Request-Headers": "authorization"})
    assert ok.status_code == 200 and "authorization" in ok.headers["access-control-allow-headers"].lower()
    bad = client.options("/api/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET",
                                             "Access-Control-Request-Headers": "authorization"})
    assert bad.status_code == 400


def test_api_docs_show_the_bearer_scheme():
    schemes = client.get("/openapi.json").json()["components"]["securitySchemes"]
    assert any(s.get("scheme") == "bearer" for s in schemes.values())


# Choosing rule sets ----------------------------------------------------------------------

def test_rule_sets_are_applied_and_validated(admin):
    raw = sample_path("supplier").read_bytes()
    result = client.post("/api/check?rule_sets=supplier,supplier", headers=admin, content=raw).json()
    assert [s["id"] for s in result["rule_sets"]] == ["supplier"]  # duplicates collapse
    assert any(d["code"] == "DOMAIN_RULES" for d in result["deductions"])
    unknown = client.post("/api/check?rule_sets=supplier,banana", headers=admin, content=raw)
    assert unknown.status_code == 400 and "banana" in unknown.json()["detail"]
    too_many = client.post("/api/check?rule_sets=" + ",".join(f"x{i}" for i in range(6)), headers=admin, content=raw)
    assert too_many.status_code == 400


# Role-specific views ---------------------------------------------------------------------

def test_finance_view_hides_operations_findings_but_not_the_score(admin, analyst):
    raw = sample_path("supplier").read_bytes()
    everything = client.post("/api/check?rule_sets=supplier", headers=admin, content=raw).json()
    finance = client.post("/api/check?rule_sets=supplier", headers=analyst, content=raw).json()

    # Same file, same facts: score, deductions and routes are identical.
    for key in ("score", "deductions", "cleaned"):
        assert finance[key] == everything[key]
    assert finance["routing"]["summary"] == everything["routing"]["summary"]
    assert everything["view"] == {"focus": "All", "hidden_rules": 0, "hidden_findings": 0}

    # Only General and Finance findings are visible, and the hidden ones are counted.
    assert {f["focus"] for f in finance["findings"]} <= {"General", "Finance"}
    assert any(f["focus"] == "Operations" for f in everything["findings"])
    assert finance["view"]["focus"] == "Finance" and finance["view"]["hidden_findings"] > 0
    assert finance["findings_total"] == everything["findings_total"] - finance["view"]["hidden_findings"]
    assert any(f["layer"] == "Base" for f in finance["findings"]), "Base findings are General and always shown"
    hidden = {c for c, m in everything["finding_codes"].items() if m["focus"] == "Operations"}
    assert hidden and not hidden & set(finance["reason_codes"]) and not hidden & set(finance["finding_codes"])

    # Rows routed by a hidden rule keep their route and say how many reasons are hidden.
    rows = {r["row"]: r for r in finance["routing"]["rows"]}
    assert all(x["code"] not in hidden for r in rows.values() for x in r["reasons"])
    affected = [r for r in everything["routing"]["rows"] if any(x["code"] in hidden for x in r["reasons"])]
    assert affected
    for row in affected:
        assert rows[row["row"]]["route"] == row["route"] and rows[row["row"]]["hidden_reasons"] >= 1


def test_operations_view_hides_finance_findings():
    result = analyse(sample_path("supplier").read_bytes(), [load_packs()["supplier"]])
    operations = filter_for_focus(result, "Operations")
    assert {f["focus"] for f in operations["findings"]} <= {"General", "Operations"}
    assert {r["focus"] for r in operations["rule_results"]} <= {"General", "Operations"}
    assert operations["view"]["hidden_findings"] > 0 and operations["score"] == result["score"]
    assert result["findings"] and filter_for_focus(result, "All")["findings"] == result["findings"]


# Signing key -----------------------------------------------------------------------------

def test_signing_key_rules():
    with pytest.raises(RuntimeError, match="not set"):
        load_secret({"RENDER": "true"})
    with pytest.raises(RuntimeError, match="at least 32"):
        load_secret({"AUTH_SECRET": "short"})
    assert load_secret({"AUTH_SECRET": "k" * 32}) == "k" * 32
    first, second = load_secret({}), load_secret({})
    assert len(first) >= 32 and first != second  # random locally


# Request size limits (added in the Stage 3 security review) ------------------------------

def test_oversized_login_bodies_are_refused_before_parsing():
    big = b'{"email":"admin","password":"' + b"x" * 100_000 + b'"}'
    response = client.post("/api/login", content=big, headers={"Content-Type": "application/json",
                                                                "Origin": "http://localhost:3000"})
    assert response.status_code == 413 and response.json()["detail"] == "The request is too large."
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000", "the browser can read the error"


def test_oversized_bodies_without_a_size_header_are_counted():
    chunks = iter([b'{"email":"admin","password":"', b"x" * 40_000, b"x" * 40_000, b'"}'])
    response = client.post("/api/login", content=chunks, headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def test_normal_logins_and_large_uploads_are_unaffected(analyst):
    assert login(*PEOPLE["viewer"][:2]).status_code == 200
    upload = b"id,amount\n" + b"".join(f"{i},{i}.50\n".encode() for i in range(80_000))  # ~1.2 MB
    assert len(upload) > 1_000_000
    assert client.post("/api/check", headers=analyst, content=upload).status_code == 200


def test_health_runs_on_the_event_loop():
    import inspect
    assert inspect.iscoroutinefunction(main.health), "a sync health check would wait for busy worker threads"


def test_every_route_in_the_api_schema_needs_a_sign_in():
    """A route added later without a guard fails here, whatever its path: only health, sign-in and the invite link are public."""
    from fastapi.testclient import TestClient
    from app.main import app

    public = {("get", "/health"), ("post", "/api/login"), ("post", "/api/invite/check"), ("post", "/api/invite/accept")}
    client = TestClient(app)
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            if (method, path) in public:
                continue
            url = (path.replace("{set_id}", "supplier").replace("{rule_id}", "x")
                   .replace("{pack_id}", "supplier").replace("{run_id}", "1").replace("{user_id}", "1"))
            assert client.request(method, url).status_code == 401, (method, path)
            checked += 1
    assert checked >= 22
