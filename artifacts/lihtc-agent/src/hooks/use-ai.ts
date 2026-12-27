import {apiBase} from "@/lib/portfolio-mode";
import { useRef, useState, useEffect } from "react";

export function useAI<T>() {
  const active = useRef<AbortController | null>(null);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  useEffect(
    () => () => {
      active.current?.abort();
      active.current = null;
    },
    [],
  );
  async function run(
    path: string,
    success: (data: T) => void,
    body?: unknown,
    version?: string,
  ) {
    if (active.current) return;
    const controller = (active.current = new AbortController());
    const signal = AbortSignal.any([
      controller.signal,
      AbortSignal.timeout(55000),
    ]);
    setError("");
    setStatus("Waiting for AI · 45-second model limit");
    try {
      const res = await fetch(`${apiBase}/api/${path}`, {
        method: "POST",
        signal,
        headers: {
          Accept: "application/x-ndjson",
          "Content-Type": "application/json",
          ...(version ? { "If-Unmodified-Version": version } : {}),
        },
        body: JSON.stringify(body),
      });
      if (!res.headers.get("content-type")?.includes("application/x-ndjson")) {
        const data = await res.json();
        if (!res.ok) {
          setError(data.error || "Request failed. Please retry.");
          return;
        }
        if (!signal.aborted) success(data);
        return;
      }
      const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) throw Error("Incomplete response");
        buffer += value;
        const lines = buffer.split("\n");
        buffer = lines.pop()!;
        for (const line of lines) {
          signal.throwIfAborted();
          const item = JSON.parse(line);
          if (item.error) {
            setError(item.error);
            return;
          }
          if (item.result) {
            success(item.result);
            return;
          }
          if (item.count)
            setStatus(
              `Receiving AI response · ${item.count.toLocaleString()} characters`,
            );
        }
      }
    } catch {
      if (active.current === controller)
        setError(
          controller.signal.aborted
            ? "Request cancelled."
            : signal.aborted
              ? "Request timed out. Refresh before retrying."
              : "Connection interrupted. Refresh before retrying.",
        );
    } finally {
      if (active.current === controller) {
        active.current = null;
        setStatus("");
      }
    }
  }
  return {
    run,
    status,
    error,
    isPending: !!status,
    cancel: () => active.current?.abort(),
  };
}
