import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import { CommitteeTab } from "@/components/deal/committee";
import { Decision } from "@/components/deal/verdict";
import DealPage from "@/pages/deal";

const state = vi.hoisted(() => ({ id: "One", version: "v1", mutate: vi.fn() }));
vi.mock("wouter", () => ({ Link: "a", useParams: () => state, useLocation: () => ["", state.go] }));
vi.mock("@/components/shell", () => ({ PageHead: () => null }));
vi.mock("@/lib/identity", () => ({ useAccess: () => ({ canEdit: true }) }));
vi.mock("@tanstack/react-query", () => ({ useQueryClient: () => state.client ?? {} }));
vi.mock("@workspace/api-client-react", () => ({
  getGetDealQueryKey: () => ["detail"],
  getListDealsQueryKey: () => ["deals"],
  getListTemplatesQueryKey: () => ["samples"],
  getListCommitteeQueryKey: () => ["committee"],
  getGetPortfolioQueryKey: () => ["portfolio"],
  useListDeals: () => ({ data: state.list }),
  useListTemplates: () => ({ data: state.samples }),
  useGetSubmission: (_id, _event, options) =>
    options.query.enabled ? { data: { headline: { TDC_TOTAL: 12345 } } } : {},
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
  useCreateDeal: () => ({ mutate: state.create }),
  useDeleteDeal: () => ({}),
  useReviewDeal: () => ({}),
  useUpdateDeal: () => ({ mutate: state.mutate }),
  getGetCommitteeCaseQueryKey: () => [],
  useGetCommitteeCase: () => ({
    data: {
      revision: state.version,
      updatedAt: state.version,
      blocks: [],
      allowed: ["review", "return"],
      events: state.events ?? [],
    },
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

test("Intake shows actual omissions, live progress and no partial draft on a stream error", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const { default: Intake } = await import("@/pages/intake");
  const node = document.createElement("div");
  const root = createRoot(node);
  let respond;
  const stream = new ReadableStream({
    start(controller) {
      respond = (line) => controller.enqueue(new TextEncoder().encode(JSON.stringify(line) + "\n"));
    },
  });
  const request = vi.fn(async () => new Response(stream, { headers: { "content-type": "application/x-ndjson" } }));
  vi.stubGlobal("fetch", request);
  try {
    await act(async () => root.render(<Intake />));
    const input = node.querySelector("input");
    const files = Array.from({ length: 8 }, (_, i) => ({
      name: i + ".txt",
      size: 1,
      text: async () => "A".repeat(i ? 1500 : 150000),
    }));
    Object.defineProperty(input, "files", { value: files });
    await act(async () => input.dispatchEvent(new Event("change", { bubbles: true })));
    expect(node.textContent).toContain("final 500 omitted");
    await act(async () =>
      [...node.querySelectorAll("button")].find((b) => b.textContent === "Extract deal inputs").click(),
    );
    expect(JSON.parse(request.mock.calls[0][1].body).documents[0].text.length).toBe(149500);
    expect(node.textContent).toContain("Waiting for AI");
    await act(async () => respond({ count: 21 }));
    expect(node.textContent).toContain("21 characters");
    await act(async () => respond({ error: "Malformed AI reply." }));
    expect(node.textContent).toContain("Malformed AI reply.");
    expect(node.textContent).not.toContain("Create deal");
    request.mockImplementationOnce(
      (_, { signal }) =>
        new Promise((resolve, reject) => signal.addEventListener("abort", () => reject(signal.reason))),
    );
    await act(async () =>
      [...node.querySelectorAll("button")].find((b) => b.textContent === "Extract deal inputs").click(),
    );
    await act(async () => [...node.querySelectorAll("button")].find((b) => b.textContent === "Cancel").click());
    expect(node.textContent).toContain("Request cancelled.");
    expect(node.textContent).not.toContain("Create deal");
  } finally {
    vi.unstubAllGlobals();
    await act(async () => root.unmount());
  }
});

test("stage edits update only one summary and submitted figures appear on expansion", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const { default: Pipeline } = await import("@/pages/pipeline");
  const target = document.createElement("div");
  const root = createRoot(target);
  const d = {
    name: "Sample",
    id: "a",
    updatedAt: "a",
    units: 42,
    stage: "intake",
    headline: { MODEL_VERDICT: "No-Go" },
  };
  state.list = [d];
  state.client = {
    cancelQueries: vi.fn(),
    setQueryData: ([key], patch) => {
      if (key === "deals") state.list = patch(state.list);
    },
    invalidateQueries: vi.fn(),
  };
  try {
    await act(async () => root.render(<Pipeline />));
    expect(target.textContent).toContain("42");
    const select = target.querySelector('[aria-label="Stage for Sample"]');
    await act(async () => {
      select.value = "passed";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const [request, handlers] = state.mutate.mock.calls.at(-1);
    expect(request.data.expectedUpdatedAt).toBe("a");
    await act(async () => handlers.onSuccess({ ...d, stage: "passed", updatedAt: "b", spec: { private: true } }));
    expect(state.client.invalidateQueries).not.toHaveBeenCalledWith({ queryKey: ["deals"] });
    expect(state.list).toEqual([{ ...d, stage: "passed", updatedAt: "b" }]);
    await act(async () => root.render(<Pipeline />));
    expect(target.querySelector('[aria-label="Stage for Sample"]').value).toBe("passed");
    state.events = [{ id: "event", at: "2026-01-01", action: "submit", hasSnapshot: true }];
    await act(async () => root.render(<CommitteeTab deal={{ ...d, updatedAt: state.version }} />));
    const details = target.querySelector("details");
    expect(details.textContent).not.toContain("12,345");
    await act(async () => {
      details.open = true;
      details.dispatchEvent(new Event("toggle"));
    });
    expect(details.textContent).toContain("12,345");
    expect(details.textContent).toContain("Download record");
  } finally {
    delete state.events;
    delete state.client;
    await act(async () => root.unmount());
  }
});

test("starting a demo warns about portfolio totals and opens the new copy", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const { default: Pipeline } = await import("@/pages/pipeline");
  const target = document.createElement("div");
  const root = createRoot(target);
  state.go = vi.fn();
  state.create = vi.fn();
  state.client = { invalidateQueries: vi.fn() };
  state.list = [];
  state.samples = [{ id: "demo-juniper", name: "Demo · Juniper Court", units: 40, dealType: "9_pct_NC" }];
  try {
    await act(async () => root.render(<Pipeline />));
    const picker = target.querySelector('[aria-label="Starting point"]');
    expect(picker.value).toBe("");
    expect(picker.querySelector('optgroup[label="Demo deals"]').textContent).toContain("Juniper Court");
    await act(async () => {
      picker.value = "demo-juniper";
      picker.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(target.textContent).toContain("portfolio totals");
    await act(async () =>
      [...target.querySelectorAll("button")].find((b) => b.textContent === "Create demo deal").click(),
    );
    const [request, handlers] = state.create.mock.calls[0];
    expect(request.data.templateId).toBe("demo-juniper");
    await act(async () => handlers.onSuccess({ id: "copy" }));
    expect(state.go).toHaveBeenCalledWith("/deals/copy");
  } finally {
    await act(async () => root.unmount());
    delete state.client;
    delete state.samples;
    delete state.go;
    delete state.create;
  }
});

test("the empty live dashboard enters Demo Mode without creating a live deal", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const { default: Dashboard } = await import("@/pages/dashboard");
  const target = document.createElement("div");
  const root = createRoot(target);
  state.list = [];
  try {
    await act(async () => root.render(<Dashboard />));
    expect(target.querySelector('a[href="/demo/pipeline"]').textContent).toBe("Open Demo Mode");
  } finally {
    await act(async () => root.unmount());
  }
});
