import { useQueryClient } from "@tanstack/react-query";
import {
  getGetCommitteeCaseQueryKey, getGetDealQueryKey, getListCommitteeQueryKey, getListDealsQueryKey, useGetCommitteeCase, useSignCommittee,
  type Deal, type SignatureInput, type Signature, useGetSubmission,
} from "@workspace/api-client-react";
import { useState } from "react";
import { Btn, ErrorState, Section, Sk, Verdict } from "@/components/ui-kit";
import { useToast } from "@/hooks/use-toast";
import { errorText, mult, usd } from "@/lib/fmt";
import { useAccess } from "@/lib/identity";

const LABEL = { submit: "Submit to committee", review: "Recommend approval", approve: "Approve", return: "Return" };
const DONE: Record<string, string> = { submit: "Submitted", review: "Recommended", approve: "Approved", return: "Returned" };

export function CommitteeTab({ deal }: { deal: Deal }) {
  const key = getGetCommitteeCaseQueryKey(deal.id);
  const q = useGetCommitteeCase(deal.id, { query: { queryKey: [...key, deal.updatedAt], refetchOnMount: "always" } });
  const sign = useSignCommittee();
  const client = useQueryClient();
  const { toast } = useToast();
  const me = useAccess();
  const [note, setNote] = useState("");
  const [accepted,setAccepted] = useState("");
  if (q.isLoading) return <Sk className="h-64" />;
  if (q.isError || !q.data) return <ErrorState onRetry={() => q.refetch()} />;
  const c = q.data;
  const refresh = () => {
    client.invalidateQueries({ queryKey: key });
    client.invalidateQueries({ queryKey: getGetDealQueryKey(deal.id) });
    client.invalidateQueries({ queryKey: getListDealsQueryKey() });
    client.invalidateQueries({ queryKey: getListCommitteeQueryKey() });
  };
  if (c.updatedAt !== deal.updatedAt) return <Btn onClick={refresh}>Case changed · Refresh before signing</Btn>;
  const keyToAccept = c.revision + (c.events[0]?.id ?? "");
  const needsAcceptance = !!deal.exception && c.allowed.some(a => a === "review" || a === "approve");
  const act = (action: SignatureInput["action"]) =>
    sign.mutate({ id: deal.id, data: { action, acceptOverride:accepted === keyToAccept, revision: c.revision, last: c.events[0]?.id ?? "", note: note.trim() } }, {
      onSuccess: () => { setNote(""); setAccepted(""); refresh(); },
      onError: (e) => { refresh(); toast({ title: errorText(e), variant: "destructive" }); },
    });
  return (
    <div className="space-y-6">
      <Section title="Committee status" kicker={c.status}>
        <div className="p-4 space-y-3 text-sm">
          {c.blocks.length ? (
            <div className="border border-signal bg-signal/10 p-3">
              <b>Cannot be recommended or approved yet.</b> It can still be submitted for feedback.
              <ul className="list-disc pl-5">{c.blocks.map((b) => <li key={b}>{b}</li>)}</ul>
            </div>
          ) : <p>Nothing blocks approval.</p>}
          {needsAcceptance && <label className="flex items-start gap-2"><input type="checkbox" checked={accepted===keyToAccept} onChange={e=>setAccepted(e.target.checked ? keyToAccept : "")} />I accept the analyst override to {deal.exception?.requested} and the written justification for this case.</label>}
          {c.allowed.length ? (
            <>
              <textarea className="field h-24" aria-label="Decision note" maxLength={4000} placeholder="Explain this decision (required)" value={note} onChange={(e) => setNote(e.target.value)} />
              <div className="flex gap-2">
                {c.allowed.map((a) => <Btn key={a} variant={a === "return" ? "line" : "ink"} disabled={!note.trim() || sign.isPending || (needsAcceptance && a !== "return" && accepted !== keyToAccept)} onClick={() => act(a)}>{LABEL[a]}</Btn>)}
              </div>
            </>
          ) : (
            <p className="text-muted-foreground">No signature is open to you ({me.role}). Submit, review and approval must come from an analyst, a reviewer and an approver who are three different people.</p>
          )}
        </div>
      </Section>
      <Section title="Signed register" kicker="Newest first">
        {c.events.map((e) => {

          return (
            <div key={e.id} className="px-4 py-3 border-b border-border text-sm">
              <div className="flex flex-wrap gap-2 justify-between">
                <b>{DONE[e.action]} · {e.actor} ({e.role})</b>
                <span className="font-mono text-xs">{new Date(e.at).toLocaleString()}{e.revision !== c.revision && " · earlier version"}</span>
              </div>
              <p className="whitespace-pre-wrap">{e.note}</p>
              {e.hasSnapshot && <Submission id={deal.id} e={e} />}
            </div>
          );
        })}
        {!c.events.length && <p className="p-4 text-sm">No signatures yet.</p>}
      </Section>
    </div>
  );
}

function Submission({ id, e }: { id: string; e: Signature }) {
  const [open, setOpen] = useState(false);
  const q = useGetSubmission(id, e.id, { query: { enabled: open, staleTime: Infinity } });
  const s = q.data as any;
  return (
    <details className="mt-1" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer underline">Case as submitted</summary>
      {open &&
        (q.isError ? (
          <ErrorState onRetry={() => q.refetch()} />
        ) : !s ? (
          <Sk className="h-12" />
        ) : (
          <div className="flex flex-wrap gap-4 items-center mt-2 font-mono text-xs">
            Model:{" "}
            <Verdict
              v={s.headline?.MODEL_VERDICT ?? (s.spec?.verdict_override ? "Unknown" : (s.headline?.VERDICT ?? "Draft"))}
            />
            <span>TDC {usd(s.headline?.TDC_TOTAL)}</span>
            <span>Credit {usd(s.headline?.ANNUAL_CREDIT)}</span>
            <span>Deferred fee {usd(s.headline?.DEFERRED_DEV_FEE)}</span>
            <span>Min DCR {mult(s.headline?.DCR_MIN)}</span>
            {s.spec?.verdict_override && (
              <span className="text-signal">
                Analyst override: {s.spec.verdict_override} · Effective: {s.headline?.VERDICT ?? "Draft"} · Reason:{" "}
                {s.spec.verdict_override_reason || "no reason given"}
              </span>
            )}
            <button
              className="underline"
              onClick={() => {
                const url = URL.createObjectURL(
                  new Blob([JSON.stringify({ ...e, snapshot: s }, null, 2)], { type: "application/json" }),
                );
                const a = document.createElement("a");
                a.href = url;
                a.download = `committee-case-${e.id.slice(0, 8)}.json`;
                a.click();
                setTimeout(() => URL.revokeObjectURL(url), 1000);
              }}
            >
              Download record
            </button>
          </div>
        ))}
    </details>
  );
}
