export const apiUrl = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export const apiOrigin = new URL(apiUrl).origin;
