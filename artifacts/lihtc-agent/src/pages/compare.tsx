import { Decision } from "@/components/deal/verdict";
import { useListDeals } from "@workspace/api-client-react";
import { useState } from "react";
import { PageHead } from "@/components/shell";
import { ErrorState, Section, Sk } from "@/components/ui-kit";
import { head } from "@/lib/deal";
import { METRICS } from "@/lib/metrics";

export default function Compare() {
  const q = useListDeals();
  const [picked, setPicked] = useState<string[]>([]);
  if (q.isLoading) return <Sk className="h-64" />;
  if (q.isError) return <ErrorState onRetry={() => q.refetch()} />;
  const ready = (q.data ?? []).filter((d) => d.headline);
  const chosen = ready.filter((d) => picked.includes(d.id));
  return (
    <>
      <PageHead kicker="Side by side" title="Compare deals" />
      <Section title="Select up to four" className="mb-6">
        <div className="p-4 flex flex-wrap gap-4">
          {ready.map((d) => (
            <label key={d.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={picked.includes(d.id)} disabled={!picked.includes(d.id) && picked.length >= 4}
                onChange={(e) => setPicked(e.target.checked ? [...picked, d.id] : picked.filter((x) => x !== d.id))} />
              {d.name}
            </label>
          ))}
          {!ready.length && <p className="text-sm">Underwrite a deal first.</p>}
        </div>
      </Section>
      {!!chosen.length && (
        <Section title="Comparison">
          <div className="overflow-auto">
            <table className="dt w-full">
              <thead><tr><th>Metric</th>{chosen.map((d) => <th key={d.id}>{d.name}</th>)}</tr></thead>
              <tbody>
                <tr><td>Verdict</td>{chosen.map((d) => <td key={d.id}><Decision deal={d} /></td>)}</tr>
                {METRICS.map(([label, key, format]) => (
                  <tr key={key}><td>{label}</td>{chosen.map((d) => <td key={d.id}>{format(head(d)[key])}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </>
  );
}
