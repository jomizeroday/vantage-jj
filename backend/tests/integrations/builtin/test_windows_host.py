"""Windows host via windows_exporter: schema, scrape target and connection test."""

from typing import Any

import httpcore
import pytest
from pydantic import ValidationError

from app.collectors.scheduler import polls
from app.integrations.base import TestResult
from app.integrations.builtin.windows_host import WindowsHost, WindowsHostConfig
from app.integrations.builtin.windows_host.integration import describe_windows_exporter
from tests.integrations.netfake import FakeNetwork, http_response, make_ctx

PAGE = """windows_exporter_build_info{version="0.32.2"} 1
windows_os_hostname{hostname="pc-example"} 1
windows_cpu_time_seconds_total{core="0,0",mode="idle"} 100
windows_memory_physical_total_bytes 1.7e+10
windows_logical_disk_size_bytes{volume="C:"} 2.5e+11
windows_net_bytes_received_total{nic="Example NIC"} 5
windows_system_boot_time_timestamp 1.7e+09
"""
ADDRESS = ("10.0.0.20", 9182)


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
