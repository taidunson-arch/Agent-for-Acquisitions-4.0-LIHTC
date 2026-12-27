import { createContext, useContext } from "react";
import type { Access } from "@workspace/api-client-react";

export const Identity = createContext<Access | null>(null);

/** Hides controls a role cannot use. The server enforces the same rules. */
export function useAccess() {
  const value = useContext(Identity)!;
  const { role } = value;
  return { ...value, canEdit: role === "analyst" || role === "admin", isAdmin: role === "admin", isViewer: role === "viewer" };
}
