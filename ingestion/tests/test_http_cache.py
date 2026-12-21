"""CachedHttp against httpx.MockTransport (HTTP boundary only; no network)."""
import httpx
import pytest

from pipelines.http_cache import CachedHttp, download


def _http(tmp_path, handler, sleeps):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return CachedHttp(client, cache_dir=tmp_path, sleep=sleeps.append, clock=lambda: 0.0)


def test_second_call_is_served_from_disk(tmp_path):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"dados": [1, 2]})

    http = _http(tmp_path, handler, [])
    assert http.get_json("https://api.test/x", {"b": 2, "a": 1}) == {"dados": [1, 2]}
    assert http.get_json("https://api.test/x", {"a": 1, "b": 2}) == {"dados": [1, 2]}
    assert len(calls) == 1 and http.requests == 1
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_use_cache_false_always_fetches_and_writes_nothing(tmp_path):
    calls = []
    http = _http(tmp_path, lambda r: calls.append(1) or httpx.Response(200, json=[]), [])
    http.get_json("https://api.test/y", use_cache=False)
    http.get_json("https://api.test/y", use_cache=False)
    assert len(calls) == 2
    assert not list(tmp_path.glob("*.json"))


def test_refresh_cache_true_fetches_and_updates_cache_on_disk(tmp_path):
    responses = iter([
        httpx.Response(200, json={"v": 1}),
        httpx.Response(200, json={"v": 2}),
    ])
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return next(responses)

    http = _http(tmp_path, handler, [])
    assert http.get_json("https://api.test/r") == {"v": 1}
    assert len(calls) == 1

    assert http.get_json("https://api.test/r", refresh_cache=True) == {"v": 2}
    assert len(calls) == 2

    assert http.get_json("https://api.test/r") == {"v": 2}
    assert len(calls) == 2


def test_requests_are_spaced_by_the_rate_limit(tmp_path):
    sleeps = []
    http = _http(tmp_path, lambda r: httpx.Response(200, json={}), sleeps)
    http.get_json("https://api.test/1")
    http.get_json("https://api.test/2")
    assert sleeps == [pytest.approx(0.1)]


def test_retries_server_errors_then_succeeds(tmp_path):
    responses = iter([httpx.Response(503), httpx.Response(200, json={"ok": True})])
    sleeps = []
    http = _http(tmp_path, lambda r: next(responses), sleeps)
    assert http.get_json("https://api.test/z") == {"ok": True}
    assert http.requests == 2
    assert 1 in sleeps  # exponential backoff 2**0


def test_client_errors_are_not_retried(tmp_path):
    http = _http(tmp_path, lambda r: httpx.Response(404), [])
    with pytest.raises(httpx.HTTPStatusError):
        http.get_json("https://api.test/missing")
    assert http.requests == 1


def test_download_streams_to_dest(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"PK\x03\x04data")))
    dest = download("https://files.test/Ano-2099.csv.zip", tmp_path / "ceap" / "Ano-2099.csv.zip", client=client)
    assert dest.read_bytes() == b"PK\x03\x04data"
    assert not list((tmp_path / "ceap").glob("*.part"))


def test_redact_transforms_response_before_caching(tmp_path):
    import json
    def handler(request):
        return httpx.Response(200, json={"cpf": "12345678901", "name": "Test"})
        
    http = _http(tmp_path, handler, [])
    
    def redact(data):
        data["cpf_hash"] = "hashed"
        del data["cpf"]
        return data

    result = http.get_json("https://api.test/redact", redact=redact)
    assert result == {"cpf_hash": "hashed", "name": "Test"}
    
    cache_files = list(tmp_path.glob("*.json"))
    assert len(cache_files) == 1
    cached_content = json.loads(cache_files[0].read_text(encoding="utf-8"))
    assert cached_content == {"cpf_hash": "hashed", "name": "Test"}
    assert "cpf" not in cached_content


def test_redact_also_applies_to_cache_hits(tmp_path):
    http = _http(tmp_path, lambda r: httpx.Response(200, json={"cpf": "12345678901"}), [])
    http.get_json("https://api.test/old")  # legacy, unredacted cache entry
    result = http.get_json("https://api.test/old", redact=lambda d: {k: v for k, v in d.items() if k != "cpf"})
    assert result == {}
