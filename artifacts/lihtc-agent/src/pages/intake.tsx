import {useAI} from "@/hooks/use-ai";
import { useQueryClient } from "@tanstack/react-query";
import { getListDealsQueryKey, useCreateDeal, type IntakeDraft } from "@workspace/api-client-react";
import { useState } from "react";
import { useLocation } from "wouter";
import { PageHead } from "@/components/shell";
import { Btn, Section } from "@/components/ui-kit";
import { useToast } from "@/hooks/use-toast";
import { readSource } from "@/intake/files";
import { errorText, num, usd } from "@/lib/fmt";

type Doc = { fileName: string; text: string };

export default function Intake() {
  const extract = useAI<IntakeDraft>();
  const create = useCreateDeal();
  const client = useQueryClient();
  const { toast } = useToast();
  const [, go] = useLocation();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [draft, setDraft] = useState<IntakeDraft | null>(null);
  const [name, setName] = useState("");
  const [reading, setReading] = useState(false);
  const fail = (title: string, description: string) => toast({ title, description, variant: "destructive" });

  async function add(files: FileList | null) {
    setReading(true);
    const next = [...docs];
    for (const file of Array.from(files ?? [])) {
      try {
        for (const s of await readSource(file)) next.push({ fileName: s.fileName, text: s.text });
      } catch (e) {
        fail(file.name, (e as Error).message);
      }
    }
    setDocs(next);
    setDraft(null);
    setReading(false);
  }

  // Keep original text locally so removing a sheet restores the remaining documents’ allowance.
  let left=160000;
  const documents=[...docs];
  docs.map((d,i)=>({d,i})).sort((a,b)=>a.d.text.length-b.d.text.length).forEach(({d,i},j)=>{
    let n=Math.min(d.text.length,Math.floor(left/(docs.length-j)));
    if(n<d.text.length && /[\uD800-\uDBFF]/.test(d.text[n-1]))n--;
    documents[i]={...d,text:d.text.slice(0,n)};left-=n;
  });
  const spec = (draft?.spec ?? {}) as Record<string, any>;
  const mix: any[] = spec.unit_mix ?? [];
  const budget: any[] = spec.budget ?? [];
  return (
    <>
      <PageHead kicker="Intake" title="Deal package" />
      <Section title="Documents" kicker="Rent roll, budget, term sheets, award letters" className="mb-6">
        <div className="p-4 space-y-3">
          <input type="file" multiple accept=".pdf,.xlsx,.csv,.tsv,.txt" aria-label="Deal documents" disabled={reading || extract.isPending || create.isPending} onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
          <p className="text-xs text-muted-foreground">PDF, Excel, CSV or text. Document text is sent to an AI model to extract figures; your original files are not stored.</p>
          {docs.map((d, i) => (
            <div key={i} className="flex justify-between border border-border px-3 py-2 text-sm">
              <span className="break-all">{d.fileName}{docs.length<=8 && documents[i].text.length<d.text.length && <small className="block">First {documents[i].text.length.toLocaleString()} characters included; final {(d.text.length-documents[i].text.length).toLocaleString()} omitted.</small>}</span>
              <button disabled={reading || extract.isPending || create.isPending} className="underline" onClick={() => { setDocs(docs.filter((_, j) => j !== i)); setDraft(null); }}>Remove</button>
            </div>
          ))}
          {docs.length>8 && <p role="alert">Remove {docs.length-8} documents or sheets to meet the eight-document limit.</p>}
          <Btn disabled={!docs.length || docs.length>8 || extract.isPending || reading || create.isPending}
            onClick={() => {setDraft(null);extract.run("intake",r=>{setDraft(r);setName((r.spec as any).deal?.deal_name ?? "")},{documents});}}>
            {reading ? "Reading files…" : extract.isPending ? "Extracting…" : "Extract deal inputs"}
          </Btn>
          {extract.status && <div role="status">{extract.status} <button className="underline" onClick={extract.cancel}>Cancel</button></div>}
          {extract.error && <p role="alert" className="text-signal">{extract.error}</p>}
        </div>
      </Section>
      {draft && (
        <Section title="Review before creating" kicker="Only figures stated in your documents">
          <div className="p-4 space-y-4 text-sm">
            <label className="block max-w-sm"><span className="eyebrow block mb-1">Deal name</span>
              <input className="field" maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <div className="grid sm:grid-cols-3 gap-3 font-mono text-xs">
              <div>Units: {num(spec.deal?.total_units || null)}</div>
              <div>Unit types: {mix.length}</div>
              <div>Budget: {budget.length} lines, {usd(budget.reduce((s, b) => s + (Number(b.amount) || 0), 0))}</div>
            </div>
            {!!draft.missing.length && <div className="border border-gold bg-gold/10 p-3"><b>Still needed before underwriting:</b> {draft.missing.join(", ")}. You can add these on the deal's Inputs tab.</div>}
            {!!draft.warnings.length && <ul className="list-disc pl-5">{draft.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
            <details><summary className="cursor-pointer underline">All extracted inputs</summary>
              <pre className="mt-2 text-xs overflow-auto max-h-96 bg-muted p-3">{JSON.stringify(spec, null, 2)}</pre>
            </details>
            <Btn disabled={create.isPending} onClick={() => create.mutate({ data: { name: name.trim() || undefined, spec: draft.spec } }, {
              onSuccess: (d) => { client.invalidateQueries({ queryKey: getListDealsQueryKey() }); go(`/deals/${d.id}`); },
              onError: (e) => fail("Could not create the deal", errorText(e)),
            })}>{create.isPending ? "Creating…" : "Create deal"}</Btn>
          </div>
        </Section>
      )}
    </>
  );
}
