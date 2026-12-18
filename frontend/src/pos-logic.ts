/**
 * Till rules that do not need the network (Phase 11). The server checks every one of them again:
 * these only keep the screen honest and stop a sale that would be refused.
 */
import type { Product, Variant } from './api';

const places = (currency: string) => (currency === 'KHR' ? 0 : 2);

/** Money in minor units (cents, or whole riel). NaN for text that is not an amount in this currency. */
export function toMinor(value: string | number, currency: string): number {
  const text = String(value).trim();
  if (!/^\d+(\.\d+)?$/.test(text)) return NaN;
  const [whole, fraction = ''] = text.split('.');
  const digits = places(currency);
  if (/[1-9]/.test(fraction.slice(digits))) return NaN; // more precision than the currency has (riel has no cents)
  return Number(whole) * 10 ** digits + Number(fraction.padEnd(digits, '0').slice(0, digits) || '0');
}

export const fromMinor = (value: number, currency: string) => (value / 10 ** places(currency)).toFixed(places(currency));

/** Suggested notes for a cash payment: the exact amount, then the next round amounts above it. */
export function quickCash(total: string, currency: string): string[] {
  const due = toMinor(total, currency);
  if (!(due > 0)) return [];
  const notes = (currency === 'KHR' ? [1000, 5000, 10000, 50000, 100000] : [500, 1000, 2000, 5000, 10000]);
  const amounts = [due, ...notes.map((note) => Math.ceil(due / note) * note)];
  return [...new Set(amounts)].slice(0, 4).map((value) => fromMinor(value, currency));
}

export type TenderCheck = { ok: true; change: string } | { ok: false; reason: 'missing' | 'invalid' | 'short' };

/** D-14: tender and change in the sale currency only; never less than the total. */
export function checkTender(total: string, tendered: string, currency: string): TenderCheck {
  if (!tendered.trim()) return { ok: false, reason: 'missing' };
  const paid = toMinor(tendered, currency);
  if (Number.isNaN(paid)) return { ok: false, reason: 'invalid' };
  const due = toMinor(total, currency);
  if (paid < due) return { ok: false, reason: 'short' };
  return { ok: true, change: fromMinor(paid - due, currency) };
}

export type DiscountLimit = { allowed: boolean; unlimited: boolean; rate: string };

/** D-07: cashiers none, managers a share of the sale, the owner up to the whole subtotal. */
export function discountCap(subtotal: string, limit: DiscountLimit | undefined, currency: string): string {
  const base = toMinor(subtotal, currency);
  if (!limit?.allowed || !(base > 0)) return fromMinor(0, currency);
  if (limit.unlimited) return fromMinor(base, currency);
  const [whole, fraction = ''] = limit.rate.split('.');
  const rate = Number(whole) * 10000 + Number(fraction.padEnd(4, '0').slice(0, 4));
  return fromMinor(Math.floor((base * rate) / 10000), currency);
}

/** One line of the sale. A serialized phone is always its own line, quantity one, with an optional chosen device. */
export type PosLine = { key: string; product: Product; variant: Variant; quantity: number; unitId?: number; serial?: string };

let lineCounter = 0;

/** Add an item. Quantity-tracked items add up to what is available; each device of a serialized item is a new line. */
export function addLine(lines: PosLine[], product: Product, variant: Variant, unit?: { id: number; serial: string }): PosLine[] {
  if (variant.track_serial) {
    if (unit && lines.some((line) => line.unitId === unit.id)) return lines;
    const taken = lines.filter((line) => line.variant.id === variant.id).length;
    if (taken >= variant.available) return lines;
    return [...lines, { key: variant.id + ':' + ++lineCounter, product, variant, quantity: 1, unitId: unit?.id, serial: unit?.serial }];
  }
  const found = lines.find((line) => line.variant.id === variant.id);
  if (!found) return variant.available > 0 ? [...lines, { key: variant.id + ':qty', product, variant, quantity: 1 }] : lines;
  return lines.map((line) => line === found ? { ...line, quantity: Math.min(line.quantity + 1, variant.available) } : line);
}

export function lineCount(lines: PosLine[]) {
  return lines.reduce((sum, line) => sum + line.quantity, 0);
}

export function subtotalOf(lines: PosLine[], currency: string): string {
  return fromMinor(lines.reduce((sum, line) => sum + toMinor(line.variant.price, currency) * line.quantity, 0), currency);
}

export function saleItems(lines: PosLine[]) {
  return lines.map((line) => ({ variant_id: line.variant.id, quantity: line.quantity, ...(line.unitId ? { unit_id: line.unitId } : {}) }));
}

/**
 * A keyboard-wedge scanner types a whole code in a burst: at least six characters, each a few
 * milliseconds apart, then Enter. People type far slower, so their keys go to the focused field.
 */
export function looksScanned(gaps: number[]): boolean {
  if (gaps.length < 5) return false;
  const sorted = [...gaps].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)] < 35;
}

export type SaleBlock = 'offline' | 'uncertain' | 'busy' | 'role' | 'empty' | 'no-shift' | 'currency' | 'tender' | 'qr-off' | 'discount';

/** The first reason the sale cannot be sent now, or null. Offline always blocks: V1 never sells unverified. */
export function saleBlocked(state: {
  online: boolean; uncertain: boolean; busy: boolean; canSell: boolean; lines: number; method: string;
  shiftCurrency?: string; saleCurrency: string; tender: TenderCheck; qrAvailable: boolean; discountOk: boolean;
}): SaleBlock | null {
  if (!state.online) return 'offline';
  if (state.uncertain) return 'uncertain';
  if (state.busy) return 'busy';
  if (!state.canSell) return 'role';
  if (!state.lines) return 'empty';
  if (!state.discountOk) return 'discount';
  if (state.method === 'CASH') {
    if (!state.shiftCurrency) return 'no-shift';
    if (state.shiftCurrency !== state.saleCurrency) return 'currency';
    if (!state.tender.ok) return 'tender';
  } else if (!state.qrAvailable) return 'qr-off';
  return null;
}

/** D-08: who reviews a closing count, from the difference and the owner limit in the shift currency. */
export function countReview(counted: string, expected: string, currency: string, ownerAbove: string | null) {
  const count = toMinor(counted, currency);
  if (Number.isNaN(count)) return null;
  const difference = count - toMinor(expected, currency);
  const limit = ownerAbove === null ? null : toMinor(ownerAbove, currency);
  const level = difference === 0 ? '' : limit === null || Math.abs(difference) > limit ? 'OWNER' : 'MANAGER';
  return { difference: fromMinor(Math.abs(difference), currency), short: difference < 0, level } as const;
}
