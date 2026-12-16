/**
 * Checkout rules that need no React, so the unit tests can check them (Phase 08).
 * The server prices and checks everything again; these only decide what the screen offers.
 */
import type { CartLine, DeliveryZone } from './api';

export type Fulfillment = 'PICKUP' | 'DELIVERY';
export type PaymentMethod = 'PICKUP' | 'COD' | 'KHQR' | 'KHQR_MOCK';
/** The KHQR choice the server offers: KHQR (ABA PayWay), KHQR_MOCK (development simulator) or none. */
export type KhqrMethod = 'KHQR' | 'KHQR_MOCK' | null;
type Words = [string, string];

/** The lines the server prices: ids and quantities only. Prices never leave the browser (BR-13). */
export function quoteItems(cart: Pick<CartLine, 'variant' | 'quantity' | 'unitId'>[]) {
  return cart.map(({ variant, quantity, unitId }) => (unitId ? { variant_id: variant.id, quantity, unit_id: unitId } : { variant_id: variant.id, quantity }));
}

/** Payment choices for a fulfillment and zone (D-24): cash on delivery only where the zone allows it. */
export function paymentMethods(fulfillment: Fulfillment, zone: Pick<DeliveryZone, 'cod_allowed'> | undefined, khqr: KhqrMethod): PaymentMethod[] {
  const methods: PaymentMethod[] = fulfillment === 'PICKUP' ? ['PICKUP'] : zone?.cod_allowed ? ['COD'] : [];
  return khqr ? [...methods, khqr] : methods;
}

/** Keep the chosen method when it is still offered, otherwise take the first one offered. */
export function keepMethod(current: string, offered: PaymentMethod[]): PaymentMethod | '' {
  return (offered as string[]).includes(current) ? current as PaymentMethod : offered[0] ?? '';
}

/** What a bag line warning means, in English and Khmer. */
export function lineWarning(code: string, available: number): Words | null {
  switch (code) {
    case 'UNAVAILABLE': return ['No longer on sale. Remove it to continue.', 'លែងលក់ហើយ។ សូមដកចេញដើម្បីបន្ត។'];
    case 'DEVICE_SOLD': return ['This device has been sold. Remove it and choose another.', 'ឧបករណ៍នេះត្រូវបានលក់ហើយ។ សូមដកចេញ ហើយជ្រើសរើសមួយផ្សេង។'];
    case 'OUT_OF_STOCK': return ['Out of stock right now.', 'អស់ពីស្តុកនៅពេលនេះ។'];
    case 'LOW_STOCK': return [`Only ${available} left. Lower the quantity to continue.`, `នៅសល់តែ ${available} ប៉ុណ្ណោះ។ សូមបន្ថយចំនួនដើម្បីបន្ត។`];
    default: return null;
  }
}

/** A saved checkout attempt. It keeps a fingerprint of the request, never the name, phone or address itself. */
export type Attempt = { key: string; fingerprint: string; at: number };
const ATTEMPT_TTL = 24 * 60 * 60 * 1000;

/**
 * A short fingerprint of the order request (53-bit cyrb53 hash), only to tell "same request" from "changed request".
 * It is not a security measure: the server also compares its own hash of the request with the key.
 */
export function fingerprint(text: string): string {
  let h1 = 0xdeadbeef;
  let h2 = 0x41c6ce57;
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    h1 = Math.imul(h1 ^ code, 2654435761);
    h2 = Math.imul(h2 ^ code, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36);
}

/**
 * The idempotency key for a checkout. The same order request keeps the same key, so a double click,
 * a lost answer or a page refresh returns the one order instead of placing another (BR-14).
 */
export function attemptFor(stored: Attempt | null, payload: string, now: number, makeKey: () => string): Attempt {
  const print = fingerprint(payload);
  if (stored && stored.fingerprint === print && now - stored.at < ATTEMPT_TTL) return stored;
  return { key: makeKey(), fingerprint: print, at: now };
}

export function readAttempt(raw: string | null): Attempt | null {
  try {
    const value = JSON.parse(raw || 'null') as Attempt | null;
    return value && typeof value.key === 'string' && typeof value.fingerprint === 'string' && typeof value.at === 'number' ? value : null;
  } catch { return null; }
}

/** What happens after the order is placed, stated plainly; nothing here claims a payment that has not been verified. */
export function nextStep(method: string, holds: { khqrMinutes: number; pickupHours: number }): Words {
  switch (method) {
    case 'COD': return ['Pay the courier in cash when your order arrives.', 'បង់ប្រាក់សុទ្ធឱ្យអ្នកដឹកជញ្ជូន ពេលទំនិញមកដល់។'];
    case 'PICKUP': return [
      `Pay at the store when you collect. We hold your items for ${holds.pickupHours} hours after they are ready.`,
      `បង់ប្រាក់នៅហាងពេលមកយក។ យើងរក្សាទំនិញរបស់អ្នក ${holds.pickupHours} ម៉ោង បន្ទាប់ពីរួចរាល់។`,
    ];
    case 'KHQR_MOCK': return [
      `The demo QR is valid for ${holds.khqrMinutes} minutes. No money will move.`,
      `កូដ QR សាកល្បងមានសុពលភាព ${holds.khqrMinutes} នាទី។ គ្មានការផ្ទេរប្រាក់ពិតប្រាកដទេ។`,
    ];
    case 'KHQR': return [
      `Scan the KHQR code with ABA Mobile or another KHQR banking app. We hold your items for ${holds.khqrMinutes} minutes.`,
      `ស្កេនកូដ KHQR ដោយ ABA Mobile ឬកម្មវិធីធនាគារ KHQR ផ្សេងទៀត។ យើងរក្សាទំនិញរបស់អ្នក ${holds.khqrMinutes} នាទី។`,
    ];
    default: return ['', ''];
  }
}
