import { describe, expect, it } from 'vitest';
import { attemptFor, fingerprint, keepMethod, lineWarning, nextStep, paymentMethods, quoteItems, readAttempt } from './checkout-logic';

const line = (id: number, quantity: number, unitId?: number, price = '999.00') =>
  ({ variant: { id, sku: 'SKU-' + id, price, color: '', storage: '', ram: '', available: 5, condition: 'NEW' }, quantity, unitId });

describe('quoteItems', () => {
  it('sends ids and quantities only, never a price', () => {
    const items = quoteItems([line(4, 2), line(9, 1, 31, '1.00')]);
    expect(items).toEqual([{ variant_id: 4, quantity: 2 }, { variant_id: 9, quantity: 1, unit_id: 31 }]);
    expect(JSON.stringify(items).includes('price')).toBe(false);
  });
});

describe('paymentMethods', () => {
  it('offers pay-at-pickup for pickup and cash on delivery only where the area allows it (D-24)', () => {
    expect(paymentMethods('PICKUP', undefined, null)).toEqual(['PICKUP']);
    expect(paymentMethods('DELIVERY', { cod_allowed: true }, null)).toEqual(['COD']);
    expect(paymentMethods('DELIVERY', { cod_allowed: false }, null)).toEqual([]);
    expect(paymentMethods('DELIVERY', { cod_allowed: false }, 'KHQR_MOCK')).toEqual(['KHQR_MOCK']);
    expect(paymentMethods('PICKUP', undefined, 'KHQR_MOCK')).toEqual(['PICKUP', 'KHQR_MOCK']);
    // Phase 10: the server names one KHQR method, the real provider when configured, never both.
    expect(paymentMethods('DELIVERY', { cod_allowed: true }, 'KHQR')).toEqual(['COD', 'KHQR']);
  });
  it('keeps a still-offered choice and otherwise falls back to the first offer', () => {
    expect(keepMethod('KHQR_MOCK', ['COD', 'KHQR_MOCK'])).toBe('KHQR_MOCK');
    expect(keepMethod('COD', ['PICKUP'])).toBe('PICKUP');
    expect(keepMethod('COD', [])).toBe('');
  });
});

describe('attemptFor', () => {
  const keys = () => { let count = 0; return () => 'key-' + (++count); };
  it('reuses the key for the same request so a retry or refresh cannot order twice', () => {
    const makeKey = keys();
    const first = attemptFor(null, '{"a":1}', 1000, makeKey);
    expect(first.key).toBe('key-1');
    expect(attemptFor(first, '{"a":1}', 5000, makeKey)).toEqual(first);
  });
  it('uses a new key when the request changes or the saved attempt is a day old', () => {
    const makeKey = keys();
    const first = attemptFor(null, '{"a":1}', 0, makeKey);
    expect(attemptFor(first, '{"a":2}', 10, makeKey).key).toBe('key-2');
    expect(attemptFor(first, '{"a":1}', 24 * 60 * 60 * 1000 + 1, makeKey).key).toBe('key-3');
  });
  it('ignores damaged saved attempts', () => {
    expect(readAttempt('not json')).toBe(null);
    expect(readAttempt('{"key":1,"fingerprint":"x","at":0}')).toBe(null);
    expect(readAttempt('{"key":"k","payload":"x","at":3}')).toBe(null);
    expect(readAttempt('{"key":"k","fingerprint":"x","at":3}')).toEqual({ key: 'k', fingerprint: 'x', at: 3 });
  });
});

describe('words', () => {
  it('explains each bag warning and leaves unknown codes alone', () => {
    expect(lineWarning('LOW_STOCK', 2)?.[0]).toContain('Only 2 left');
    expect(lineWarning('DEVICE_SOLD', 0)?.[1]).toContain('ឧបករណ៍');
    expect(lineWarning('SOMETHING_NEW', 0)).toBe(null);
  });
  it('states the next step with the configured holds and never claims a payment', () => {
    const holds = { khqrMinutes: 10, pickupHours: 24 };
    expect(nextStep('KHQR_MOCK', holds)[0]).toContain('10 minutes');
    expect(nextStep('KHQR', holds)[0]).toContain('10 minutes');
    expect(nextStep('KHQR', holds)[0]).toContain('ABA Mobile');
    expect(nextStep('PICKUP', holds)[0]).toContain('24 hours');
    for (const method of ['COD', 'PICKUP', 'KHQR_MOCK', 'KHQR']) expect(/\bpaid\b/i.test(nextStep(method, holds)[0])).toBe(false);
  });
});

describe('fingerprint', () => {
  it('is stable, short and keeps no personal details', () => {
    const request = '{"contact":{"name":"Dara","phone":"012 345 678","address":"Street 1"}}';
    expect(fingerprint(request)).toBe(fingerprint(request));
    expect(fingerprint(request) === fingerprint(request.replace('Street 1', 'Street 2'))).toBe(false);
    const stored = JSON.stringify(attemptFor(null, request, 0, () => 'key'));
    expect(stored.includes('Dara') || stored.includes('012') || stored.includes('Street')).toBe(false);
  });
});
