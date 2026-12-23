import type { CardProps } from "../registry";
import { cardFreshness } from "../metrics/freshness";
import { CardFrame, UsageBar } from "../metrics/CardFrame";
import { formatBytes, formatPercent } from "../metrics/format";
import { byLabel, firstSeries, firstValue } from "../metrics/promql";
import { StatTile } from "../metrics/StatTile";
import { useInstantQuery, useRangeQuery } from "../metrics/useMetricQuery";
import { useUnits } from "../../app/units";
import { Figures, KeyFigure } from "../metrics/KeyFigure";
import { useCardTier } from "../metrics/tier";

// Scraped from windows_exporter (native names). Hidden system partitions show up as
// "HarddiskVolume<n>" and virtual adapters carry these words in their names.
const REAL_DISK = 'volume!~"HarddiskVolume.*"';
const REAL_NIC = 'nic!~".*(Virtual|vEthernet|isatap|Teredo|Loopback).*"';

export function WindowsHostCard({ instanceId, title, instance }: CardProps) {
  const tier = useCardTier();
  const { formatRate } = useUnits();
  const cpuExpr = (sel: (m?: string) => string) =>
    `100 * (1 - avg(rate(windows_cpu_time_seconds_total${sel('mode="idle"')}[5m])))`;
  const memExpr = (sel: (m?: string) => string) =>
    `100 * (1 - windows_memory_available_bytes${sel()} / windows_memory_physical_total_bytes${sel()})`;
  const rxExpr = (sel: (m?: string) => string) =>
    `8 * sum(rate(windows_net_bytes_received_total${sel(REAL_NIC)}[5m]))`;
  const txExpr = (sel: (m?: string) => string) =>
    `8 * sum(rate(windows_net_bytes_sent_total${sel(REAL_NIC)}[5m]))`;

  const cpu = useInstantQuery(instanceId, cpuExpr);
  const mem = useInstantQuery(instanceId, memExpr);
  const memTotal = useInstantQuery(
    instanceId,
    (sel) => `windows_memory_physical_total_bytes${sel()}`,
  );
  const uptime = useInstantQuery(
    instanceId,
    (sel) => `time() - windows_system_boot_time_timestamp${sel()}`,
  );
  const rx = useInstantQuery(instanceId, rxExpr);
  const tx = useInstantQuery(instanceId, txExpr);
  const disks = useInstantQuery(
    instanceId,
    (sel) =>
      `100 * (1 - windows_logical_disk_free_bytes${sel(REAL_DISK)} / windows_logical_disk_size_bytes${sel(REAL_DISK)})`,
  );

  const cpuSpark = useRangeQuery(instanceId, cpuExpr, undefined, tier === "full");
  const memSpark = useRangeQuery(instanceId, memExpr, undefined, tier === "full");
  const rxSpark = useRangeQuery(instanceId, rxExpr, undefined, tier === "full");
  const txSpark = useRangeQuery(instanceId, txExpr, undefined, tier === "full");

  const cpuValue = firstValue(cpu.data);
  const memValue = firstValue(mem.data);
  const uptimeValue = firstValue(uptime.data);
  const memTotalValue = firstValue(memTotal.data);

  const volumes = byLabel(disks.data, "volume")
    .filter((v) => v.value !== undefined)
    .sort((a, b) => a.key.localeCompare(b.key))
    .slice(0, 8);
  const fullest = volumes.reduce<number | undefined>(
    (max, v) => (max === undefined || (v.value ?? 0) > max ? v.value : max),
    undefined,
  );

  return (
    <CardFrame
      title={title}
      showTitle={false}
      instance={instance}
      loading={cpu.isPending && mem.isPending}
      error={cpu.error ?? mem.error}
      freshness={cardFreshness(cpu, mem, memTotal, uptime, rx, tx, disks)}
      empty={cpuValue === undefined && memValue === undefined && uptimeValue === undefined}
      uptimeSeconds={uptimeValue}
    >
      {tier === "small" ? (
        <KeyFigure label="CPU, memory and fullest drive">
          CPU {formatPercent(cpuValue)} · Mem {formatPercent(memValue)} · Disk{" "}
          {formatPercent(fullest)}
        </KeyFigure>
      ) : tier === "medium" ? (
        <Figures>
          <StatTile label="CPU" value={formatPercent(cpuValue)} />
          <StatTile label="Memory" value={formatPercent(memValue)} />
          <StatTile
            label="Disk"
            value={formatPercent(fullest)}
            tone={fullest !== undefined && fullest >= 90 ? "bad" : undefined}
          />
        </Figures>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3">
            <StatTile
              label="CPU"
              value={formatPercent(cpuValue)}
              spark={firstSeries(cpuSpark.data)}
            />
            <StatTile
              label={`Memory${memTotalValue ? ` of ${formatBytes(memTotalValue)}` : ""}`}
              value={formatPercent(memValue)}
              spark={firstSeries(memSpark.data)}
            />
            <StatTile
              label="Network in"
              value={formatRate(firstValue(rx.data))}
              spark={firstSeries(rxSpark.data)}
            />
            <StatTile
              label="Network out"
              value={formatRate(firstValue(tx.data))}
              spark={firstSeries(txSpark.data)}
            />
          </div>

          {volumes.length > 0 && (
            <section aria-label="Disks" className="flex flex-col gap-1.5">
              {volumes.map((v) => (
                <UsageBar
                  key={v.key}
                  label={v.key}
                  percent={v.value ?? 0}
                  text={formatPercent(v.value)}
                />
              ))}
            </section>
          )}
        </>
      )}
    </CardFrame>
  );
}
