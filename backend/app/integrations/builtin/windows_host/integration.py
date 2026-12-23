"""Windows host: a machine running windows_exporter. Scrape-only, like ``linux_host``.

Prometheus scrapes the exporter; Vantage never polls. ``test_connection()`` makes one
``GET /metrics`` to confirm it is windows_exporter and that the metrics the card reads are
there (their names changed between exporter releases). The exporter is unauthenticated, so
the PC's firewall should allow the Vantage server only.
"""

import asyncio
from typing import ClassVar, Literal

from prometheus_client.parser import text_string_to_metric_families
from pydantic import BaseModel, Field, field_validator

from app.integrations.base import (
    CardSpec,
    Category,
    FirewallHint,
    InstanceContext,
    Integration,
    ScrapeTarget,
    TestResult,
)
from app.integrations.builtin.common import (
    USER_AGENT,
    checked_host,
    connection_failure,
    host_port,
)
from app.integrations.builtin.linux_host.integration import _quote, _read_limited

METRICS_PATH = "/metrics"
# Limit on the connection test's request; below the guarded client's 15 s cap.
TIMEOUT_SECONDS = 10
# A metric the card needs, by the collector that provides it.
REQUIRED = {
    "cpu": "windows_cpu_time_seconds_total",
    "memory": "windows_memory_physical_total_bytes",
    "logical_disk": "windows_logical_disk_size_bytes",
    "net": "windows_net_bytes_received_total",
    "system": "windows_system_boot_time_timestamp",
}


class WindowsHostConfig(BaseModel):
    """What the admin enters. No secrets: Prometheus scrapes with no credentials."""

    host: str = Field(
        title="Host",
        description="IP address or DNS name of the Windows machine running windows_exporter.",
        max_length=253,
        examples=["10.0.0.20"],
    )
    port: int = Field(default=9182, ge=1, le=65535, title="Port")
    scheme: Literal["http", "https"] = Field(
        default="http",
        title="Scheme",
        description="https only if Prometheus trusts the exporter's certificate.",
    )

    @field_validator("host")
    @classmethod
    def _check_host(cls, value: str) -> str:
        return checked_host(value)

    @property
    def address(self) -> str:
        return host_port(self.host, self.port)


def describe_windows_exporter(text: str) -> str | None:
    """The connection test's message, or ``None`` if this isn't windows_exporter's page."""
    version: str | None = None
    hostname = "?"
    names: set[str] = set()
    try:
        for family in text_string_to_metric_families(text):
            for sample in family.samples:
                names.add(sample.name)
                if sample.name == "windows_exporter_build_info":
                    version = sample.labels.get("version", "?")
                elif sample.name == "windows_os_hostname":
                    hostname = sample.labels.get("hostname", "?")
    except ValueError:
        return None
    if version is None:
        return None
    message = f"windows_exporter {_quote(version)} on {_quote(hostname)}"
    missing = [collector for collector, metric in REQUIRED.items() if metric not in names]
    if missing:
        message += f"; no data from: {', '.join(missing)} (update or enable these collectors)"
    return message


class WindowsHost(Integration):
    type_id = "windows_host"
    display_name = "Windows host (windows_exporter)"
    category: ClassVar[Category] = "host"
    version = "0.1.0"
    config_schema = WindowsHostConfig

    def scrape_targets(self, ctx: InstanceContext) -> list[ScrapeTarget]:
        cfg = ctx.config_as(WindowsHostConfig)
        return [ScrapeTarget(address=cfg.address, metrics_path=METRICS_PATH, scheme=cfg.scheme)]

    async def test_connection(self, ctx: InstanceContext) -> TestResult:
        cfg = ctx.config_as(WindowsHostConfig)
        url = f"{cfg.scheme}://{cfg.address}{METRICS_PATH}"
        try:
            async with (
                asyncio.timeout(TIMEOUT_SECONDS),
                ctx.http_client(headers={"User-Agent": USER_AGENT}) as client,
                client.stream("GET", url) as response,
            ):
                status = response.status_code
                body = await _read_limited(response) if status == 200 else b""
        except Exception as exc:
            return connection_failure(exc, where=cfg.address, hint=self._hint(cfg))
        if status != 200:
            return TestResult(
                ok=False, message=f"{cfg.address}{METRICS_PATH} answered HTTP {status}"
            )
        if body is None:
            return TestResult(
                ok=False, message="the metrics page is too large to be windows_exporter"
            )
        message = describe_windows_exporter(body.decode("utf-8", errors="replace"))
        if message is None:
            return TestResult(
                ok=False,
                message=f"{cfg.address} answered, but not with windows_exporter metrics",
            )
        return TestResult(ok=True, message=message)

    def cards(self) -> list[CardSpec]:
        return [CardSpec(card_type="windows-host", title="Windows host", default_size=(4, 3))]

    def firewall_hints(self, ctx: InstanceContext) -> list[FirewallHint]:
        return [self._hint(ctx.config_as(WindowsHostConfig))]

    @staticmethod
    def _hint(cfg: WindowsHostConfig) -> FirewallHint:
        return FirewallHint(
            protocol="tcp",
            port=cfg.port,
            destination=cfg.host,
            reason="Prometheus scrapes windows_exporter on this port (and Vantage tests it).",
        )
