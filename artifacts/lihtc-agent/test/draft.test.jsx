import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import DealPage from "@/pages/deal";

const state = vi.hoisted(() => ({ id: "One" }));
vi.mock("wouter", () => ({ useParams: () => state, useLocation: () => [] }));
vi.mock("@/components/shell", () => ({ PageHead: () => null }));
vi.mock("@/lib/identity", () => ({ useAccess: () => ({ canEdit: true }) }));
vi.mock("@tanstack/react-query", () => ({ useQueryClient: () => ({}) }));
vi.mock("@workspace/api-client-react", () => ({
  getGetDealQueryKey: () => [],
  useGetDeal: (id) => ({
    data: {
      id,
      stage: "intake",
      checklist: [],
      spec: { deal: { deal_name: id } },
      missing: ["QAP year"],
      inputWarnings: ["operations.vacancy: unused"],
    },
  }),
  useListBuyBoxes: () => ({}),
  useDeleteDeal: () => ({}),
  useReviewDeal: () => ({}),
  useUpdateDeal: () => ({}),
  useUnderwriteDeal: () => ({}),
}));

test("form and JSON edits survive tabs, not changing deals; leaving prompts while dirty", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const target = document.createElement("div");
  document.body.append(target);
  const root = createRoot(target);
  const draw = () => act(async () => root.render(<DealPage />));
  const click = (label) =>
    act(async () =>
      [...target.querySelectorAll("button")]
        .find((b) => b.textContent === label)
        .click(),
    );
  const field = (label) => target.querySelector(`[aria-label="${label}"]`);
  const edit = (label, value) =>
    act(async () => {
      const el = field(label);
      Object.getOwnPropertyDescriptor(
        Object.getPrototypeOf(el),
        "value",
      ).set.call(el, value);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    });
  const leave = () =>
    window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
  try {
    await draw();
    expect(target.textContent).toContain("operations.vacancy: unused");
    expect(field("Assumptions date").type).toBe("date");
    await edit("Name", "New name");
    await click("Summary");
    expect(field("Name").closest("fieldset").hidden).toBe(true);
    expect(leave()).toBe(false);
    const original = window.location.href;
    const prompt = vi.spyOn(window, 'confirm').mockReturnValue(false);
    window.history.replaceState({}, '', '/pipeline');
    window.dispatchEvent(new PopStateEvent('popstate'));
    expect(prompt).toHaveBeenCalledOnce();
    expect(window.location.href).toBe(original);
    prompt.mockRestore();
    await click("Inputs");
    expect(field("Name").value).toBe("New name");
    await click("Edit full deal file");
    await edit("Deal file", '{"unfinished":');
    await click("Diligence");
    await click("Inputs");
    expect(field("Deal file").value).toBe('{"unfinished":');
    state.id = "Two";
    await draw();
    expect(field("Name").value).toBe("Two");
    expect(leave()).toBe(true);
  } finally {
    await act(async () => root.unmount());
    target.remove();
  }
});
