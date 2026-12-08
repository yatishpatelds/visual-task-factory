"use client";

import { createContext, useContext } from "react";
import { type Me, type Role, atLeast } from "@/lib/console";

export const ConsoleContext = createContext<{ me: Me | null; refresh: () => Promise<void> }>({
  me: null,
  refresh: async () => {},
});

export function useMe() {
  return useContext(ConsoleContext);
}

/** Whether the signed-in person's role in the current organisation is at least `role`. */
export function useCan(role: Role) {
  return atLeast(useContext(ConsoleContext).me?.role, role);
}
