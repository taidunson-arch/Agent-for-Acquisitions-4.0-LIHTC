import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, vi, test } from "vitest";

vi.mock("@clerk/react", () => ({
  ClerkProvider: ({ children }) => children,
  Show: ({ when, children }) => (when === "signed-in" ? children : null),
  SignIn: () => null,
  SignUp: () => null,
  useClerk: () => ({ addListener: () => () => {}, signOut: vi.fn() }),
  useUser: () => ({ user: { id: "test-user" } }),
}));
vi.mock("@clerk/react/internal", () => ({ publishableKeyFromHost: () => "" }));
vi.mock("@clerk/themes", () => ({ shadcn: {} }));

// Exercise the actual router, generated API client, access gate and query cache.
test("Demo Mode gates the pipeline, scopes portfolio links and exits to the live dashboard", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  window.history.replaceState(null, "", "/demo/pipeline");
  const { default: App } = await import("@/App");
  const paths = [];
  let finish;
  const ready = new Promise((resolve) => {
    finish = resolve;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url, options) => {
      paths.push(String(url));
      if (url === "/api/demo/api/access")
        return Response.json({ email: "tester@example.test", firm: "practice", role: "admin" });
      if (url === "/api/demo/start" && options.method === "POST") {
        await ready;
        return Response.json({ ready: true });
      }
      if (url === "/api/demo/api/templates") return Response.json([]);
      if (url === "/api/demo/api/deals")
        return Response.json(
          ["Juniper Court", "Pine Ridge", "Orchard Bend", "Harbor Mill"].map((name, i) => ({
            id: String(i),
            name,
            stage: "intake",
            units: 40,
            updatedAt: "today",
          })),
        );
      throw Error("Unexpected route " + url);
    }),
  );
  const target = document.createElement("div");
  document.body.append(target);
  const root = createRoot(target);
  const settle = async (text) => {
    for (let n = 0; n < 20 && !target.textContent.includes(text); n++)
      await act(async () => new Promise((r) => setTimeout(r, 15)));
    expect(target.textContent).toContain(text);
  };
  try {
    await act(async () => root.render(<App />));
    await settle("Opening practice portfolio");
    expect(paths).not.toContain("/api/demo/api/deals");
    await act(async () => finish());
    await settle("Juniper Court");
    expect(target.querySelectorAll("tbody tr")).toHaveLength(4);
    expect(target.querySelector(`a[href="/demo/guide"]`).textContent).toContain("User Guide");
    expect(target.querySelector(`a[href="/demo/guide#pipeline"]`).target).toBe("_blank");
    expect(target.querySelector('a[href="/demo/deals/0"]')).toBeTruthy();
    expect(target.querySelector('a[href="/demo/team"]')).toBeNull();
    expect(target.querySelector('a[href="/"]').textContent).toContain("Exit Demo Mode");
    expect(paths.every((p) => p.startsWith("/api/demo/"))).toBe(true);
  } finally {
    await act(async () => root.unmount());
    target.remove();
    vi.unstubAllGlobals();
    window.history.replaceState(null, "", "/");
  }
});

test("guide searches chapter bodies, clears and navigates in demo mode", async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  window.history.replaceState(null, "", "/demo/guide#demo");
  vi.stubGlobal("scrollTo", vi.fn());
  const { default: App } = await import("@/App");
  const target = document.createElement("div");
  document.body.append(target);
  const root = createRoot(target);
  try {
    await act(async () => root.render(<App />));
    expect(target.querySelector("article").textContent).toContain("Juniper Court");
    expect(target.querySelector("a[download]").pathname).toBe("/LIHTC-User-Guide.pdf");
    const input = target.querySelector("input");
    const search = async (text) =>
      act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, text);
        input.dispatchEvent(new Event("input", { bubbles: true }));
      });
    await search("XLSX");
    expect(target.querySelector("h2").textContent).toBe("Deal package");
    await search("unfindable");
    expect(target.textContent).toContain("No matching chapters");
    await act(async () => target.querySelector('[aria-label="Clear search"]').click());
    expect(target.querySelectorAll("nav button")).toHaveLength(14);
    await act(async () => target.querySelector("nav button").click());
    expect(target.querySelector("h2").textContent).toBe("Quick start");
    expect(location.hash).toBe("#start");
  } finally {
    await act(async () => root.unmount());
    target.remove();
    vi.unstubAllGlobals();
    window.history.replaceState(null, "", "/");
  }
});
