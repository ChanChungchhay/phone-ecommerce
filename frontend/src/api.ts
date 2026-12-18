export type User = { id: number; username: string; email: string; first_name?: string; last_name?: string; role: string; language?: string; is_staff?: boolean; phone?: string; permissions?: Record<string, boolean> };
export type Session = { user: User };
export type Variant = {
  id: number; sku: string; price: string; color: string; storage: string; ram: string; available: number;
  condition: string; currency?: string; warranty_months?: number; warranty_terms?: string; track_serial?: boolean; product?: number; name?: string;
  barcode?: string | null;
};
export type Product = {
  id: number; slug: string; name: string; title: string; title_km?: string; description?: string; description_km?: string;
  brand: string | { name: string; slug: string }; category: string | { name: string; slug: string };
  image?: string; image_url?: string; images?: (string | { url?: string; image_url?: string })[]; specs?: Record<string, unknown>;
  specifications?: Record<string, unknown>; variants: Variant[]; feature?: string; compatible_products?: string[];
  brand_slug?: string; category_slug?: string; published?: boolean; price?: string;
};
export type SpecDefinition = { key: string; label: string; label_km: string; kind: 'TEXT' | 'NUMBER' | 'BOOLEAN'; unit: string; position: number };
/** A bag line. Signed-in bags live on the server (id, priceSeen, warnings); a visitor's bag stays in this browser. */
export type CartLine = {
  product: Product; variant: Variant; quantity: number; unitId?: number;
  id?: number; priceSeen?: string; priceChanged?: boolean; warnings?: string[]; available?: number;
};
export type ServerCart = {
  items: { id: number; product: Product; variant: Variant; quantity: number; unit_id: number | null; price_seen: string; price_changed: boolean; available: number; warnings: string[] }[];
  currency: string; subtotal: string; count: number; skipped?: number;
};
export const fromServerCart = (data: ServerCart): CartLine[] => data.items.map((item) => ({
  id: item.id, product: item.product, variant: item.variant, quantity: item.quantity, unitId: item.unit_id ?? undefined,
  priceSeen: item.price_seen, priceChanged: item.price_changed, warnings: item.warnings, available: item.available,
}));
export type DeliveryZone = { id: number; code: string; name: string; name_km: string; fee_usd: string; fee_khr: string; cod_allowed: boolean; demo_fee: boolean };
export type Quote = {
  currency: string; subtotal: string; discount: string; shipping: string; tax: string; total: string; zone: DeliveryZone | null; can_checkout: boolean;
  lines: { variant_id: number; unit_id: number | null; sku: string; name: string; quantity: number; unit_price: string | null; line_total: string | null; available: number; warnings: string[] }[];
};
export type StatusChange = { id: number; field: string; from_status: string; to_status: string; actor_type: 'CUSTOMER' | 'STAFF' | 'SYSTEM'; actor: string; reason: string; occurred_at: string };
/** The provider QR the customer can still pay (ABA PayWay, Phase 10). Never proof of payment. */
export type PaymentHandoff = { attempt_id: number; has_qr_image: boolean; deeplink: string; expires_at: string; sandbox: boolean };
export type Order = {
  server_time?: string; mock_enabled?: boolean; can_retry_payment?: boolean;
  payment_handoff?: PaymentHandoff | null; khqr_enabled?: boolean; payment_sandbox?: boolean; amount_due?: string;
  id: number; number: string; status: string; payment_status: string; fulfillment_status: string; payment_method?: string;
  currency: string; total: string; subtotal?: string; shipping?: string; tax?: string; delivery_zone_name?: string; can_cancel?: boolean; contact?: { name?: string; phone?: string; address?: string }; sales_channel?: string; channel?: string; discount?: string; fulfillment_method?: string; pickup_code?: string; receipt_number?: string; expires_at?: string;
  created_at: string; updated_at?: string; items?: { id: number; sku: string; name?: string; variant_name?: string; product_name?: string; quantity: number; price?: string; unit_price?: string; subtotal?: string; warranty_end?: string; warranty?: { id: number; starts_at: string; ends_at: string; terms: string }[]; units?: { id: number; serial: string; status: string }[] }[];
  payments?: { id: number; reference?: string; provider_reference?: string; status: string; method?: string; amount: string; cash_received?: string | null; change?: string | null }[];
  returns?: { id: number; line_id: number; unit_id?: number; quantity: number; status: string; disposition: string; reason: string; reference: string }[];
  refunds?: { id: number; return_id?: number; amount: string; reference: string; status: string }[];
};
export type OrderTimelineEvent = { id: string; event: string; occurred_at: string };
export type Shift = {
  id: number; register: string; register_id?: number | null; cashier?: string; currency: string; opening_float: string; closing_count?: string;
  expected_count?: string; discrepancy?: string; opened_at: string; closed_at?: string; reviewed_at?: string; review_note?: string;
  /** D-08: '' no difference, MANAGER or OWNER review. */
  review_level?: '' | 'MANAGER' | 'OWNER'; needs_review?: boolean;
};
export type Register = { id: number; name: string; currency: 'USD' | 'KHR'; active: boolean };
export type CashMovement = { id: number; kind: 'PAID_IN' | 'PAID_OUT'; amount: string; reason: string; created_at: string };
/** The open shift's running cash position: what the drawer should hold now. */
export type Drawer = {
  sales: string; refunds: string; paid_in: string; paid_out: string; expected: string; sale_count: number;
  owner_review_above: string | null; movements: CashMovement[];
};
export type ShiftListing = {
  current: Shift | null; drawer: Drawer | null; recent: Shift[]; registers: Register[]; busy_registers: number[];
  discount: { allowed: boolean; unlimited: boolean; rate: string };
};
/** A scanned or typed code resolved by the server (SKU, barcode, serial number or IMEI). */
export type LookupResult = { product: Product; variant_id: number; unit: { id: number; serial: string; status: string } | null; sellable: boolean; reason: string };
export type StoreProfile = { name: string; address: string; phone: string; receipt_note: string; updated_at?: string };
export type ReceiptDocument = {
  number: string; issued_at: string; order_id: number; order_number: string; channel: string; status: string; fulfillment_method: string;
  currency: string; subtotal: string; discount: string; shipping: string; tax: string; total: string; customer_name: string; served_by: string;
  store: Omit<StoreProfile, 'updated_at'>;
  lines: { name: string; sku: string; quantity: number; unit_price: string; discount: string; total: string; warranty_months: number; warranty_ends: string | null; devices: string[] }[];
  payments: { method: string; amount: string; currency: string; verified_at: string; cash_received: string | null; change: string | null; reference: string }[];
  refunds: { amount: string; currency: string; created_at: string }[];
};

