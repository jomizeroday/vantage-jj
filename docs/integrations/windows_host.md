# Windows host (`windows_host`)

**Style:** scrape-only. **Category:** `host`. **Version:** `0.1.0`. Code: `backend/app/integrations/builtin/windows_host/integration.py`. Guide: [INTEGRATIONS.md](../INTEGRATIONS.md).

**What it reads:** Prometheus scrapes windows_exporter's `/metrics`; Vantage does not poll. The connection test makes one `GET /metrics`, checks for `windows_exporter_build_info` and names any collector whose metrics are missing.

**Setup on the PC:** download the `amd64` MSI from the [windows_exporter releases](https://github.com/prometheus-community/windows_exporter/releases/latest) and, in an Administrator PowerShell, run (with your Vantage server's address):

```powershell
msiexec /i .\windows_exporter-<version>-amd64.msi --% ADDLOCAL=FirewallException REMOTE_ADDR=192.0.2.10
```

The default collectors are enough. The exporter has **no authentication**, so keep the firewall rule limited to the Vantage server.

**Config:** see `WindowsHostConfig`. **Secrets:** none.

**Metrics:** windows_exporter's own names. The card reads `windows_cpu_time_seconds_total`, `windows_memory_available_bytes`, `windows_memory_physical_total_bytes`, `windows_logical_disk_{size,free}_bytes`, `windows_net_bytes_{received,sent}_total` and `windows_system_boot_time_timestamp`.

**Status and failures:** as for `linux_host`: `unknown` to the collector; Prometheus' `up` says whether the scrape works.

**Firewall:** TCP to the exporter port (9182), from Prometheus and from the backend.

**Cards:** `windows-host`, "Windows host", 4 by 3.

**Limits and caveats:** no temperatures, SMART or RAID. Checked against windows_exporter 0.32.2; older releases use other metric names.

**Fixtures:** the hand-written page in `test_windows_host.py`.
