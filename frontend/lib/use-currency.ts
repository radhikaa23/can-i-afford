"use client";

import { useEffect, useState } from "react";

import { apiRequest } from "@/lib/api";
import type { Profile } from "@/lib/finance-types";

export function useCurrency() {
  const [currency, setCurrency] = useState("INR");
  useEffect(() => {
    let active = true;
    apiRequest<Profile>("/api/profile").then((profile) => {
      if (active && profile.currency && /^[A-Za-z]{3}$/.test(profile.currency)) setCurrency(profile.currency.toUpperCase());
    }).catch(() => undefined);
    return () => { active = false; };
  }, []);
  return currency;
}