const prefix = '/api/v1/';
// Sign-in uses an HttpOnly session cookie (ADR-0003): page scripts never see a sign-in secret.
// Unsafe requests send the CSRF cookie's value back in a header, which another site cannot read or set.
export const SIGNED_OUT = 'smcs:signed-out';
const safeMethods = ['GET', 'HEAD', 'OPTIONS'];

export function cookieValue(name: string, cookies: string): string {
  for (const part of cookies.split(';')) {
    const [key, ...value] = part.trim().split('=');
    if (key === name) return decodeURIComponent(value.join('='));
  }
  return '';
}

let csrfRequest: Promise<string> | undefined;
async function csrfToken(refresh = false): Promise<string> {
  const saved = cookieValue('csrftoken', document.cookie);
  if (saved && !refresh) return saved;
  csrfRequest ??= fetch(prefix + 'auth/csrf/', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
    .then((response) => response.json())
    .then((data: { csrf_token: string }) => data.csrf_token)
    .finally(() => { csrfRequest = undefined; });
  return csrfRequest;
}

export const isCsrfFailure = (status: number, data: unknown) =>
  status === 403 && typeof data === 'object' && data !== null && String((data as { detail?: unknown }).detail ?? '').startsWith('CSRF Failed');

export function errorText(data: unknown): string {
  if (typeof data === 'string') return data;
  if (Array.isArray(data)) return data.map(errorText).join(' ');
  if (!data || typeof data !== 'object') return '';
  const record = data as Record<string, unknown>;
  // RFC 9457 problem responses (see docs/api/README.md): show the message and the request ID, not the metadata.
  if (typeof record.code === 'string' && typeof record.detail === 'string') {
    return typeof record.request_id === 'string' ? `${record.detail} (${record.request_id})` : record.detail;
  }
  return Object.values(record).map(errorText).filter(Boolean).join(' ');
}

export class ApiError extends Error {
  constructor(public status: number, public data: unknown) {
    super(errorText(data) || (status === 401 || status === 403 ? 'Access denied.' : 'The request could not be completed.'));
  }
}

export async function api<T>(path: string, options: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...request } = options;
  const method = (request.method ?? (json === undefined ? 'GET' : 'POST')).toUpperCase();
  const headers = new Headers(request.headers);
  headers.set('Accept', 'application/json');
  if (json !== undefined) headers.set('Content-Type', 'application/json');
  const body = json === undefined ? request.body : JSON.stringify(json);
  const send = async (refresh = false) => {
    if (!safeMethods.includes(method)) headers.set('X-CSRFToken', await csrfToken(refresh));
    const response = await fetch(prefix + path, { ...request, method, headers, credentials: 'same-origin', body });
    return { response, data: await response.json().catch(() => undefined) as unknown };
  };
  let { response, data } = await send();
  // The CSRF cookie can be missing or replaced (another tab signed in). Fetch a fresh one and try once more.
  if (isCsrfFailure(response.status, data)) ({ response, data } = await send(true));
  if (!response.ok) {
    // A 401 outside sign-in means the session ended (idle or lifetime limit, password reset, account disabled).
    if (response.status === 401 && !path.startsWith('auth/')) window.dispatchEvent(new Event(SIGNED_OUT));
    throw new ApiError(response.status, data);
  }
  return data as T;
}

