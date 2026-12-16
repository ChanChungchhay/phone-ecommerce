import { describe, expect, it } from 'vitest';
import { paymentSeconds, paymentView, refundAvailable, watchPayment } from './payment-state';
import { nextStep } from './checkout-logic';

const pending = {
  status: 'PENDING', payment_status: 'PENDING', payment_method: 'KHQR_MOCK',
  server_time: '2026-06-01T16:00:00+07:00', expires_at: '2026-06-01T09:15:00Z',
  mock_enabled: true, can_retry_payment: false,
  payments: [{ id: 2, status: 'PENDING', amount: '60.00' }],
};
const failed = {
  ...pending, payment_status: 'FAILED', can_retry_payment: true,
  payments: [{ id: 3, status: 'FAILED', amount: '60.00' }, { id: 1, status: 'FAILED', amount: '60.00' }],
};

describe('Demo KHQR', () => {
  it('counts down from the server time and never invents a hold when dates are missing', () => {
    expect(paymentSeconds(pending, 0)).toBe(900);
    expect(paymentSeconds(pending, 899_500)).toBe(1);
    expect(paymentSeconds(pending, 960_000)).toBe(0);
    expect(paymentSeconds({ ...pending, server_time: undefined }, 0)).toBe(null);
    expect(paymentView(pending, null).kind).toBe('checking');
  });

  it('shows the code only during a server-confirmed pending window', () => {
    expect(paymentView(pending, 60).kind).toBe('waiting');
    expect(paymentView({ ...pending, payment_method: 'COD' }, 60).kind).toBe('hidden');
    expect(paymentView({ ...pending, mock_enabled: false }, 60).kind).toBe('disabled');
    expect(paymentView({ ...pending, status: 'CANCELLED' }, 60).kind).toBe('closed');
    expect(paymentView(pending, 0)).toEqual({ kind: 'ended' });
    expect(watchPayment(pending)).toBe(true);
  });

  it('keeps checking uncertain payments and blocks retry even after a different attempt failed', () => {
    for (const status of ['UNKNOWN', 'REVIEW', 'PENDING_REVIEW']) {
      const uncertain = { ...failed, payments: [...failed.payments, { id: 2, status, amount: '60.00' }] };
      expect(paymentView(uncertain, 60)).toEqual({ kind: 'review' });
      expect(paymentView(uncertain, 0)).toEqual({ kind: 'review' });
      expect(watchPayment(uncertain)).toBe(true);
    }
  });

  it('binds the retry to the latest attempt and checks permissions and the hold', () => {
    expect(paymentView(failed, 30)).toEqual({ kind: 'failed', retryId: 3 });
    expect(paymentView({ ...failed, can_retry_payment: false }, 30)).toEqual({ kind: 'failed', retryId: undefined });
    expect(paymentView(failed, 0)).toEqual({ kind: 'ended' });
    expect(paymentView({ ...failed, payment_status: 'EXPIRED', payments: [{ id: 5, status: 'EXPIRED', amount: '60.00' }] }, 30))
      .toEqual({ kind: 'expired', retryId: 5 });
  });

  it('flags a late or second charge for review even after order closure or a verified receipt', () => {
    const late = { ...failed, status: 'CANCELLED', payments: [{ id: 3, status: 'REVIEW', amount: '60.00' }] };
    expect(paymentView(late, 0)).toEqual({ kind: 'review' });
    expect(watchPayment(late)).toBe(true);
    const double = { ...late, status: 'CONFIRMED', payment_status: 'PAID' };
    expect(paymentView(double, 0)).toEqual({ kind: 'review' });
  });

  it('keeps polling a pending refund on a cancelled order until its outcome is recorded', () => {
    const refund = { id: 9, reference: 'test-9', status: 'PENDING', amount: '60.00' };
    const cancelled = { ...pending, status: 'CANCELLED', payment_status: 'REFUND_DUE', refunds: [refund] };
    expect(paymentView(cancelled, 0)).toEqual({ kind: 'refunding' });
    expect(watchPayment(cancelled)).toBe(true);
    expect(watchPayment({ ...cancelled, refunds: [{ ...refund, status: 'FAILED' }] })).toBe(false);
    expect(refundAvailable(cancelled)).toBe(false);
    expect(refundAvailable({ ...cancelled, refunds: [{ ...refund, status: 'FAILED' }] })).toBe(true);
  });

  it('only offers refunds for a paid cancellation or an accepted return with captured funds', () => {
    const paid = { ...pending, payment_status: 'PAID' };
    const returned = { id: 2, line_id: 1, reference: 'r2', quantity: 1, disposition: 'RESTOCK', status: 'ACCEPTED', reason: 'Inspected' };
    for (const status of ['CONFIRMED', 'PROCESSING', 'SHIPPED', 'CANCELLED', 'READY_FOR_PICKUP']) {
      expect(refundAvailable({ ...paid, status, returns: [returned] })).toBe(false);
    }
    const completed = { ...paid, status: 'COMPLETED' };
    expect(refundAvailable(completed)).toBe(false);
    expect(refundAvailable({ ...completed, returns: [{ ...returned, status: 'REJECTED' }] })).toBe(false);
    expect(refundAvailable({ ...completed, returns: [returned], payment_status: 'PARTIALLY_REFUNDED' })).toBe(true);
    expect(refundAvailable({ ...completed, returns: [returned], payment_status: 'REFUNDED' })).toBe(false);
    expect(refundAvailable({ ...completed, returns: [returned], mock_enabled: false })).toBe(false);
    expect(refundAvailable({ ...completed, returns: [returned], payment_method: 'CASH', mock_enabled: false })).toBe(true);
  });

  it('requires the order payment state before reporting success and stops polling when paid', () => {
    const attemptPaid = { ...pending, payments: [{ id: 2, status: 'PAID', amount: '60.00' }] };
    expect(paymentView(attemptPaid, 20).kind).toBe('checking');
    const paid = { ...attemptPaid, payment_status: 'PAID', status: 'CONFIRMED' };
    expect(paymentView(paid, 0).kind).toBe('verified');
    expect(watchPayment(paid)).toBe(false);
  });

  it('makes the demo limitation explicit in both languages at checkout', () => {
    const [english, khmer] = nextStep('KHQR_MOCK', { khqrMinutes: 10, pickupHours: 24 });
    expect(english).toContain('No money');
    expect(khmer).toContain('គ្មានការផ្ទេរប្រាក់');
  });
});

