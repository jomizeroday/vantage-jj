"""Windows host via windows_exporter: schema, connection test, API and /sd/targets."""

from collections.abc import Iterator
from typing import Any

import httpcore
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine

from app.collectors.scheduler import polls
from app.core import install
from app.core.prometheus_auth import PrometheusToken
from app.integrations.base import TestResult
from app.integrations.builtin.windows_host import WindowsHost, WindowsHostConfig
from app.integrations.builtin.windows_host.integration import describe_windows_exporter
from tests.integrations.netfake import FakeNetwork, fake_guards, http_response, make_ctx
from tests.test_auth import do_setup, make_client

PAGE = """windows_exporter_build_info{version="0.32.2"} 1
windows_os_hostname{hostname="pc-example"} 1
windows_cpu_time_seconds_total{core="0,0",mode="idle"} 100
windows_memory_physical_total_bytes 1.7e+10
windows_logical_disk_size_bytes{volume="C:"} 2.5e+11
windows_net_bytes_received_total{nic="Example NIC"} 5
windows_system_boot_time_timestamp 1.7e+09
"""
ADDRESS = ("10.0.0.20", 9182)
PROM_TOKEN = "example-prometheus-token-0123456789abcdef"


async def run_test(**config: Any) -> TestResult:
    cfg = {"host": "node.example.internal", **config}
    return await WindowsHost().test_connection(make_ctx(WindowsHost, cfg))


def test_schema_and_scrape_target() -> None:
    cfg = WindowsHostConfig.model_validate({"host": "10.0.0.20"})
    assert (cfg.port, cfg.scheme) == (9182, "http")
    [target] = WindowsHost().scrape_targets(make_ctx(WindowsHost, {"host": "10.0.0.20"}))
    assert (target.address, target.metrics_path) == ("10.0.0.20:9182", "/metrics")
    assert not polls(WindowsHost)
    with pytest.raises(ValidationError):
        WindowsHostConfig.model_validate({"host": "http://10.0.0.20"})


def test_describe() -> None:
    assert describe_windows_exporter(PAGE) == "windows_exporter 0.32.2 on pc-example"
    assert describe_windows_exporter('node_exporter_build_info{version="1"} 1\n') is None
    assert describe_windows_exporter("<html>no</html>") is None


def test_describe_names_missing_collectors() -> None:
    old = PAGE.replace("windows_cpu_time_seconds_total", "windows_cpu_time_total")
    message = describe_windows_exporter(old)
    assert message is not None and "no data from: cpu (" in message


async def test_connection_ok_is_read_only(fake_net: FakeNetwork) -> None:
    fake_net.serve(*ADDRESS, http_response(200, PAGE.encode()))
    result = await run_test()
    assert result.ok and result.message == "windows_exporter 0.32.2 on pc-example"
    assert [(r.method, r.target) for r in fake_net.requests] == [("GET", "/metrics")]
    assert fake_net.connects == [ADDRESS]


async def test_connection_failure_gives_firewall_hint(fake_net: FakeNetwork) -> None:
    fake_net.fail(*ADDRESS, httpcore.ConnectError("refused"))
    result = await run_test()
    assert not result.ok and result.hint is not None
    assert (result.hint.protocol, result.hint.port) == ("tcp", 9182)


async def test_connection_refused_by_guard(fake_net: FakeNetwork) -> None:
    result = await run_test(host="metadata.example.internal")
    assert not result.ok and result.hint is None
    assert fake_net.connects == []


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [(404, b"nope", "answered HTTP 404"), (200, b"<html></html>", "not with windows_exporter")],
)
async def test_connection_wrong_answer(
    fake_net: FakeNetwork, status: int, body: bytes, expected: str
) -> None:
    fake_net.serve(*ADDRESS, http_response(status, body))
    result = await run_test()
    assert not result.ok and expected in result.message and result.hint is None


@pytest.fixture
def admin(engine: Engine, db_url: str, fake_net: FakeNetwork) -> Iterator[TestClient]:
    with make_client(db_url, net_guard_factory=fake_guards) as client:
        client.app.state.prometheus_token = PrometheusToken(PROM_TOKEN)  # type: ignore[attr-defined]
        me = do_setup(client)
        client.headers["X-CSRF-Token"] = me["csrf_token"]
        yield client


def test_api_to_service_discovery(admin: TestClient) -> None:
    def create(name: str, host: str) -> Any:
        body = {"type_id": "windows_host", "name": name, "config": {"host": host}}
        return admin.post("/api/v1/instances", json=body)

    assert create("sneaky", "metadata.example.internal").status_code == 422
    created = create("pc-example", "node.example.internal")
    assert created.status_code == 201, created.text

    r = admin.get("/sd/targets", headers={"Authorization": f"Bearer {PROM_TOKEN}"})
    assert r.json() == [
        {
            "targets": ["node.example.internal:9182"],
            "labels": {
                "__metrics_path__": "/metrics",
                "__scheme__": "http",
                "vantage_instance_id": created.json()["id"],
                "vantage_instance": "pc-example",
                "vantage_integration": "windows_host",
                "vantage_site": "",
                "vantage_install": install.current_id(),
            },
        }
    ]
