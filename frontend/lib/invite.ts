// The one-time token travels in the part after "#", which browsers never send to a server.

export function inviteLink(origin: string, token: string): string {
  return `${origin}/invite/#${token}`;
}

/** The token from the address, or null if there is none or it cannot be one. */
export function inviteToken(hash: string): string | null {
  return /^#[A-Za-z0-9_-]{20,100}$/.test(hash) ? hash.slice(1) : null;
}
