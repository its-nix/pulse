import { createContext, useContext, useEffect, useState } from "react";
import { apiFetch } from "../api/client";

/** UI branding from backend settings (`GET /api/branding`, `settings.brand_*`). */
export interface Branding {
  product_name: string;
  org_name: string;
  /** Show the partner (A.Unite) logo. Off on the public demo. */
  partner_logo: boolean;
  /** One line shown in the header and on the login screen; "" shows nothing. */
  data_notice: string;
}

/**
 * Today's branding. Used until `/api/branding` answers, when it fails (an older backend), and
 * outside a provider, so an instance that configures nothing looks exactly as before.
 */
export const DEFAULT_BRANDING: Branding = {
  product_name: "בניין חכם",
  org_name: "בנק הפועלים",
  partner_logo: true,
  data_notice: "",
};

interface BrandingState {
  branding: Branding;
  /** False only inside a provider whose request has not settled yet. */
  ready: boolean;
}

const BrandingContext = createContext<BrandingState>({ branding: DEFAULT_BRANDING, ready: true });

/** Keeps each default unless the response carries a value of the same type. */
function merge(raw: unknown): Branding {
  if (typeof raw !== "object" || raw === null) return DEFAULT_BRANDING;
  const src = raw as Record<string, unknown>;
  const out = { ...DEFAULT_BRANDING };
  for (const key of Object.keys(DEFAULT_BRANDING) as (keyof Branding)[]) {
    if (typeof src[key] === typeof DEFAULT_BRANDING[key]) {
      (out as Record<keyof Branding, unknown>)[key] = src[key];
    }
  }
  return out;
}

/**
 * Reads the branding once at startup. The public demo instance sets a neutral product and bank
 * name, hides the partner logo and adds the "all data is simulated" line from settings, so it
 * needs no separate build. `App` waits for `ready` before rendering, so a visitor never sees the
 * default names flash first.
 */
export function BrandingProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<BrandingState>({ branding: DEFAULT_BRANDING, ready: false });

  useEffect(() => {
    let cancelled = false;
    apiFetch<unknown>("/api/branding")
      .then(merge)
      .catch(() => DEFAULT_BRANDING)
      .then((branding) => {
        if (!cancelled) setState({ branding, ready: true });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (state.ready) {
      document.title = `${state.branding.product_name} — ${state.branding.org_name}`;
    }
  }, [state]);

  return <BrandingContext.Provider value={state}>{children}</BrandingContext.Provider>;
}

export function useBranding(): BrandingState {
  return useContext(BrandingContext);
}
