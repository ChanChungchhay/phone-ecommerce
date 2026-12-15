/** Pure helpers for the storefront (no React), so they can be unit-tested on their own. */

/* ---------- Shop URL state ---------- */

export const SHOP_PAGE_SIZE = 12;
/** Query keys the shop keeps in its address, so a filtered page can be shared, bookmarked and reloaded. */
export const SHOP_KEYS = ['q', 'category', 'brand', 'condition', 'storage', 'min', 'max', 'stock', 'sort', 'page'] as const;
export const SORTS = { newest: '-created_at', 'price-asc': 'price', 'price-desc': '-price', name: 'title' } as const;
export type ShopSort = keyof typeof SORTS;
const money = /^\d{1,7}(\.\d{1,2})?$/;

/** Turns the shop's address into the API request. Unknown or malformed values are dropped, not sent. */
export function shopApiPath(params: URLSearchParams, fixed: { brand?: string; category?: string } = {}): string {
  const query = new URLSearchParams();
  const search = params.get('q')?.trim().replace(/\s+/g, ' ').slice(0, 100);
  if (search) query.set('search', search);
  const category = fixed.category ?? params.get('category');
  if (category && /^[-\w]{1,80}$/.test(category)) query.set('category', category);
  const brand = fixed.brand ?? params.get('brand');
  if (brand && /^[-\w]{1,80}$/.test(brand)) query.set('brand', brand);
  const condition = params.get('condition')?.toUpperCase();
  if (condition === 'NEW' || condition === 'USED') query.set('condition', condition);
  const storage = params.get('storage')?.trim();
  if (storage && storage.length <= 30) query.set('storage', storage);
  const min = params.get('min');
  const max = params.get('max');
  if (min && money.test(min)) query.set('min_price', min);
  if (max && money.test(max)) query.set('max_price', max);
  if (params.get('stock') === '1') query.set('in_stock', 'true');
  query.set('ordering', SORTS[params.get('sort') as ShopSort] ?? SORTS.newest);
  const page = Number(params.get('page'));
  if (Number.isInteger(page) && page > 1 && page < 10_000) query.set('page', String(page));
  query.set('page_size', String(SHOP_PAGE_SIZE));
  return 'catalog/products/?' + query.toString();
}

/** The filters a reader has set, for the removable chips and the "Filters (n)" button. */
export function activeFilters(params: URLSearchParams, fixed: { brand?: string; category?: string } = {}) {
  return (['category', 'brand', 'condition', 'storage', 'min', 'max', 'stock'] as const)
    .filter((key) => params.get(key) && !(key === 'brand' && fixed.brand) && !(key === 'category' && fixed.category))
    .map((key) => ({ key, value: params.get(key)! }));
}

/** Page numbers to show: always the first and last, and two either side of the current page. */
export function pageWindow(page: number, pages: number): (number | 'gap')[] {
  const shown = [...new Set([1, page - 2, page - 1, page, page + 1, page + 2, pages])].filter((value) => value >= 1 && value <= pages).sort((a, b) => a - b);
  return shown.flatMap((value, index) => index > 0 && value - shown[index - 1] > 1 ? ['gap' as const, value] : [value]);
}

/* ---------- Currency estimates (D-12) ---------- */

/**
 * Converts a price with the owner's rate, for display only. Riel estimates are rounded to 100 riel,
 * the smallest note in common use; dollar estimates to the cent. Returns null when no rate is set.
 */
export function estimate(value: string | number, from: string, to: string, rate: string | null | undefined): number | null {
  const price = Number(value);
  if (!Number.isFinite(price)) return null;
  if (from === to) return price;
  const perDollar = Number(rate);
  if (!rate || !(perDollar > 0)) return null;
  if (from === 'USD' && to === 'KHR') return Math.round(price * perDollar / 100) * 100;
  if (from === 'KHR' && to === 'USD') return Math.round(price / perDollar * 100) / 100;
  return null;
}

/* ---------- Images ---------- */

const imageWidths: Record<string, number[]> = {
  hero: [768, 1280, 1800], iphone: [480, 1230], samsung: [480, 1000], pixel: [480, 1000],
  honor: [480, 1000], charger: [480, 1000], earbuds: [480, 720],
};
export const PLACEHOLDER_IMAGE = '/images/placeholder.svg';

/**
 * A srcset for the bundled demo photos (A-17, A-18), which have smaller copies. Uploaded photos
 * have one size, so they get none. On a data-saver or 2G connection only the smallest copy is offered.
 */
export function imageSet(src: string): string | undefined {
  const match = /^\/images\/([a-z]+)\.webp$/.exec(src);
  const widths = match && imageWidths[match[1]];
  if (!match || !widths) return undefined;
  const sizes = lightMedia() ? widths.slice(0, 1) : widths;
  return sizes.map((width, index) => `/images/${match[1]}${index === widths.length - 1 ? '' : '-' + width}.webp ${width}w`).join(', ');
}

type NetworkInformation = { saveData?: boolean; effectiveType?: string };
/** True when the reader asked to save data or the connection is very slow. */
export function lightMedia(): boolean {
  const connection = (navigator as Navigator & { connection?: NetworkInformation }).connection;
  return !!connection && (connection.saveData === true || /(^|-)2g$/.test(connection.effectiveType ?? ''));
}
