import { describe, expect, it } from 'vitest';
import type { Product, Variant } from './api';
import {
  addLine, checkTender, countReview, discountCap, fromMinor, lineCount, looksScanned, quickCash, saleBlocked, saleItems, subtotalOf, toMinor,
} from './pos-logic';

const variant = (id: number, available: number, track_serial = false, price = '100.00'): Variant =>
  ({ id, sku: 'SKU-' + id, price, color: '', storage: '', ram: '', available, condition: 'NEW', currency: 'USD', track_serial });
const product = { id: 1, slug: 'phone', name: 'Phone', title: 'Phone', brand: 'Brand', category: 'Phones', variants: [] } as Product;

describe('money in minor units', () => {
  it('reads dollars to the cent and riel as whole numbers only', () => {
    expect(toMinor('12.5', 'USD')).toBe(1250);
    expect(toMinor('12.50', 'USD')).toBe(1250);
    expect(Number.isNaN(toMinor('12.505', 'USD'))).toBe(true);
    expect(toMinor('12.500', 'USD')).toBe(1250);
    expect(toMinor('4100', 'KHR')).toBe(4100);
    expect(Number.isNaN(toMinor('4100.5', 'KHR'))).toBe(true);
    expect(Number.isNaN(toMinor('-1', 'USD'))).toBe(true);
    expect(Number.isNaN(toMinor('1e3', 'USD'))).toBe(true);
    expect(fromMinor(1250, 'USD')).toBe('12.50');
    expect(fromMinor(4100, 'KHR')).toBe('4100');
  });
  it('suggests the exact amount, then round notes above it', () => {
    expect(quickCash('12.30', 'USD')).toEqual(['12.30', '15.00', '20.00', '50.00']);
    expect(quickCash('20.00', 'USD')).toEqual(['20.00', '50.00', '100.00']);
    expect(quickCash('42300', 'KHR')).toEqual(['42300', '43000', '45000', '50000']);
    expect(quickCash('0', 'USD')).toEqual([]);
  });
});

describe('checkTender (D-14)', () => {
  it('refuses missing, invalid and short cash, and gives change otherwise', () => {
    expect(checkTender('99.99', '', 'USD')).toEqual({ ok: false, reason: 'missing' });
    expect(checkTender('99.99', 'abc', 'USD')).toEqual({ ok: false, reason: 'invalid' });
    expect(checkTender('99.99', '99.98', 'USD')).toEqual({ ok: false, reason: 'short' });
    expect(checkTender('99.99', '99.99', 'USD')).toEqual({ ok: true, change: '0.00' });
    expect(checkTender('99.99', '100', 'USD')).toEqual({ ok: true, change: '0.01' });
    expect(checkTender('40500', '50000', 'KHR')).toEqual({ ok: true, change: '9500' });
    expect(checkTender('40500', '50000.5', 'KHR')).toEqual({ ok: false, reason: 'invalid' });
  });
});

describe('discountCap (D-07)', () => {
  it('gives cashiers nothing, managers a share of the sale and the owner the whole subtotal', () => {
    expect(discountCap('250.00', { allowed: false, unlimited: false, rate: '0.1000' }, 'USD')).toBe('0.00');
    expect(discountCap('250.00', { allowed: true, unlimited: false, rate: '0.1000' }, 'USD')).toBe('25.00');
    expect(discountCap('99.99', { allowed: true, unlimited: false, rate: '0.1000' }, 'USD')).toBe('9.99');
    expect(discountCap('250.00', { allowed: true, unlimited: true, rate: '0.1000' }, 'USD')).toBe('250.00');
    expect(discountCap('41000', { allowed: true, unlimited: false, rate: '0.1000' }, 'KHR')).toBe('4100');
    expect(discountCap('250.00', undefined, 'USD')).toBe('0.00');
  });
});

