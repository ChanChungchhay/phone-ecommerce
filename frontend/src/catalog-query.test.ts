import { describe, expect, it } from 'vitest';
import { activeFilters, estimate, imageSet, pageWindow, shopApiPath } from './catalog-query';

const api = (query: string, fixed = {}) => new URLSearchParams(shopApiPath(new URLSearchParams(query), fixed).split('?')[1]);

describe('shopApiPath', () => {
  it('maps the shop address to the catalog API, newest first by default', () => {
    const query = api('q=%20iphone%20%20128%20&brand=apple&condition=used&storage=128%20GB&min=100&max=999.5&stock=1&sort=price-asc&page=3');
    expect(Object.fromEntries(query)).toEqual({
      search: 'iphone 128', brand: 'apple', condition: 'USED', storage: '128 GB', min_price: '100', max_price: '999.5',
      in_stock: 'true', ordering: 'price', page: '3', page_size: '12',
    });
    expect(api('').get('ordering')).toBe('-created_at');
  });
  it('drops malformed values instead of sending them', () => {
    const query = api('brand=../x&condition=broken&min=-5&max=1e9&page=0&sort=random&stock=yes&category=a%20b');
    expect([...query.keys()].sort()).toEqual(['ordering', 'page_size']);
    expect(api('page=2.5').has('page')).toBe(false);
  });
  it('fixed brand and category routes win over the address', () => {
    const query = api('brand=samsung&category=accessories', { brand: 'apple', category: 'smartphones' });
    expect(query.get('brand')).toBe('apple');
    expect(query.get('category')).toBe('smartphones');
  });
});

describe('activeFilters', () => {
  it('lists the filters a reader set, but not the page, sort, search or a fixed route', () => {
    const params = new URLSearchParams('q=pixel&brand=google&condition=NEW&page=2&sort=name&stock=1');
    expect(activeFilters(params).map((filter) => filter.key)).toEqual(['brand', 'condition', 'stock']);
    expect(activeFilters(params, { brand: 'google' }).map((filter) => filter.key)).toEqual(['condition', 'stock']);
  });
});

describe('pageWindow', () => {
  it('keeps the first, last and nearby pages, with gaps between', () => {
    expect(pageWindow(1, 1)).toEqual([1]);
    expect(pageWindow(2, 4)).toEqual([1, 2, 3, 4]);
    expect(pageWindow(10, 20)).toEqual([1, 'gap', 8, 9, 10, 11, 12, 'gap', 20]);
    expect(pageWindow(1, 9)).toEqual([1, 2, 3, 'gap', 9]);
  });
});

describe('estimate', () => {
  it('converts with the owner rate, rounding riel to 100 and dollars to the cent', () => {
    expect(estimate('999.00', 'USD', 'KHR', '4100.0000')).toBe(4_095_900);
    expect(estimate('19.99', 'USD', 'KHR', '4100')).toBe(82_000);
    expect(estimate('1640000', 'KHR', 'USD', '4100')).toBe(400);
    expect(estimate('10000', 'KHR', 'USD', '4100')).toBe(2.44);
  });
  it('gives the price itself in the same currency, and nothing without a valid rate', () => {
    expect(estimate('5', 'USD', 'USD', null)).toBe(5);
    expect(estimate('5', 'USD', 'KHR', null)).toBe(null);
    expect(estimate('5', 'USD', 'KHR', '0')).toBe(null);
    expect(estimate('abc', 'USD', 'KHR', '4100')).toBe(null);
    expect(estimate('5', 'USD', 'EUR', '4100')).toBe(null);
  });
});

describe('imageSet', () => {
  it('offers the smaller copies of bundled demo photos and nothing for uploads', () => {
    expect(imageSet('/images/hero.webp')).toBe('/images/hero-768.webp 768w, /images/hero-1280.webp 1280w, /images/hero.webp 1800w');
    expect(imageSet('/images/iphone.webp')).toBe('/images/iphone-480.webp 480w, /images/iphone.webp 1230w');
    expect(imageSet('/media/catalog/a.webp')).toBe(undefined);
    expect(imageSet('/images/unknown.webp')).toBe(undefined);
  });
});