describe('KHQR through ABA PayWay', () => {
  const handoff = { attempt_id: 2, has_qr_image: true, deeplink: 'abamobilebank://test', expires_at: '2026-06-01T09:13:00Z', sandbox: true };
  const live = { ...pending, payment_method: 'KHQR', mock_enabled: false, khqr_enabled: true, payment_handoff: handoff };

  it('shows the provider QR only once it exists for the latest attempt', () => {
    expect(paymentView(live, 60).kind).toBe('waiting');
    expect(paymentView({ ...live, payment_handoff: null }, 60).kind).toBe('preparing');
    expect(paymentView({ ...live, payment_handoff: { ...handoff, attempt_id: 1 } }, 60).kind).toBe('preparing');
    expect(paymentView({ ...live, khqr_enabled: false }, 60).kind).toBe('disabled');
    expect(watchPayment(live)).toBe(true);
  });

  it('counts down to the QR expiry, which falls before the stock hold ends', () => {
    expect(paymentSeconds(live, 0)).toBe(780);
    expect(paymentSeconds({ ...live, payment_handoff: null }, 0)).toBe(900);
    expect(paymentView(live, 0)).toEqual({ kind: 'ended' });
  });

  it('never reports success before the server has verified the payment', () => {
    const attemptPaid = { ...live, payments: [{ id: 2, status: 'PAID', amount: '60.00' }], payment_handoff: null };
    expect(paymentView(attemptPaid, 30).kind).toBe('checking');
    expect(paymentView({ ...attemptPaid, payment_status: 'PAID', status: 'CONFIRMED' }, 0).kind).toBe('verified');
    expect(paymentView({ ...live, payments: [{ id: 2, status: 'REVIEW', amount: '60.00' }] }, 30).kind).toBe('review');
  });

  it('keeps manual refunds available while the provider is switched off', () => {
    const returned = { id: 2, line_id: 1, reference: 'r2', quantity: 1, disposition: 'RESTOCK', status: 'ACCEPTED', reason: 'Inspected' };
    const done = { ...live, status: 'COMPLETED', payment_status: 'PAID', khqr_enabled: false, returns: [returned] };
    expect(refundAvailable(done)).toBe(true);
  });
});
