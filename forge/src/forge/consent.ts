/** Forge shows its "Allow access" prompt only if this error leaves the function, so it is never caught. */
export const needsConsent = (error: unknown): boolean =>
  (error as { name?: unknown } | null)?.name === 'NEEDS_AUTHENTICATION_ERR';
