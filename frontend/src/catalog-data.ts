import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError, type Product, type SpecDefinition } from './api';

export type CatalogBrand = { id: number; name: string; slug: string; product_count?: number };
export type CatalogCategory = { id: number; name: string; name_km?: string; slug: string; product_count?: number };
export type CatalogMetadata = {
  brands: CatalogBrand[]; categories: CatalogCategory[]; specifications: SpecDefinition[]; storages: string[]; conditions?: ('NEW' | 'USED')[];
};
export type ProductPage = { count: number; next: string | null; previous: string | null; results: Product[] };
export type ExchangeRate = { id: number; base_currency: 'USD'; quote_currency: 'KHR'; rate: string; effective_from: string; source: string };

/*
 * Public catalog reads are cached for a short time and refetched in the background, so going back
 * to a page is instant but prices and availability do not go stale. The server still checks both
 * at checkout: what the shop shows is information, not a promise.
 */
type Entry = { data: unknown; at: number };
const cache = new Map<string, Entry>();
const MAX_ENTRIES = 80;

function remember(path: string, data: unknown) {
  cache.delete(path);
  cache.set(path, { data, at: Date.now() });
  while (cache.size > MAX_ENTRIES) cache.delete(cache.keys().next().value as string);
}

/** Drops cached catalog reads, for example after an order changed stock. */
export function forgetCatalog() { cache.clear(); }

/*
 * Parts of one page often ask for the same path at once (the product page, its spec labels and the
 * header menu all read the metadata). They share one request, which is cancelled only when every
 * part that asked for it has gone.
 */
type Flight = { promise: Promise<unknown>; controller: AbortController; users: number };
const flights = new Map<string, Flight>();

function share(path: string) {
  let flight = flights.get(path);
  if (!flight) {
    const controller = new AbortController();
    const created: Flight = { controller, users: 0, promise: Promise.resolve() };
    created.promise = api<unknown>(path, { signal: controller.signal })
      .then((data) => { remember(path, data); return data; })
      .finally(() => { if (flights.get(path) === created) flights.delete(path); });
    flights.set(path, created);
    flight = created;
  }
  const current = flight;
  current.users += 1;
  let released = false;
  const release = () => {
    if (released) return;
    released = true;
    current.users -= 1;
    if (current.users > 0) return;
    if (flights.get(path) === current) flights.delete(path);
    current.controller.abort();
  };
  return { promise: current.promise, release };
}

export type CatalogState<T> = {
  /** Data for the current request; undefined while the first response is loading. */
  data?: T;
  /** Data from the previous request, shown dimmed while new results load. */
  previous?: T;
  loading: boolean;
  error: string;
  status: number;
  reload: () => void;
};

/**
 * Reads a public catalog path. `fresh` is how long a cached answer is used without asking again.
 * `refetchOnFocus` and `pollMs` keep availability current on pages people keep open.
 */
export function useCatalog<T>(path: string | null, { fresh = 30_000, refetchOnFocus = false, pollMs = 0 } = {}): CatalogState<T> {
  const [state, setState] = useState<{ path?: string; data?: T; error: string; status: number; loading: boolean }>(() => {
    const hit = path ? cache.get(path) : undefined;
    return { path: hit ? path! : undefined, data: hit?.data as T | undefined, error: '', status: 0, loading: !!path && !hit };
  });
  const [tick, setTick] = useState(0);
  const forced = useRef(false);
  const reload = useCallback(() => { forced.current = true; setTick((value) => value + 1); }, []);

  useEffect(() => {
    if (!path) { setState((current) => ({ ...current, loading: false })); return; }
    const hit = cache.get(path);
    if (hit && Date.now() - hit.at < fresh && !forced.current) {
      setState({ path, data: hit.data as T, error: '', status: 0, loading: false });
      return;
    }
    setState((current) => hit
      ? { path, data: hit.data as T, error: '', status: 0, loading: true }
      : { ...current, error: '', status: 0, loading: true });
    let active = true;
    const { promise, release } = share(path);
    promise.then((data) => {
      if (!active) return;
      forced.current = false;
      setState({ path, data: data as T, error: '', status: 0, loading: false });
    }).catch((error: unknown) => {
      if (!active) return;
      forced.current = false;
      setState((current) => ({
        ...current, loading: false, error: (error as Error).message || 'The request could not be completed.',
        status: error instanceof ApiError ? error.status : 0,
      }));
    });
    return () => { active = false; release(); };
  }, [path, fresh, tick]);

  useEffect(() => {
    if (!path || (!refetchOnFocus && !pollMs)) return;
    // Ask again when the reader comes back, but not more than once every 10 seconds.
    const again = () => {
      if (document.visibilityState !== 'visible') return;
      if (Date.now() - (cache.get(path)?.at ?? 0) > 10_000) reload();
    };
    if (refetchOnFocus) { window.addEventListener('focus', again); document.addEventListener('visibilitychange', again); }
    const timer = pollMs ? window.setInterval(again, pollMs) : undefined;
    return () => {
      window.removeEventListener('focus', again);
      document.removeEventListener('visibilitychange', again);
      if (timer) window.clearInterval(timer);
    };
  }, [path, refetchOnFocus, pollMs, reload]);

  const current = state.path === path;
  return {
    data: current ? state.data : undefined, previous: current ? undefined : state.data,
    loading: state.loading, error: state.error, status: state.status, reload,
  };
}

/** Brands, categories, specification labels and storage sizes. Changes rarely, so it is kept for five minutes. */
export function useCatalogMetadata() {
  return useCatalog<CatalogMetadata>('catalog/metadata/', { fresh: 300_000 });
}

export * from './catalog-query';
