import type { User } from './api';

/** True when the signed-in staff member may use a permission. Owners may use every permission. */
export function has(user: User | null, permission: string, defaultRoles: string[] = []) {
  return !!user && (user.role.toUpperCase() === 'OWNER' || user.permissions?.[permission] === true ||
    (user.permissions?.[permission] === undefined && defaultRoles.includes(user.role.toUpperCase())));
}

export type AdminGroup = 'overview' | 'sales' | 'stock' | 'system';
export type AdminSection = { value: string; en: string; km: string; group: AdminGroup };

/** The admin sections this staff member may open, in sidebar order. The quick search uses the same list. */
export function adminSections(user: User | null): AdminSection[] {
  const reports = has(user, 'view_reports') && has(user, 'see_cost');
  const orders = has(user, 'view_orders') || has(user, 'fulfill_orders');
  const stock = has(user, 'read_inventory');
  const sections: (AdminSection & { visible: boolean })[] = [
    { value: 'overview', en: 'Dashboard', km: 'ផ្ទាំងសង្ខេប', group: 'overview', visible: reports || orders || stock },
    { value: 'orders', en: 'Orders', km: 'ការបញ្ជាទិញ', group: 'sales', visible: orders },
    { value: 'payments', en: 'Payments', km: 'ការទូទាត់', group: 'sales', visible: has(user, 'manage_payments') },
    { value: 'shifts', en: 'Cash shifts', km: 'វេនសាច់ប្រាក់', group: 'sales', visible: has(user, 'manage_payments') },
    { value: 'reports', en: 'Reports', km: 'របាយការណ៍', group: 'sales', visible: reports },
    { value: 'inventory', en: 'Inventory', km: 'ស្តុក', group: 'stock', visible: stock },
    { value: 'catalog', en: 'Catalog', km: 'កាតាឡុក', group: 'stock', visible: has(user, 'manage_catalog') },
    { value: 'purchases', en: 'Purchasing', km: 'ការទិញចូល', group: 'stock', visible: has(user, 'receive_purchase') },
    { value: 'notifications', en: 'Notifications', km: 'ការជូនដំណឹង', group: 'system', visible: has(user, 'manage_notifications') },
    { value: 'delivery', en: 'Delivery areas', km: 'តំបន់ដឹកជញ្ជូន', group: 'system', visible: has(user, 'manage_delivery') },
    { value: 'currency', en: 'Exchange rate', km: 'អត្រាប្តូរប្រាក់', group: 'system', visible: has(user, 'manage_exchange_rate') },
    { value: 'store', en: 'Store & registers', km: 'ហាង និងម៉ាស៊ីនគិតលុយ', group: 'system', visible: has(user, 'manage_store') },
    { value: 'audit', en: 'Audit', km: 'សវនកម្ម', group: 'system', visible: has(user, 'read_audit') },
    { value: 'staff', en: 'Staff', km: 'បុគ្គលិក', group: 'system', visible: has(user, 'manage_roles') },
  ];
  return sections.filter((section) => section.visible).map(({ visible: _visible, ...section }) => section);
}

/** Status words grouped by what they mean for the reader. The chip always shows the word too. */
export function statusTone(value: string | undefined): 'good' | 'wait' | 'bad' | 'info' {
  if (!value) return 'info';
  if (['COMPLETED', 'PAID', 'FULFILLED', 'SUCCESS', 'ACCEPTED', 'PAYMENT_VERIFIED'].includes(value)) return 'good';
  if (['CANCELLED', 'FAILED', 'EXPIRED', 'REJECTED', 'RETURNED', 'REFUNDED', 'PARTIALLY_REFUNDED', 'TIMEOUT'].includes(value)) return 'bad';
  if (['PENDING', 'UNPAID', 'REVIEW', 'UNFULFILLED', 'RETRY', 'REFUND_DUE'].includes(value)) return 'wait';
  return 'info';
}

/**
 * Where to go after signing in. Only pages on this list are accepted, so a crafted ?next= link
 * cannot send someone to another site or an unexpected page.
 */
export function nextPath(next: string | null, audience: 'customer' | 'staff'): string | undefined {
  if (!next) return undefined;
  if (next === '/pos' || next === '/admin') return next;
  if (audience === 'customer' && (next === '/checkout' || /^\/orders\/[0-9]+$/.test(next))) return next;
  return undefined;
}

/** The first workspace page for a staff member: the POS for those who sell, otherwise the admin. */
export const staffHome = (user: User | null) => has(user, 'create_pos') ? '/pos' : '/admin';