export async function listAll<T>(path: string): Promise<T[]> {
  const collected: T[] = [];
  let next: string | undefined = path;
  while (next) {
    const data: T[] | { results: T[]; next?: string } = await api(next);
    collected.push(...rows(data));
    next = undefined;
    if (!Array.isArray(data) && data.next) {
      const url: URL = new URL(data.next, window.location.origin);
      if (url.pathname.startsWith(prefix)) next = url.pathname.slice(prefix.length) + url.search;
    }
  }
  return collected;
}

export function rows<T>(data: T[] | { results?: T[] } | undefined): T[] {
  return Array.isArray(data) ? data : data?.results ?? [];
}

export const label = (value: string | { name: string } | undefined) => typeof value === 'string' ? value : value?.name ?? '';
export const amount = (value: string | number, currency = 'USD', locale = 'en') =>
  new Intl.NumberFormat(locale === 'km' ? 'km-KH' : 'en-US', { style: 'currency', currency, maximumFractionDigits: currency === 'KHR' ? 0 : 2 }).format(Number(value));
export const totalOf = (items: CartLine[]) =>
  (items.reduce((sum, item) => sum + Math.round(Number(item.variant.price) * 100) * item.quantity, 0) / 100).toFixed(2);
export const lineKey = (item: CartLine) => item.variant.id + ':' + (item.unitId ?? 'default');
export const statusName = (value: string | undefined) => (value || '—').replaceAll('_', ' ').toLowerCase();
export const orderAction = (id: number, action: string, json = {}) =>
  api<Order>('orders/' + id + '/actions/', { json: { action, ...json } });
export const isEmployee = (user: User | null) => user && (user.is_staff || ['OWNER', 'MANAGER', 'CASHIER', 'STOCK_KEEPER', 'STOCKKEEPER'].includes(user.role?.toUpperCase()));
export const newKey = () => crypto.randomUUID();

export function productImage(product: Product): string {
  const image = product.image_url || product.image || product.images?.[0];
  if (typeof image === 'string' && image) return image;
  if (typeof image === 'object' && (image.url || image.image_url)) return (image.url || image.image_url)!;
  const productLabel = (product.name + ' ' + label(product.brand)).toLowerCase();
  const key = /charger|cable|charging/.test(productLabel) ? 'charger' : /earbuds|airpods|buds|headphones/.test(productLabel) ? 'earbuds'
    : /apple|iphone/.test(productLabel) ? 'iphone' : /samsung|galaxy/.test(productLabel) ? 'samsung'
    : /honor/.test(productLabel) ? 'honor' : 'pixel';
  return '/images/' + key + '.webp';
}
