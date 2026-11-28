// Dates are stored in UTC and shown in Istanbul time (UTC+3 all year since 2016).

const OFFSET = "+03:00";
const ISTANBUL_MS = 3 * 60 * 60 * 1000;

const dateTime = new Intl.DateTimeFormat("tr-TR", {
  timeZone: "Europe/Istanbul",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const dateOnly = new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", day: "numeric", month: "long", year: "numeric" });
const timeOnly = new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", hour: "2-digit", minute: "2-digit" });

export const formatDateTime = (iso: string | null | undefined) => (iso ? dateTime.format(new Date(iso)) : "—");
export const formatDate = (iso: string | null | undefined) => (iso ? dateOnly.format(new Date(iso)) : "—");
export const formatTime = (date: Date) => timeOnly.format(date);

/** ISO timestamp -> value for <input type="datetime-local"> in Istanbul time. */
export function toLocalInput(iso: string | null): string {
  const date = iso ? new Date(iso) : new Date(Date.now() + 60 * 60 * 1000);
  return new Date(date.getTime() + ISTANBUL_MS).toISOString().slice(0, 16);
}

/** <input type="datetime-local"> value in Istanbul time -> ISO timestamp with offset. */
export function fromLocalInput(value: string): string {
  return `${value}:00${OFFSET}`;
}

export function relative(iso: string): string {
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "az önce";
  if (minutes < 60) return `${minutes} dk önce`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} sa önce`;
  return formatDate(iso);
}
