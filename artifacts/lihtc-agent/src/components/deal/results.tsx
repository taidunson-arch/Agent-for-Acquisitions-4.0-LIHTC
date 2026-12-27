import { Section, Stat, Verdict } from "@/components/ui-kit";
import type { Any } from "@/lib/deal";
import { mult, num, pct, usd } from "@/lib/fmt";

export function Summary({ r }: { r: Any }) {
  const h = r.headline;
  const flags = r.tests.filter((t: Any) => t.status === "FAIL" || t.status === "WARN").sort((a: Any, b: Any) => a.status.localeCompare(b.status));
  const row = (label: string, value: string) => (
    <div key={label} className="flex justify-between gap-3 px-4 py-2 border-b border-border text-sm"><span>{label}</span><span className="num">{value}</span></div>
  );
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 border-t border-l border-ink/25">
        <Stat label="Total development cost" value={usd(h.TDC_TOTAL, true)} sub={`${usd(h.TDC_PER_UNIT)} / unit`} />
        <Stat label="Annual federal credit" value={usd(h.ANNUAL_CREDIT, true)} sub={`${usd(h.TOTAL_TC_EQUITY, true)} equity`} />
        <Stat label="Deferred developer fee" value={usd(h.DEFERRED_DEV_FEE, true)} sub={`${pct(h.DDF_PCT_OF_FEE)} of fee · ${h.FUNDED_POSITION}`} />
        <Stat label="Minimum DCR" value={mult(h.DCR_MIN)} sub={`Year ${h.DCR_MIN_YEAR} · Year 1 ${mult(h.DCR_Y1)}`} tone={h.DCR_MIN < 1 ? "signal" : undefined} />
      </div>
      <div className="grid lg:grid-cols-2 gap-6">
        <Section title="§42 credit chain">
          {row("Eligible basis", usd(h.ELIGIBLE_BASIS))}
          {row("Acquisition basis", usd(h.ACQ_BASIS))}
          {row("Basis boost", mult(h.BOOST_MULT))}
          {row("Applicable fraction", pct(h.APPLICABLE_FRACTION, 2))}
          {row("Qualified basis", usd(h.QUALIFIED_BASIS))}
          {row("Annual credit", usd(h.ANNUAL_CREDIT))}
          {row("Credit pricing", `$${h.CREDIT_PRICING}`)}
          {row("Net equity", usd(h.NET_EQUITY))}
          {row("Bond test", h.BOND_STATUS === "PASS" || h.BOND_STATUS === "FAIL" || h.BOND_STATUS === "WARN" ? `${pct(h.BOND_TEST_PCT)} vs ${pct(h.BOND_CONTROL)} · ${h.BOND_STATUS}` : String(h.BOND_STATUS ?? "N/A"))}
          {row("Set-aside test", String(h.SETASIDE_STATUS))}
        </Section>
        <Section title="Operations, debt and returns">
          {row("Stabilized NOI", usd(h.NOI))}
          {row("Year-1 NOI as modeled", usd(h.NOI_Y1_MODELED))}
          {row("Expense ratio", pct(h.EXP_RATIO_STAB))}
          {row("Permanent loan", usd(h.PERM_LOAN))}
          {row("Construction loan", usd(h.CONSTR_LOAN))}
          {row("Capitalized interest", usd(h.CONSTR_INTEREST))}
          {row("Deferred fee paid off", h.DDF_PAYOFF_YEAR === 99 ? "Not by Year 15" : `Year ${h.DDF_PAYOFF_YEAR}`)}
          {row("LP IRR", pct(h.LP_IRR, 2))}
          {row("LP equity multiple", mult(h.LP_EM))}
          {row("Developer fee recovery", pct(h.FEE_RECOVERY))}
        </Section>
      </div>
      <Section title="Open items" kicker={`${h.FAIL_COUNT} fail · ${h.WARN_COUNT} warn`}>
        {flags.map((t: Any) => (
          <div key={t.id} className="flex gap-3 items-start px-4 py-3 border-b border-border">
            <Verdict v={t.status} />
            <div className="text-sm"><b>{t.id} · {t.name}</b><div className="text-muted-foreground">{t.why} Threshold: {t.threshold}.</div></div>
          </div>
        ))}
        {!flags.length && <p className="p-4 text-sm">No open items.</p>}
      </Section>
    </div>
  );
}

const testValue = (v: unknown) => (typeof v === "number" ? num(v, Math.abs(v) < 10 ? 3 : 0) : String(v ?? "—"));

