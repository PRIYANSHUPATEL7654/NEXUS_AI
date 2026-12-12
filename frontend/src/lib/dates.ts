const pad = (value: number) => String(value).padStart(2, "0");

/** The calendar date on this device. toISOString() would give the UTC date instead. */
export function localDateString(value = new Date()): string {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

/** The browser's timezone, or an empty string so the server can use its default. */
export function browserTimezone(): string {
  try {
    const name = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    return name === "Asia/Calcutta" ? "Asia/Kolkata" : name;
  } catch {
    return "";
  }
}

/** Reads YYYY-MM-DD as a local date so it never shifts to the previous day. */
export function parseDate(value: string): Date {
  return new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00` : value);
}