describe('sale lines', () => {
  it('adds accessories up to the stock and keeps each phone on its own line', () => {
    const cable = variant(1, 2);
    let lines = addLine([], product, cable);
    lines = addLine(lines, product, cable);
    expect(addLine(lines, product, cable)).toEqual(lines);
    expect(lines.length).toBe(1);
    expect(lines[0].quantity).toBe(2);

    const phone = variant(2, 2, true, '999.00');
    lines = addLine(lines, product, phone, { id: 31, serial: 'SN-31' });
    expect(addLine(lines, product, phone, { id: 31, serial: 'SN-31' })).toBe(lines);
    lines = addLine(lines, product, phone);
    expect(addLine(lines, product, phone)).toBe(lines);
    expect(lineCount(lines)).toBe(4);
    expect(subtotalOf(lines, 'USD')).toBe('2198.00');
    expect(saleItems(lines)).toEqual([
      { variant_id: 1, quantity: 2 }, { variant_id: 2, quantity: 1, unit_id: 31 }, { variant_id: 2, quantity: 1 },
    ]);
  });
  it('never adds an item that is out of stock', () => {
    expect(addLine([], product, variant(3, 0))).toEqual([]);
    expect(addLine([], product, variant(4, 0, true))).toEqual([]);
  });
});

describe('looksScanned', () => {
  it('tells a scanner burst from typing', () => {
    expect(looksScanned([8, 9, 7, 10, 8, 9, 11])).toBe(true);
    expect(looksScanned([8, 9, 7])).toBe(false);
    expect(looksScanned([140, 180, 95, 210, 160, 120])).toBe(false);
  });
});

describe('saleBlocked', () => {
  const ready = {
    online: true, uncertain: false, busy: false, canSell: true, lines: 1, method: 'CASH', shiftCurrency: 'USD', saleCurrency: 'USD',
    tender: { ok: true as const, change: '0.00' }, qrAvailable: false, discountOk: true,
  };
  it('allows a complete cash sale and blocks each missing condition', () => {
    expect(saleBlocked(ready)).toBe(null);
    expect(saleBlocked({ ...ready, online: false })).toBe('offline');
    expect(saleBlocked({ ...ready, uncertain: true })).toBe('uncertain');
    expect(saleBlocked({ ...ready, busy: true })).toBe('busy');
    expect(saleBlocked({ ...ready, canSell: false })).toBe('role');
    expect(saleBlocked({ ...ready, lines: 0 })).toBe('empty');
    expect(saleBlocked({ ...ready, discountOk: false })).toBe('discount');
    expect(saleBlocked({ ...ready, shiftCurrency: undefined })).toBe('no-shift');
    expect(saleBlocked({ ...ready, shiftCurrency: 'KHR' })).toBe('currency');
    expect(saleBlocked({ ...ready, tender: { ok: false, reason: 'short' } })).toBe('tender');
  });
  it('needs a live QR method for a QR sale but no shift', () => {
    expect(saleBlocked({ ...ready, method: 'KHQR_MOCK', shiftCurrency: undefined, qrAvailable: true })).toBe(null);
    expect(saleBlocked({ ...ready, method: 'KHQR_MOCK', qrAvailable: false })).toBe('qr-off');
    expect(saleBlocked({ ...ready, method: 'KHQR_MOCK', online: false, qrAvailable: true })).toBe('offline');
  });
});

describe('countReview (D-08)', () => {
  it('sends any difference to a manager and large or unknown-limit ones to the owner', () => {
    expect(countReview('150.00', '150.00', 'USD', '5.00')).toEqual({ difference: '0.00', short: false, level: '' });
    expect(countReview('148.00', '150.00', 'USD', '5.00')).toEqual({ difference: '2.00', short: true, level: 'MANAGER' });
    expect(countReview('155.00', '150.00', 'USD', '5.00')).toEqual({ difference: '5.00', short: false, level: 'MANAGER' });
    expect(countReview('155.01', '150.00', 'USD', '5.00')).toEqual({ difference: '5.01', short: false, level: 'OWNER' });
    expect(countReview('10000', '0', 'KHR', null)).toEqual({ difference: '10000', short: false, level: 'OWNER' });
    expect(countReview('x', '0', 'USD', '5.00')).toBe(null);
  });
});
