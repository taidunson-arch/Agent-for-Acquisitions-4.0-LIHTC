import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import { CommitteeTab } from "@/components/deal/committee";
import { Decision } from "@/components/deal/verdict";
import DealPage from "@/pages/deal";

const state = vi.hoisted(() => ({ id: "One", version: "v1", mutate: vi.fn() }));
vi.mock("wouter", () => ({ useParams: () => state, useLocation: () => [] }));
vi.mock("@/components/shell", () => ({ PageHead: () => null }));
vi.mock("@/lib/identity", () => ({ useAccess: () => ({ canEdit: true }) }));
vi.mock("@tanstack/react-query", () => ({ useQueryClient: () => ({}) }));
vi.mock("@workspace/api-client-react", () => ({
  getGetDealQueryKey: () => [],
  useGetDeal: (id) => ({
    data: {
      id,
      updatedAt: state.version,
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
  useUpdateDeal: () => ({ mutate: state.mutate }),
  getGetCommitteeCaseQueryKey: () => [],
  useGetCommitteeCase: () => ({
    data: { revision: state.version, updatedAt: state.version, blocks: [], allowed: ["review", "return"], events: [] },
  }),
  useSignCommittee: () => ({ mutate: state.mutate }),
  useUnderwriteDeal: () => ({}),
}));

test("form and JSON edits survive tabs, not changing deals; leaving prompts while dirty", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const target = document.createElement("div");
  document.body.append(target);
  const root = createRoot(target);
  const draw = () => act(async () => root.render(<DealPage />));
  const click = (label) =>
    act(async () => [...target.querySelectorAll("button")].find((b) => b.textContent === label).click());
  const field = (label) => target.querySelector(`[aria-label="${label}"]`);
  const edit = (label, value) =>
    act(async () => {
      const el = field(label);
      Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, value);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    });
  const leave = () => window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
  try {
    await draw();
    expect(target.textContent).toContain("operations.vacancy: unused");
    expect(field("Assumptions date").type).toBe("date");
    await edit("Name", "New name");
    await click("Summary");
    expect(field("Name").closest("fieldset").hidden).toBe(true);
    expect(leave()).toBe(false);
    const original = window.location.href;
    const prompt = vi.spyOn(window, "confirm").mockReturnValue(false);
    window.history.replaceState({}, "", "/pipeline");
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(prompt).toHaveBeenCalledOnce();
    expect(window.location.href).toBe(original);
    prompt.mockRestore();
    await click("Inputs");
    expect(field("Name").value).toBe("New name");
    state.version = "v2";
    await draw();
    expect(target.textContent).toContain("A newer version was saved");
    expect(field("Name").value).toBe("New name");
    await click("Save and underwrite");
    expect(state.mutate.mock.calls.at(-1)[0].data.expectedUpdatedAt).toBe("v1");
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

test("model and exception are distinct; acceptance resets on a different revision", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const target = document.createElement("div");
  document.body.append(target);
  const root = createRoot(target);
  const draw = async (version) => {
    state.version = version;
    const deal = {
      id: "case",
      updatedAt: version,
      exception: { requested: "Go", model: "No-Go", effective: "Go", reason: "Reserve funding covers the shortfall" },
    };
    await act(async () =>
      root.render(
        <>
          <Decision deal={deal} />
          <CommitteeTab deal={deal} />
        </>,
      ),
    );
  };
  try {
    await draw("A");
    expect(target.textContent).toContain("Model: No-Go");
    expect(target.textContent).toContain("Analyst override: Go");
    expect(target.textContent).toContain("Reserve funding");
    const note = target.querySelector("textarea");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(
        note,
        "I reviewed the reserve letter.",
      );
      note.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const [review, sendBack] = target.querySelectorAll("button");
    expect(review.disabled).toBe(true);
    expect(sendBack.disabled).toBe(false);
    await act(async () => target.querySelector("input").click());
    expect(review.disabled).toBe(false);
    await act(async () => review.click());
    expect(state.mutate.mock.calls.at(-1)[0].data.acceptOverride).toBe(true);
    await draw("B");
    expect(review.disabled).toBe(true);
  } finally {
    await act(async () => root.unmount());
    target.remove();
  }
});
