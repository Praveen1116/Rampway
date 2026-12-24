const LABEL_MAP: Record<string, string> = {
  hr: "HR",
  it: "IT",
  hrms: "HRMS",
  lms: "LMS",
  github: "GitHub",
  pii: "PII",
  posh: "POSH",
  dsar: "DSAR",
  mcp: "MCP",
  api: "API",
  sla: "SLA",
  system: "System",
  manager: "Manager",
  joiner: "Joiner",
  notion: "Notion",
  email: "Email",
  calendar: "Calendar",
};

/**
 * Format backend ISO timestamps in Asia/Kolkata (IST, 12-hour format).
 * Appends `Z` when a naive UTC timestamp has no timezone suffix.
 */
export function formatIST(iso: string): string {
  const trimmed = iso.trim();
  const hasTz = /(?:Z|[+-]\d{2}:\d{2})$/i.test(trimmed);
  const normalized = hasTz ? trimmed : `${trimmed.replace(" ", "T")}Z`;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

/**
 * Return today's date in Asia/Kolkata (IST) formatted as YYYY-MM-DD.
 */
export function getTodayIST(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

/**
 * Properly capitalize known acronyms, roles, and connector identifiers.
 */
export function formatLabel(value: string): string {
  if (!value) return value;
  const key = value.trim().toLowerCase();
  return LABEL_MAP[key] ?? value;
}

