import { describe, expect, it } from 'vitest';
import type { User } from './api';
import { adminSections, has, nextPath, staffHome, statusTone } from './access';

const staff = (role: string, permissions?: Record<string, boolean>): User => ({ id: 1, username: role.toLowerCase(), email: '', role, permissions });

describe('has', () => {
  it('lets owners use every permission', () => {
    expect(has(staff('OWNER', { view_reports: false }), 'view_reports')).toBe(true);
  });
  it('follows an explicit permission before the role default', () => {
    expect(has(staff('MANAGER', { manage_payments: false }), 'manage_payments', ['MANAGER'])).toBe(false);
    expect(has(staff('CASHIER', { use_pos: true }), 'use_pos')).toBe(true);
  });
  it('falls back to the role default when the permission is not listed', () => {
    expect(has(staff('CASHIER', {}), 'use_pos', ['CASHIER'])).toBe(true);
    expect(has(staff('STOCK', {}), 'use_pos', ['CASHIER'])).toBe(false);
  });
  it('denies a signed-out visitor', () => {
    expect(has(null, 'use_pos', ['CASHIER'])).toBe(false);
  });
});

describe('adminSections', () => {
  it('shows an owner every section in sidebar order', () => {
    expect(adminSections(staff('OWNER')).map((section) => section.value)).toEqual([
      'overview', 'orders', 'payments', 'shifts', 'reports', 'inventory', 'catalog', 'purchases', 'notifications', 'delivery', 'currency', 'store', 'audit', 'staff',
    ]);
  });
  it('hides reports unless the person may also see cost', () => {
    const values = adminSections(staff('MANAGER', { view_reports: true, see_cost: false, view_orders: true })).map((section) => section.value);
    expect(values).toContain('orders');
    expect(values).not.toContain('reports');
  });
  it('keeps store details and registers for the owner (Phase 11)', () => {
    const manager = adminSections(staff('MANAGER', { manage_payments: true, manage_store: false })).map((section) => section.value);
    expect(manager).toContain('shifts');
    expect(manager.includes('store')).toBe(false);
  });
  it('gives a customer no sections', () => {
    expect(adminSections(staff('CUSTOMER', {}))).toEqual([]);
  });
});

describe('statusTone', () => {
  it('groups statuses by meaning', () => {
    expect(statusTone('COMPLETED')).toBe('good');
    expect(statusTone('CANCELLED')).toBe('bad');
    expect(statusTone('PENDING')).toBe('wait');
    expect(statusTone('SHIPPED')).toBe('info');
    expect(statusTone(undefined)).toBe('info');
  });
});

describe('nextPath', () => {
  it('accepts only listed pages after sign-in', () => {
    expect(nextPath('/checkout', 'customer')).toBe('/checkout');
    expect(nextPath('/orders/42', 'customer')).toBe('/orders/42');
    expect(nextPath('/pos', 'staff')).toBe('/pos');
    expect(nextPath('/admin', 'customer')).toBe('/admin');
  });
  it('refuses other sites, scripts and unlisted pages', () => {
    for (const next of ['https://evil.example/', '//evil.example/pos', '/\\evil.example', 'javascript:alert(1)', '/orders/1/../../admin?x', '/orders/abc', '/checkout?next=//evil', '']) {
      expect(nextPath(next, 'customer')).toBe(undefined);
    }
    expect(nextPath(null, 'staff')).toBe(undefined);
    expect(nextPath('/checkout', 'staff')).toBe(undefined);
  });
});

describe('staffHome', () => {
  it('sends sellers to the POS and everyone else to the admin', () => {
    expect(staffHome(staff('CASHIER', { create_pos: true }))).toBe('/pos');
    expect(staffHome(staff('STOCK_KEEPER', { create_pos: false }))).toBe('/admin');
    expect(staffHome(null)).toBe('/admin');
  });
});
