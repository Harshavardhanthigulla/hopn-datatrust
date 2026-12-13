type ValidationItem = { loc?: (string | number)[]; msg?: string };

/** Turn an API error body into one readable message, including FastAPI's list of validation errors. */
export function errorMessage(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length) {
    const lines = (detail as ValidationItem[]).slice(0, 3).map(item => {
      const where = (item.loc || []).filter(part => part !== "body").join(" › ");
      const what = (item.msg || "is not valid").replace(/^Value error, /, "");
      return where ? `${where}: ${what}` : what;
    });
    const more = detail.length > 3 ? ` (and ${detail.length - 3} more)` : "";
    return lines.join("; ") + more;
  }
  return fallback;
}
