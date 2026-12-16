import type { Order } from './api';

type PaymentOrder = Pick<Order, 'payment_status' | 'status' | 'payment_method' | 'mock_enabled' | 'refunds' |
  'payments' | 'can_retry_payment' | 'expires_at' | 'server_time' | 'payment_handoff' | 'khqr_enabled'>;

/** KHQR_MOCK is the development simulator; KHQR is the real provider (ABA PayWay). The same screen serves both. */
export const isKhqr = (method?: string) => method === 'KHQR' || method === 'KHQR_MOCK';
export const isDemo = (method?: string) => method === 'KHQR_MOCK';

/** Whether this order's KHQR adapter takes payments now. Older responses only carried mock_enabled. */
function khqrLive(order: PaymentOrder) {
  return order.khqr_enabled ?? (isDemo(order.payment_method) && !!order.mock_enabled);
}

/**
 * The device clock may be wrong. Only count down from the server's most recent snapshot.
 * A provider QR stops taking money before the hold ends, so its own expiry is the deadline shown.
 */
export function paymentSeconds(order: PaymentOrder, elapsedMs: number) {
  const deadline = order.payment_handoff?.expires_at ?? order.expires_at;
  const windowMs = Date.parse(deadline ?? '') - Date.parse(order.server_time ?? '');
  if (!Number.isFinite(windowMs)) return null;
  return Math.max(0, Math.ceil((windowMs - Math.max(0, elapsedMs)) / 1000));
}

const uncertain = ['REVIEW', 'PENDING_REVIEW', 'UNKNOWN'];
const finalUnpaid = ['FAILED', 'EXPIRED'];

function underReview(order: PaymentOrder) {
  return uncertain.includes(order.payment_status) || order.payments?.some((attempt) => uncertain.includes(attempt.status));
}

export function awaitingRefund(order: PaymentOrder) {
  return order.refunds?.some((refund) => refund.status === 'PENDING') ?? false;
}

/** Fulfillment and eligibility are checked again by the server under the order lock. */
export function refundAvailable(order: PaymentOrder & Pick<Order, 'returns'>) {
  if (awaitingRefund(order) || (isDemo(order.payment_method) && !order.mock_enabled)) return false;
  if (order.status === 'CANCELLED') return order.payment_status === 'REFUND_DUE';
  return ['RETURNED', 'COMPLETED'].includes(order.status)
    && ['PAID', 'PARTIALLY_REFUNDED'].includes(order.payment_status)
    && !!order.returns?.some((line) => line.status === 'ACCEPTED');
}

export function watchPayment(order: PaymentOrder) {
  return isKhqr(order.payment_method) &&
    (underReview(order) || awaitingRefund(order) || (order.status === 'PENDING' && order.payment_status === 'PENDING'));
}

/** An elapsed window only hides the code. Only the API can decide payment or stock state. */
export function paymentView(order: PaymentOrder, seconds: number | null) {
  const attempts = order.payments ?? [];
  const last = attempts.reduce<(typeof attempts)[number] | undefined>(
    (latest, attempt) => !latest || latest.id < attempt.id ? attempt : latest, undefined,
  );
  if (!isKhqr(order.payment_method)) return { kind: 'hidden' } as const;
  if (awaitingRefund(order)) return { kind: 'refunding' } as const;
  if (underReview(order)) return { kind: 'review' } as const;
  if (order.payment_status === 'PAID') return { kind: 'verified' } as const;
  if (order.status !== 'PENDING') return { kind: 'closed' } as const;
  if (!khqrLive(order)) return { kind: 'disabled' } as const;
  if (seconds === 0) return { kind: 'ended' } as const;
  if (!last || seconds === null) return { kind: 'checking' } as const;
  if (order.payment_status === 'PENDING' && last.status === 'PENDING') {
    // A real QR is shown only once the provider has issued one for this attempt.
    if (isDemo(order.payment_method) || order.payment_handoff?.attempt_id === last.id) return { kind: 'waiting' } as const;
    return { kind: 'preparing' } as const;
  }
  if (finalUnpaid.includes(order.payment_status) && finalUnpaid.includes(last.status)) {
    return {
      kind: order.payment_status === 'EXPIRED' ? 'expired' : 'failed',
      retryId: order.can_retry_payment ? last.id : undefined,
    } as const;
  }
  return { kind: 'checking' } as const;
}
