"""Model endpoints may not reach the server's own network."""

import pytest

pytest.importorskip("sqlalchemy")
from api import netcheck, runner
from tests import test_platform
from tests.test_platform import AUTH, connection, start_run, task_set

client = test_platform.client


@pytest.mark.parametrize("url", [
    "http://localhost:8000/v1", "http://api.localhost/v1", "http://127.0.0.1:5432/v1", "http://[::1]/v1",
    "http://169.254.169.254/latest/meta-data", "http://0.0.0.0/v1", "http://[::ffff:127.0.0.1]/v1",
    "http://10.0.0.5/v1", "http://192.168.1.10/v1", "http://172.20.0.3/v1", "http://100.64.1.1/v1",
])
def test_the_servers_own_network_is_refused(url):
    with pytest.raises(netcheck.EndpointBlocked):
        netcheck.check_endpoint(url)


def test_public_addresses_are_allowed():
    netcheck.check_endpoint("https://8.8.8.8/v1")
    netcheck.check_endpoint("https://gateway.example.com/v1")  # does not resolve here: let through


def test_private_networks_can_be_allowed_but_never_loopback_or_metadata(monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_ENDPOINTS", "true")
    netcheck.check_endpoint("http://10.0.0.5/v1")
    netcheck.check_endpoint("http://192.168.1.10/v1")
    for url in ("http://127.0.0.1/v1", "http://169.254.169.254/v1"):
        with pytest.raises(netcheck.EndpointBlocked):
            netcheck.check_endpoint(url)


def test_a_name_is_checked_by_every_address_it_resolves_to(monkeypatch):
    monkeypatch.setattr(netcheck, "_resolve", lambda host: ["93.184.216.34", "10.1.2.3"])
    with pytest.raises(netcheck.EndpointBlocked, match="private network"):
        netcheck.check_endpoint("https://sneaky.example.com/v1")


def test_saving_or_testing_a_blocked_endpoint_is_refused(client, monkeypatch):
    r = client.post("/api/v1/connections", headers=AUTH, json={
        "name": "x", "endpoint": "http://169.254.169.254", "model": "m", "api_key": "k"})
    assert r.status_code == 422 and "metadata" in r.json()["detail"]
    c = connection(client)  # resolves to nothing here, so it is saved
    monkeypatch.setattr(netcheck, "_resolve", lambda host: ["127.0.0.1"])  # ... until its name points home
    assert client.post(f"/api/v1/connections/{c['id']}/test", headers=AUTH).status_code == 422


def test_a_run_whose_endpoint_now_points_inside_fails(client, monkeypatch):
    ts, c = task_set(client), connection(client)
    run = start_run(client, ts, [c])
    monkeypatch.setattr(netcheck, "_resolve", lambda host: ["10.0.0.9"])
    called = []
    monkeypatch.setattr(runner, "_ask", lambda *a: called.append(a))
    test_platform.finish(client, run)
    out = client.get(f"/api/v1/runs/{run['id']}", headers=AUTH).json()
    assert out["status"] == "failed" and "private network" in out["error"] and called == []
