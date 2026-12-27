import { ExceptionNotice } from "@/components/deal/verdict";
import { getGetPortfolioQueryKey, useGetPortfolio } from "@workspace/api-client-react";
import { PageHead } from "@/components/shell";
import { Bar, Empty, ErrorState, Section, Sk, Stat, Verdict } from "@/components/ui-kit";
import { num, pct, usd } from "@/lib/fmt";

export default function Concentration() {
  // Deals change on other screens, so always reload on arrival.
  const q = useGetPortfolio({ query: { queryKey: getGetPortfolioQueryKey(), refetchOnMount: "always" } });
  if (q.isLoading) return <Sk className="h-64" />;
  if (q.isError || !q.data) return <ErrorState onRetry={() => q.refetch()} />;
  const p = q.data;
  const flags = p.dimensions.flatMap((d) => d.buckets.filter((b) => b.flagged).map((b) => ({ ...b, label: d.label })));
  return (
    <>
      <PageHead kicker="Portfolio roll-up" title="Concentration risk" />
      <p className="text-sm text-muted-foreground mb-4">
        Covers underwritten deals in every stage except Passed. Shares are of total development cost. Verdict shares use the model before overrides.
        Left out: {num(p.notUnderwritten)} not yet underwritten, {num(p.passed)} passed.
      </p>
      {p.qcFailed > 0 && <p className="text-sm text-signal mb-4">Included deals whose model failed quality control: {p.qcFailed}. Treat their figures with caution.</p>}
      {!p.dealsCounted ? (
        <Section title="Portfolio"><Empty title="Nothing to roll up" body="Underwrite a deal to see where the portfolio is concentrated." /></Section>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-2 lg:grid-cols-5 border-t border-l border-ink/25">
            <Stat label="Deals counted" value={num(p.dealsCounted)} />
            <Stat label="Total development cost" value={usd(p.totalTdc, true)} />
            {p.verdicts.map((v) => (
              <Stat key={v.verdict} label={`${v.verdict} share of cost`} value={pct(v.tdcShare, 0)} sub={`${v.deals} deal(s) · ${usd(v.tdc, true)}`} />
            ))}
          </div>
          {!!p.exceptions?.length && <Section title="Analyst overrides">{p.exceptions.map((e,i) => <div key={i} className="p-3 border-b border-border"><b>{e.name}</b><ExceptionNotice value={e} /></div>)}</Section>}
          <Section title="Concentration flags" kicker={`${pct(p.warnShare, 0)} of cost or more`}>
            <div className="p-4 text-sm space-y-1">
              {flags.map((f) => (
                <p key={f.label + f.bucket} className="text-signal">{f.label}: <b>{f.bucket}</b> holds {pct(f.tdcShare, 0)} of cost across {f.deals} deal(s).</p>
              ))}
              {!flags.length && <p>{p.dealsCounted < 2 ? "Flags need at least two underwritten deals." : "No named state, syndicator or lender reaches the threshold."}</p>}
            </div>
          </Section>
          {p.dimensions.map((d) => (
            <Section key={d.key} title={d.label}>
              <div className="overflow-auto">
                <table className="dt w-full">
                  <thead><tr><th>{d.label}</th><th>Deals</th><th>TDC</th><th>Share of cost</th><th>Verdict mix (deals · share of this cost)</th></tr></thead>
                  <tbody>
                    {d.buckets.map((b) => (
                      <tr key={b.bucket}>
                        <td className={b.flagged ? "font-semibold text-signal" : undefined}>{b.bucket}{b.flagged && " (flagged)"}</td>
                        <td>{num(b.deals)}</td>
                        <td>{usd(b.tdc, true)}</td>
                        <td>
                          <div className="flex items-center justify-end gap-2">
                            <div className="w-24"><Bar value={b.tdcShare} max={1} tone={b.flagged ? "signal" : "ink"} /></div>
                            <span className="w-12">{pct(b.tdcShare)}</span>
                          </div>
                        </td>
                        <td>
                          <div className="flex justify-end gap-3">
                            {b.verdicts.filter((v) => v.deals).map((v) => (
                              <span key={v.verdict} className="inline-flex items-center gap-1 whitespace-nowrap"><Verdict v={v.verdict} />{v.deals} · {pct(v.tdcShare, 0)}</span>
                            ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Section>
          ))}
        </div>
      )}
    </>
  );
}
