import {apiBase,inDemo} from "@/lib/portfolio-mode";
import {useAI} from "@/hooks/use-ai";
import { Decision, ExceptionNotice } from "@/components/deal/verdict";
import { useQueryClient } from "@tanstack/react-query";
import {
  getGetDealQueryKey, getListDealsQueryKey, getListCommitteeQueryKey, useDeleteDeal, useGetDeal, useListBuyBoxes, useUnderwriteDeal, useUpdateDeal,
  type Deal, type DealUpdate,
} from "@workspace/api-client-react";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation, useParams } from "wouter";
import { CommitteeTab } from "@/components/deal/committee";
import { Inputs } from "@/components/deal/inputs";
import { Compliance, ProForma, Risk, Sources, Summary } from "@/components/deal/results";
import { PageHead } from "@/components/shell";
import { Btn, ErrorState, Section, Sk } from "@/components/ui-kit";
import { useToast } from "@/hooks/use-toast";
import { fit, type Any } from "@/lib/deal";
import { errorText, STAGES, STAGE_LABEL, TYPE_LABEL } from "@/lib/fmt";
import { useAccess } from "@/lib/identity";
import { METRICS } from "@/lib/metrics";

const TABS = ["Summary", "Compliance", "Sources", "Pro forma", "Scenarios", "Inputs", "Diligence", "Analyst", "Committee"];

export default function DealPage() {
  const { id } = useParams<{ id: string }>();
  const q = useGetDeal(id, { query: { queryKey: getGetDealQueryKey(id), enabled: !!id, refetchOnMount:"always" } });
  if (q.isLoading) return <Sk className="h-96" />;
  if (q.isError || !q.data) return <ErrorState title="Deal not available" onRetry={() => q.refetch()} />;
  return <Workbench key={id} deal={q.data} />;
}

