import type { DayBucket } from "../../lib/domain";

const SERIES: { key: keyof Omit<DayBucket, "date" | "label">; label: string; className: string }[] = [
  { key: "posted", label: "Posted", className: "series-posted" },
  { key: "pending", label: "Needs approval", className: "series-pending" },
  { key: "held", label: "Held", className: "series-held" },
  { key: "rejected", label: "Rejected", className: "series-rejected" },
];

/** Stacked daily bars. A visually hidden table carries the same data for screen readers. */
export function ActivityChart({ buckets }: { buckets: DayBucket[] }) {
  const totals = buckets.map((bucket) => SERIES.reduce((sum, series) => sum + bucket[series.key], 0));
  const max = Math.max(1, ...totals);
  return (
    <div className="activity-chart">
      <div className="chart-legend" aria-hidden="true">
        {SERIES.map((series) => (
          <span key={series.key}>
            <i className={series.className} />
            {series.label}
          </span>
        ))}
      </div>
      <div className="chart-bars" aria-hidden="true">
        {buckets.map((bucket, index) => (
          <div className="chart-col" key={bucket.date} title={`${bucket.label}: ${totals[index]} invoice${totals[index] === 1 ? "" : "s"}`}>
            <div className="chart-stack" style={{ height: `${(totals[index] / max) * 100}%` }}>
              {SERIES.map((series) =>
                bucket[series.key] > 0 ? (
                  <span key={series.key} className={series.className} style={{ flexGrow: bucket[series.key] }} />
                ) : null,
              )}
            </div>
            <span className="chart-label">{index % 2 === buckets.length % 2 ? bucket.label : ""}</span>
          </div>
        ))}
      </div>
      <table className="visually-hidden">
        <caption>Invoices received per day, by current status</caption>
        <thead>
          <tr>
            <th scope="col">Day</th>
            {SERIES.map((series) => (
              <th scope="col" key={series.key}>{series.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {buckets.map((bucket) => (
            <tr key={bucket.date}>
              <th scope="row">{bucket.label}</th>
              {SERIES.map((series) => (
                <td key={series.key}>{bucket[series.key]}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
