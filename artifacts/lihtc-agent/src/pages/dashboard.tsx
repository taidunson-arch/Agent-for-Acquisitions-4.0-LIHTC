import {inDemo,modeHref} from "@/lib/portfolio-mode";
import { Decision } from "@/components/deal/verdict";
import { useListDeals } from "@workspace/api-client-react";
import { Link } from "wouter";
import { PageHead } from "@/components/shell";
import { Btn, Empty, ErrorState, Section, Sk, Stat } from "@/components/ui-kit";
import { head } from "@/lib/deal";
import { useAccess } from "@/lib/identity";
import { num, STAGES, STAGE_LABEL, usd } from "@/lib/fmt";

export default function Dashboard() {
  const q = useListDeals();
  const { canEdit, isViewer } = useAccess();
  if (q.isLoading) return <Sk className="h-64" />;
  if (q.isError) return <ErrorState onRetry={() => q.refetch()} />;
  const deals = q.data ?? [];
  const live = deals.filter((d) => d.stage !== "passed");
  const total = (key: string) => live.reduce((s, d) => s + (head(d)[key] || 0), 0);
  const units = live.reduce((s, d) => s + (d.units || 0), 0);
  const count = (v: string) => live.filter((d) => (head(d).MODEL_VERDICT ?? head(d).VERDICT) === v).length;
  const attention = live.filter((d) => !d.headline || !!d.exception || (head(d).MODEL_VERDICT ?? head(d).VERDICT) !== "Go");
  return (
    <>
      <PageHead kicker="Command center" title={inDemo ? "Demo portfolio" : "Affordable portfolio"} />
      <div className="grid grid-cols-2 lg:grid-cols-4 border-t border-l border-ink/25 mb-6">
        <Stat label="Active deals" value={num(live.length)} sub={`${num(units)} units`} />
        <Stat label="Total development cost" value={usd(total("TDC_TOTAL"), true)} />
        <Stat label="Tax credit equity" value={usd(total("TOTAL_TC_EQUITY"), true)} sub={`${usd(total("ANNUAL_CREDIT"), true)} annual credit`} />
        <Stat label="Model: Go · Conditional · No-Go" value={`${count("Go")} · ${count("Conditional")} · ${count("No-Go")}`} />
      </div>
      {!deals.length ? (
        <div className="panel">
          <Empty title="No deals yet" body={inDemo ? "Create another practice deal from the pipeline." : "Try all four fictional deals in Demo Mode or add your own deal to the pipeline."}
            action={<div className="flex flex-wrap justify-center items-center gap-2">
              {!inDemo && <a href={modeHref} className="bg-ink text-card px-4 py-2 text-sm">Open Demo Mode</a>}
              {canEdit && <><Link href="/pipeline"><Btn variant="line">Open pipeline</Btn></Link><Link href="/intake"><Btn variant="line">Upload package</Btn></Link></>}
            </div>} />
        </div>
      ) : (
        <div className="grid lg:grid-cols-[2fr_1fr] gap-6">
          <Section title="Needs attention" kicker={`${attention.length} deals`}>
            {attention.map((d) => (
              <Link key={d.id} href={isViewer ? "/pipeline" : `/deals/${d.id}`} className="flex items-center justify-between gap-3 px-4 py-3 border-b border-border hover:bg-muted">
                <div className="min-w-0">
                  <div className="font-semibold truncate">{d.name}</div>
                  <div className="font-mono text-[10px] uppercase text-muted-foreground">
                    {d.headline ? `${head(d).FAIL_COUNT} fail · ${head(d).WARN_COUNT} warn` : "Inputs incomplete"}
                  </div>
                </div>
                <Decision deal={d} />
              </Link>
            ))}
            {!attention.length && <p className="p-4 text-sm">Every active deal is a Go.</p>}
          </Section>
          <Section title="Stages">
            {STAGES.map((s) => (
              <div key={s} className="flex justify-between px-4 py-2 border-b border-border font-mono text-xs uppercase">
                <span>{STAGE_LABEL[s]}</span>
                <span>{deals.filter((d) => d.stage === s).length}</span>
              </div>
            ))}
          </Section>
        </div>
      )}
    </>
  );
}