function Workbench({ deal }: { deal: Deal }) {
  const client = useQueryClient();
  const { toast } = useToast();
  const [, go] = useLocation();
  const me = useAccess();
  const closed = deal.stage === "closed";
  const canEdit = me.canEdit && !closed;
  const asked = new URLSearchParams(window.location.search).get("tab");
  const [tab, setTab] = useState(asked && TABS.includes(asked) ? asked : deal.results || !canEdit ? "Summary" : "Inputs");
  const [draftVersion, setDraftVersion] = useState<string | null>(null);
  const dirty = draftVersion !== null;
  const setDirty = (value:boolean) => setDraftVersion(old => value ? old ?? deal.updatedAt ?? "" : null);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = true; };
    const leave = (e: MouseEvent) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || !(e.target instanceof Element)) return;
      const link = e.target.closest("a[href]");
      if (link && link.getAttribute("target") !== "_blank" && !link.hasAttribute("download") && !link.hasAttribute("data-mode-switch") && !confirm("Discard unsaved input changes and leave this deal?")) {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    // Same-document Back/Forward doesn't fire beforeunload. Intercept before
    // the router unmounts this workbench, including browsers without Navigation API.
    const current = window.location.href;
    const state = window.history.state;
    const traverse = (event: PopStateEvent) => {
      if (window.location.href === current || confirm("Discard unsaved inputs and leave this deal?")) return;
      event.stopImmediatePropagation();
      window.history.pushState(state, "", current);
    };
    window.addEventListener("popstate", traverse, true);
    window.addEventListener("beforeunload", warn);
    document.addEventListener("click", leave, true);
    return () => {
      window.removeEventListener("popstate", traverse, true);
      window.removeEventListener("beforeunload", warn);
      document.removeEventListener("click", leave, true);
    };
  }, [dirty]);
  const [exporting, setExporting] = useState(false);
  const boxes = useListBuyBoxes();
  const update = useUpdateDeal();
  const remove = useDeleteDeal();
  const run = useUnderwriteDeal();
  const review = useAI<Deal>();
  const r = deal.results as Any | null;

  const info = (deal.spec as Any).deal ?? {};
  const box = boxes.data?.find((b) => b.id === deal.buyBoxId);

  const fail = (title: string) => (e: unknown) => toast({ title, description: errorText(e), variant: "destructive" });
  const store = (d: Deal) => {
    client.setQueryData(getGetDealQueryKey(deal.id), d);
    client.invalidateQueries({ queryKey: getListCommitteeQueryKey() });
    client.invalidateQueries({ queryKey: getListDealsQueryKey() });
  };
  const patch = (data: DealUpdate, done?: (d: Deal) => void) =>
    update.mutate({ id: deal.id, data:{...data,expectedUpdatedAt:draftVersion ?? deal.updatedAt} }, { onSuccess: (d) => { store(d); done?.(d); }, onError: (e) => {fail("Not saved")(e); client.invalidateQueries({queryKey:getGetDealQueryKey(deal.id)}); client.invalidateQueries({queryKey:getListDealsQueryKey()}); client.invalidateQueries({queryKey:getListCommitteeQueryKey()});} });

  async function download(closing = false) {
    setExporting(true);
    try {
      const res = await fetch(`${apiBase}/api/deals/${deal.id}/workbook${closing ? "?version=closing" : ""}`);
      if (!res.ok) throw { data: await res.json().catch(() => ({})) };
      if(res.headers.get("X-Workbook-Origin")==="reconstruction")toast({title:"Reconstructed workbook", description:"The original workbook was not archived. This is a newly checked reconstruction, not the signed original."});
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = res.headers.get("content-disposition")?.match(/filename="?([^";]+)/)?.[1] ?? "LIHTC_Model.xlsx";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      fail("Export failed")(e);
    }
    setExporting(false);
  }

  return (
    <>
      <PageHead kicker={`${TYPE_LABEL[info.deal_type] ?? "Draft"} · ${info.total_units || 0} units · ${info.deal_state || "State not set"}`} title={deal.name}
        action={
          <div className="flex flex-wrap gap-2 items-center">
            <Decision deal={deal} large />
            {canEdit && <Btn variant="line" disabled={dirty || update.isPending || run.isPending} onClick={() => run.mutate({ id: deal.id }, { onSuccess: store, onError: fail("Underwriting failed") })}>{run.isPending ? "Underwriting…" : "Re-run"}</Btn>}
            <Btn disabled={!r || exporting || r.qc.status === "FAIL"} onClick={() => download()}>{exporting ? "Preparing…" : r && !r.runId && r.qc.status!=="FAIL" ? "Reconstruct Excel copy" : r?.approvedRunId ? "Approved Excel" : "Excel model"}</Btn>
            {closed && r?.approvedRunId && r.approvedRunId!==r.runId && <Btn disabled={exporting} variant="line" onClick={()=>download(true)}>Closing Excel</Btn>}
            <Btn variant="line" disabled={!r || r.qc.status === "FAIL"} onClick={() => window.print()}>Print IC memo</Btn>
          </div>
        } />
      <div className="flex flex-wrap gap-3 items-center mb-4 text-sm">
        <label>Stage <select className="field !w-auto ml-1" value={deal.stage} disabled={dirty || update.isPending || closed || (deal.stage === "ic_approved" ? me.role !== "approver" : !me.canEdit)} onChange={(e) => patch({ stage: e.target.value as DealUpdate["stage"] })}>
          {STAGES.filter((s) => s === deal.stage || (s === "closed" ? me.role === "approver" && deal.stage === "ic_approved" : me.canEdit && deal.stage !== "ic_approved" && s !== "ic_approved")).map((s) => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}
        </select></label>
        <label>Buy box <select className="field !w-auto ml-1" value={deal.buyBoxId ?? ""} disabled={dirty || update.isPending || !canEdit} onChange={(e) => patch({ buyBoxId: e.target.value || null })}>
          <option value="">None</option>
          {boxes.data?.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select></label>
        {me.isAdmin && !closed && <Btn variant="ghost" className="ml-auto" onClick={() => confirm(`Permanently delete ${deal.name}?`) && remove.mutate({ id: deal.id }, {
          onSuccess: () => { client.invalidateQueries({ queryKey: getListDealsQueryKey() }); go("/pipeline"); },
          onError: fail("Not deleted"),
        })}>Delete deal</Btn>}
      </div>
      {Array.isArray(deal.spec.notes) && String(deal.spec.notes[0]).startsWith("Fictional demo only.") && (
        <div className="panel p-4 mb-4 text-sm space-y-1">
          <strong>Demo walkthrough · {info.address}</strong>
          <p>{String(deal.spec.notes[1] ?? "")}</p>
          <p className="text-muted-foreground">{String(deal.spec.notes[0])}</p>
        </div>
      )}
      {!!box && !!r && (
        <div className="panel p-3 mb-4 flex flex-wrap gap-4 text-sm">
          <b>{box.name}:</b>
          {fit(deal, box).map((c) => <span key={c.label} className={c.ok ? "text-gain" : "text-signal"}>{c.ok ? "✓ Meets" : "✗ Misses"} {c.label}</span>)}
        </div>
      )}
      {r && r.qc.status === "FAIL" && (
        <div className="border border-signal bg-signal/10 p-3 mb-4 text-sm">
          <b>Failed quality control. These figures are not deliverable.</b>
          <ul className="list-disc pl-5">{r.qc.problems.filter((p: Any) => p.status === "FAIL").map((p: Any) => <li key={p.check}>{p.check}</li>)}</ul>
        </div>
      )}
      {!!deal.missing?.length && <div className="border border-gold bg-gold/10 p-3 mb-4 text-sm"><b>Needed for underwriting:</b> {deal.missing.join(", ")}.</div>}
      {!!deal.inputWarnings?.length && <div role="alert" className="border border-gold bg-gold/10 p-3 mb-4 text-sm break-words">
        <b>Check saved inputs</b>
        <ul className="list-disc pl-5">{deal.inputWarnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
      </div>}
      {dirty && <div className="panel p-3 mb-4 text-sm flex flex-wrap gap-3 justify-between">
        <span>Unsaved inputs. Results reflect the last save.</span>
        <button disabled={update.isPending} className="underline" onClick={() => confirm("Discard unsaved inputs?") && (update.reset(), setDirty(false))}>Discard changes</button>
      </div>}
      <div role="tablist" className="flex flex-wrap border-b border-ink mb-6">
        {TABS.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`px-4 py-2 font-mono text-[11px] uppercase tracking-wider ${tab === t ? "bg-ink text-card" : "hover:bg-muted"}`}>{t}</button>
        ))}
      </div>
      <fieldset hidden={tab !== "Inputs"} disabled={!canEdit || update.isPending || run.isPending} className="min-w-0">
        {update.isError && <p role="alert" className="text-signal mb-4 break-words">{errorText(update.error)}</p>}
        {dirty && deal.updatedAt && draftVersion !== deal.updatedAt && <div role="alert" className="p-3 mb-4 border border-signal">A newer version was saved. Copy your edits first, then <button className="underline" onClick={() => {if(confirm("Discard local edits and load the latest saved inputs?")) setDirty(false);}}>discard local edits and load the latest inputs</button>.</div>}
        <Inputs dirty={dirty} onDirty={setDirty} spec={deal.spec as Any} saving={update.isPending}
          onSave={(spec) => patch({ spec }, (d) => {
            setDirty(false);
            toast({ title: d.results ? "Saved and underwritten" : "Saved. More inputs are needed to underwrite." });
            if (d.results) setTab("Summary");
          })} />
      </fieldset>
      {tab === "Inputs" ? null : tab === "Committee" ? dirty ? <p>Save your inputs before signing.</p> : <CommitteeTab deal={deal} /> : tab === "Diligence" ? (
        <Section title="Diligence checklist" kicker={`${deal.checklist.filter((c) => c.done).length} of ${deal.checklist.length}`}>
          {deal.checklist.map((c) => (
            <label key={c.id} className="flex gap-3 items-center px-4 py-3 border-b border-border text-sm">
              <input type="checkbox" checked={c.done} disabled={dirty || !canEdit || update.isPending}
                onChange={() => patch({ checklist: deal.checklist.map((x) => (x.id === c.id ? { ...x, done: !x.done } : x)) })} />
              <span className="eyebrow w-20">{c.category}</span>
              <span className={c.done ? "line-through text-muted-foreground" : ""}>{c.title}</span>
            </label>
          ))}
        </Section>
      ) : !r ? (
        <div className="panel p-6 text-sm">This deal has not been underwritten. Complete the required fields on the Inputs tab, or press Re-run to see what is missing.</div>
      ) : tab === "Summary" ? <Summary r={r} /> : tab === "Compliance" ? <Compliance r={r} /> : tab === "Sources" ? <Sources r={r} />
        : tab === "Pro forma" ? <ProForma r={r} /> : tab === "Scenarios" ? <Risk r={r} /> : (
          <Section title="Analyst review" kicker="AI commentary on the model's numbers"
            action={canEdit && <Btn disabled={dirty || update.isPending || run.isPending || review.isPending} onClick={() => review.run(`deals/${deal.id}/analyst`,store,undefined,deal.updatedAt)}>{review.isPending ? "Reviewing…" : deal.review ? "Run again" : "Request review"}</Btn>}>
            {review.status && <div className="p-4" role="status">{review.status} <button className="underline" onClick={review.cancel}>Cancel</button></div>}
            {review.error && <p className="p-4 text-signal" role="alert">{review.error}</p>}
            <div className="p-4 whitespace-pre-wrap font-editorial text-[16px] leading-relaxed">{deal.review ?? "No review yet. The analyst explains the verdict and open items; it cannot change any number."}</div>
          </Section>
        )}
      {r && r.qc.status !== "FAIL" && createPortal(<Memo deal={deal} r={r} />, document.body)}
    </>
  );
}

