import type { Deal, DealSummary, ExceptionSummary } from "@workspace/api-client-react";
import { Verdict } from "@/components/ui-kit";
import { head } from "@/lib/deal";

export function ExceptionNotice({ value }: { value?: ExceptionSummary }) {
  if (!value) return null;
  return (
    <span className="block max-w-lg whitespace-normal break-words text-left text-sm font-normal">
      <strong>Model: {value.model}</strong> · <strong className="text-signal">Analyst override: {value.requested}</strong> ·
      Effective: {value.effective}
      <span className="block">Reason: {value.reason}</span>
    </span>
  );
}

export function Decision({ deal, large }: { deal: Deal | DealSummary; large?: boolean }) {
  if (deal.exception) return <ExceptionNotice value={deal.exception} />;
  return (
    <Verdict size={large ? "lg" : undefined} v={("spec" in deal ? deal.results : deal.headline) ? (head(deal).MODEL_VERDICT ?? head(deal).VERDICT) : "Draft"} />
  );
}
