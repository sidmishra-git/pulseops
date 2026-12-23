// "Who is logged in, and which workspace are they looking at?" shared with every page.

import { createContext, useContext } from "react";

import type { Me, Role } from "./types";

export interface AuthValue {
  me: Me;
  organizationId: string | null;
  role: Role | null;
  canManage: boolean; // owner or admin; the server enforces this too
  selectOrganization: (id: string) => void;
  reloadMe: () => Promise<void>;
  logout: () => Promise<void>;
}

export const AuthContext = createContext<AuthValue | null>(null);

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthContext");
  return value;
}