/** Hidden on screen; the print stylesheet shows only this. */
function Memo({ deal, r }: { deal: Deal; r: Any }) {
  const info = (deal.spec as Any).deal;
  const notes: string[] = (deal.spec as Any).notes ?? [];
  return (
    <div className="ic-print">
      <h4>{inDemo && "DEMO · "}ACQ/4.0 LIHTC · INVESTMENT COMMITTEE MEMO</h4>
      <h1>{deal.name}</h1>
      <p>{TYPE_LABEL[info.deal_type]} · {info.total_units} units · {info.sponsor} · {info.address}</p>
      <p><b>Model verdict: {r.headline.MODEL_VERDICT ?? (deal.exception ? "Unknown" : r.headline.VERDICT)}</b> ({r.headline.FAIL_COUNT} fail, {r.headline.WARN_COUNT} warn). Underwritten {info.build_date}.</p>
      <ExceptionNotice value={deal.exception} />
      <h3>Key figures</h3>
      <table className="dt w-full"><tbody>{METRICS.map(([label, key, format]) => <tr key={key}><td>{label}</td><td>{format(r.headline[key])}</td></tr>)}</tbody></table>
      <h3>Sources</h3>
      <Sources r={r} />
      <h3>Open items</h3>
      {r.tests.filter((t: Any) => t.status === "FAIL" || t.status === "WARN").map((t: Any) => <p key={t.id}><b>{t.status}</b> {t.id}: {t.name} ({t.threshold})</p>)}
      {!!notes.length && <><h3>Analyst notes and aggressive positions</h3>{notes.map((n, i) => <p key={i}>{n}</p>)}</>}
      {deal.review && <><h3>Analyst review</h3><p style={{ whiteSpace: "pre-wrap" }}>{deal.review}</p></>}
      <p><i>Practitioner reference only. Not legal, tax or financial advice. Eligible basis, applicable fraction and credit require cost certification and review by a §42 CPA and tax counsel.</i></p>
    </div>
  );
}