export function Compliance({ r }: { r: Any }) {
  const groups: string[] = Array.from(new Set<string>(r.tests.map((t: Any) => t.group)));
  return (
    <div className="space-y-6">
      {groups.map((g) => (
        <Section key={g} title={g}>
          <div className="overflow-auto">
            <table className="dt w-full">
              <thead><tr><th>Test</th><th>Value</th><th>Threshold</th><th>Status</th></tr></thead>
              <tbody>
                {r.tests.filter((t: Any) => t.group === g).map((t: Any) => (
                  <tr key={t.id}>
                    <td className="!whitespace-normal" title={t.why}>{t.id} · {t.name}</td>
                    <td>{testValue(t.value)}</td>
                    <td className="!whitespace-normal">{t.threshold}</td>
                    <td>{t.status === "N/A" || t.status === "INFO" ? t.status : <Verdict v={t.status} />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      ))}
    </div>
  );
}

export function Sources({ r }: { r: Any }) {
  return (
    <Section title="Permanent sources" kicker="Deferred fee is the derived plug">
      <div className="overflow-auto">
        <table className="dt w-full">
          <thead><tr><th>Source</th><th>Amount</th><th>Per unit</th><th>% of TDC</th></tr></thead>
          <tbody>
            {r.sources.filter((s: Any) => s.amount || s.label === "TOTAL SOURCES").map((s: Any) => (
              <tr key={s.label}><td className="!whitespace-normal">{s.label}</td><td>{usd(s.amount)}</td><td>{usd(s.perUnit)}</td><td>{pct(s.share)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

export function ProForma({ r }: { r: Any }) {
  return (
    <Section title="15-year pro forma" kicker="Scroll for later years">
      <div className="overflow-auto">
        <table className="dt w-full">
          <thead><tr><th>Line</th>{Array.from({ length: 15 }, (_, i) => <th key={i}>Yr {i + 1}</th>)}</tr></thead>
          <tbody>
            {r.proforma.map((p: Any) => (
              <tr key={p.label}><td>{p.label}</td>{p.values.map((v: unknown, i: number) => <td key={i}>{p.label === "DCR" ? mult(v) : usd(v)}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  );
}

function scenarioValue(metric: string, v: unknown) {
  if (typeof v !== "number") return String(v ?? "—");
  if (metric.includes("payoff")) return v === 99 ? "Not by Yr 15" : num(v);
  if (metric.includes("DCR")) return mult(v);
  if (metric.includes("%") || metric.includes("IRR")) return pct(v);
  return usd(v);
}

export function Risk({ r }: { r: Any }) {
  const cell = (format: string, v: unknown) => (format === "usd" ? usd(v) : format === "x" ? mult(v) : format === "price" ? `$${Number(v).toFixed(2)}` : pct(v, 2));
  return (
    <div className="space-y-6">
      <Section title="Scenarios">
        <div className="overflow-auto">
          <table className="dt w-full">
            <thead><tr><th>Metric</th><th>Expected</th><th>Downside</th><th>Base</th><th>Upside</th></tr></thead>
            <tbody>
              {r.scenarios.map((s: Any) => (
                <tr key={s.metric}><td>{s.metric}</td>{["expected", "downside", "base", "upside"].map((k) => <td key={k}>{scenarioValue(s.metric, s[k])}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
      {r.sensitivity.map((g: Any) => (
        <Section key={g.title} title={g.title}>
          <div className="overflow-auto">
            <table className="dt w-full">
              <thead><tr><th />{g.columns.map((c: number, i: number) => <th key={i}>{cell(g.colFormat, c)}</th>)}</tr></thead>
              <tbody>
                {g.rows.map((row: Any, i: number) => (
                  <tr key={i}><td>{cell(g.rowFormat, row.label)}</td>{row.values.map((v: number, j: number) => <td key={j}>{cell(g.format, v)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      ))}
      <Section title="Breakevens">
        {r.breakevens.map((b: Any) => (
          <div key={b.label} className="flex justify-between gap-4 px-4 py-2 border-b border-border text-sm">
            <span>{b.label}</span>
            <span className="num">{typeof b.value !== "number" ? String(b.value) : b.label.startsWith("Credit pricing") || b.label.startsWith("Pricing cushion") ? `$${b.value.toFixed(3)}` : Math.abs(b.value) > 100 ? usd(b.value) : pct(b.value, 2)}</span>
          </div>
        ))}
      </Section>
    </div>
  );
}
