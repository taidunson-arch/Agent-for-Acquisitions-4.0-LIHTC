import {inDemo,modeHref} from "@/lib/portfolio-mode";
import { Decision } from "@/components/deal/verdict";
import { useQueryClient } from "@tanstack/react-query";
import { type DealSummary, getGetPortfolioQueryKey, getGetCommitteeCaseQueryKey, getListDealsQueryKey, getListTemplatesQueryKey, getGetDealQueryKey, getListCommitteeQueryKey, useCreateDeal, useListDeals, useListTemplates, useUpdateDeal } from "@workspace/api-client-react";
import { useState } from "react";
import { Link, useLocation } from "wouter";
import { PageHead } from "@/components/shell";
import { Btn, ErrorState, Section, Sk } from "@/components/ui-kit";
import { useToast } from "@/hooks/use-toast";
import { head } from "@/lib/deal";
import { useAccess } from "@/lib/identity";
import { errorText, mult, num, STAGES, STAGE_LABEL, TYPE_LABEL, usd } from "@/lib/fmt";

export default function Pipeline() {
  const q = useListDeals();
  const { canEdit, isViewer } = useAccess();
  const samples = useListTemplates({ query: { queryKey: getListTemplatesQueryKey(), enabled: canEdit } });
  const create = useCreateDeal();
  const update = useUpdateDeal();
  const client = useQueryClient();
  const { toast } = useToast();
  const [, go] = useLocation();
  const [name, setName] = useState("");
  const [template, setTemplate] = useState("");
  const demo=template.startsWith("demo-");
  const add = () =>
    create.mutate(
      { data: { name: name.trim() || undefined, templateId: template || undefined } },
      {
        onSuccess: (d) => {
          client.invalidateQueries({ queryKey: getListDealsQueryKey() });
          go(`/deals/${d.id}`);
        },
        onError: (e) => toast({ title: "Could not create the deal", description: errorText(e), variant: "destructive" }),
      },
    );
  return (
    <>
      <PageHead kicker="Investment desk" title={inDemo ? "Demo pipeline" : "Deal pipeline"} />
      {canEdit && <Section title="New deal" className="mb-6">
        <div className="p-4 flex flex-wrap gap-2 items-center">
          <input className="field !w-64" aria-label="Deal name" placeholder="Deal name" maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />
          <select className="field !w-auto max-w-full" aria-label="Starting point" value={template} onChange={(e) => setTemplate(e.target.value)}>
            <option value="">Blank deal</option>
            {[true,false].map(isDemo => (
              <optgroup key={String(isDemo)} label={isDemo ? "Demo deals" : "Reference samples"}>
                {samples.data?.filter(t=>t.id.startsWith("demo-")===isDemo).map(t => (
                  <option key={t.id} value={t.id}>{t.name} ({TYPE_LABEL[t.dealType]}, {t.units} units)</option>
                ))}
              </optgroup>
            ))}
          </select>
          <Btn disabled={create.isPending} onClick={add}>{create.isPending ? "Underwriting…" : demo ? "Create demo deal" : "Create deal"}</Btn>
          <Link href="/intake"><Btn variant="line">Upload deal package</Btn></Link>
        </div>
        {samples.isError ? <p role="alert" className="px-4 pb-4 text-sm">Could not load samples. <button className="underline" onClick={()=>samples.refetch()}>Retry</button></p> :
          <p className="px-4 pb-4 text-sm text-muted-foreground" role="status">{inDemo ? "Changes stay in this practice portfolio. Use fictional data only." : demo ? <>This creates a copy in your live portfolio. It counts toward portfolio totals until you mark it Passed or delete it. <a className="underline" href={modeHref}>Use Demo Mode instead</a></> : <>Want to explore all four sample deals without changing live totals? <a href={modeHref} className="underline">Open Demo Mode</a></>}</p>}
      </Section>}
      {q.isLoading ? <Sk className="h-48" /> : q.isError ? <ErrorState onRetry={() => q.refetch()} /> : (
        <Section title="Pipeline" kicker={`${q.data?.length ?? 0} deals`}>
          <div className="overflow-auto">
            <table className="dt w-full">
              <thead><tr>{["Deal", "Type", "Units", "TDC", "Annual credit", "Min DCR", "Stage", "Verdict"].map((h) => <th key={h}>{h}</th>)}</tr></thead>
              <tbody>
                {q.data?.map((d) => (
                  <tr key={d.id}>
                    <td>{isViewer ? <b>{d.name}</b> : <Link className="underline font-semibold" href={`/deals/${d.id}`}>{d.name}</Link>}</td>
                    <td>{TYPE_LABEL[d.dealType ?? ""] ?? "—"}</td>
                    <td>{num(d.units)}</td>
                    <td>{usd(head(d).TDC_TOTAL, true)}</td>
                    <td>{usd(head(d).ANNUAL_CREDIT, true)}</td>
                    <td>{mult(head(d).DCR_MIN)}</td>
                    <td>
                      {!canEdit || d.stage === "closed" || d.stage === "ic_approved" ? STAGE_LABEL[d.stage] : (
                      <select className="field !w-auto !py-1" aria-label={`Stage for ${d.name}`} value={d.stage} disabled={update.isPending}
                        onChange={(e) => update.mutate({ id: d.id, data: { expectedUpdatedAt:d.updatedAt, stage: e.target.value as any } }, {
                          onSuccess: async (saved) => {
                            const key=getListDealsQueryKey();
                            await client.cancelQueries({queryKey:key});
                            client.setQueryData<DealSummary[]>(key,rows=>rows?.map(row=>row.id===saved.id && row.updatedAt<=saved.updatedAt?{...row,stage:saved.stage,updatedAt:saved.updatedAt}:row).sort((a,b)=>b.updatedAt.localeCompare(a.updatedAt)));
                            client.setQueryData(getGetDealQueryKey(d.id),saved);
                            client.invalidateQueries({queryKey:getGetCommitteeCaseQueryKey(d.id)});
                            client.invalidateQueries({queryKey:getListCommitteeQueryKey()});
                            client.invalidateQueries({queryKey:getGetPortfolioQueryKey()});
                          },
                          onError: (err) => {client.invalidateQueries({queryKey:getListDealsQueryKey()}); toast({ title: errorText(err), variant: "destructive" });},
                        })}>
                        {STAGES.filter((s) => s === d.stage || (s !== "ic_approved" && s !== "closed")).map((s) => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}
                      </select>
                      )}
                    </td>
                    <td><Decision deal={d} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!q.data?.length && <p className="p-4 text-sm">No deals yet. Start with a sample above.</p>}
        </Section>
      )}
    </>
  );
}
