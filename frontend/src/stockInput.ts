/** Device entry for receiving stock: barcode scans or typing, checked before anything is sent. */

export type DeviceRow = {
  key: string;
  serial: string;
  imeis: string[];
  accepted: boolean;
  grade: string;
  battery: string;
  notes: string;
  history: string;
  warranty: string;
  terms: string;
  photos: string;
};

const serialPattern = /^[A-Za-z0-9][A-Za-z0-9./-]{2,99}$/;
let rowCounter = 0;

/** True when a 15-digit IMEI has a valid Luhn check digit (the same rule the server applies). */
export function luhnValid(digits: string): boolean {
  if (!/^[0-9]{15}$/.test(digits)) return false;
  let total = 0;
  [...digits].reverse().forEach((character, index) => {
    let value = Number(character);
    if (index % 2) {
      value *= 2;
      if (value > 9) value -= 9;
    }
    total += value;
  });
  return total % 10 === 0;
}

export function newDevice(serial = '', imeis: string[] = []): DeviceRow {
  return {
    key: 'device-' + ++rowCounter, serial: serial.toUpperCase(), imeis, accepted: true,
    grade: '', battery: '', notes: '', history: '', warranty: '', terms: '', photos: '',
  };
}

/**
 * Add one scan to the device list. "SERIAL", "SERIAL,IMEI" and "SERIAL,IMEI,IMEI" start a device;
 * a lone 15-digit number is the next IMEI of the last device (dual-SIM phones carry two).
 * A scan that would start a device beyond `due` is refused: the same array comes back unchanged.
 */
export function applyScan(rows: DeviceRow[], scan: string, due = Number.POSITIVE_INFINITY): DeviceRow[] {
  const parts = scan.split(/[,;\t]/).map((part) => part.trim()).filter(Boolean);
  if (!parts.length) return rows;
  const last = rows[rows.length - 1];
  if (parts.length === 1 && /^[0-9]{15}$/.test(parts[0]) && last && last.imeis.length < 2) {
    return [...rows.slice(0, -1), { ...last, imeis: [...last.imeis, parts[0]] }];
  }
  if (rows.length >= due) return rows;
  const [serial, ...imeis] = parts;
  return [...rows, newDevice(serial, imeis)];
}

/** Whether another scan can still land: a new device fits, or the last device can take a second IMEI. */
export function canScan(rows: DeviceRow[], due: number): boolean {
  const last = rows[rows.length - 1];
  return rows.length < due || (!!last && last.imeis.length < 2);
}

/** Problems a person can fix before sending, keyed by row; an empty object means the rows look valid. */
export function deviceProblems(rows: DeviceRow[], known: string[] = []): Record<string, string[]> {
  const counts = new Map<string, number>();
  const taken = new Set(known.map((value) => value.toUpperCase()));
  for (const row of rows) for (const value of [row.serial.toUpperCase(), ...row.imeis]) if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
  const problems: Record<string, string[]> = {};
  for (const row of rows) {
    const list: string[] = [];
    if (!serialPattern.test(row.serial)) list.push('serial');
    if (row.imeis.length > 2) list.push('too-many-imeis');
    for (const value of row.imeis) if (!luhnValid(value)) list.push('imei:' + value);
    for (const value of [row.serial.toUpperCase(), ...row.imeis]) {
      if (value && (counts.get(value) ?? 0) > 1) list.push('repeated:' + value);
      if (value && taken.has(value)) list.push('known:' + value);
    }
    const battery = row.battery.trim();
    if (battery && !(Number.isInteger(Number(battery)) && Number(battery) >= 0 && Number(battery) <= 100)) list.push('battery');
    if (list.length) problems[row.key] = [...new Set(list)];
  }
  return problems;
}

/** Remaining quantity a purchase line still expects. */
export const remaining = (line: { quantity: number; received: number }) => Math.max(0, line.quantity - line.received);
