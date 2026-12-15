import { describe, expect, it } from 'vitest';
import { applyScan, canScan, deviceProblems, luhnValid, newDevice, remaining } from './stockInput';

const VALID = '490154203237518';
const SECOND = '356938035643809';

describe('luhnValid', () => {
  it('accepts IMEIs with a correct check digit', () => {
    expect(luhnValid(VALID)).toBe(true);
    expect(luhnValid(SECOND)).toBe(true);
  });
  it('refuses a wrong check digit, short numbers and letters', () => {
    expect(luhnValid('490154203237519')).toBe(false);
    expect(luhnValid('49015420323751')).toBe(false);
    expect(luhnValid('49015420323751A')).toBe(false);
  });
});

describe('applyScan', () => {
  it('starts a device from a serial and optional IMEIs', () => {
    const rows = applyScan([], 'c39xk1, ' + VALID);
    expect(rows.length).toBe(1);
    expect(rows[0].serial).toBe('C39XK1');
    expect(rows[0].imeis).toEqual([VALID]);
  });
  it('adds a lone IMEI scan to the last device, up to two', () => {
    let rows = applyScan([], 'SN-1');
    rows = applyScan(rows, VALID);
    rows = applyScan(rows, SECOND);
    expect(rows.length).toBe(1);
    expect(rows[0].imeis).toEqual([VALID, SECOND]);
    rows = applyScan(rows, '012345678901234');
    expect(rows.length).toBe(2);
  });
  it('ignores an empty scan', () => {
    expect(applyScan([], '  ,  ')).toEqual([]);
  });
  it('still takes IMEIs for the last due device but refuses an extra device', () => {
    let rows = applyScan([], 'SN-1', 1);
    expect(canScan(rows, 1)).toBe(true);
    rows = applyScan(rows, VALID, 1);
    expect(rows[0].imeis).toEqual([VALID]);
    const refused = applyScan(rows, 'SN-2', 1);
    expect(refused).toBe(rows);
    rows = applyScan(rows, SECOND, 1);
    expect(canScan(rows, 1)).toBe(false);
    expect(canScan([], 0)).toBe(false);
  });
});

describe('deviceProblems', () => {
  it('finds bad serials, bad check digits, repeats and known identifiers', () => {
    const rows = [newDevice('SN-1', [VALID]), newDevice('sn-1'), newDevice('x!'), newDevice('SN-3', ['490154203237519']), newDevice('SN-4', [SECOND])];
    const problems = deviceProblems(rows, [SECOND]);
    expect(problems[rows[0].key]).toContain('repeated:SN-1');
    expect(problems[rows[1].key]).toContain('repeated:SN-1');
    expect(problems[rows[2].key]).toContain('serial');
    expect(problems[rows[3].key]).toContain('imei:490154203237519');
    expect(problems[rows[4].key]).toContain('known:' + SECOND);
  });
  it('accepts clean rows', () => {
    expect(deviceProblems([newDevice('SN-1', [VALID]), newDevice('SN-2', [SECOND])])).toEqual({});
  });
});

describe('remaining', () => {
  it('never goes below zero', () => {
    expect(remaining({ quantity: 5, received: 2 })).toBe(3);
    expect(remaining({ quantity: 2, received: 2 })).toBe(0);
  });
});
