// Test-only stand-in for @clerk/express, swapped in by run.mjs. Never part of the app build.
export const accounts = (globalThis.__testAccounts ??= new Map());
export const clerkMiddleware = () => (_req, _res, next) => next();
export const getAuth = (req) => ({ userId: req.headers["x-test-user"] ?? null });
export const clerkClient = {
  users: {
    getUser: async (id) => {
      await globalThis.identityProbe?.(id);
      const a = accounts.get(id);
      return { primaryEmailAddress: a && { emailAddress: a.email, verification: { status: a.verified ? "verified" : "unverified" } } };
    },
  },
};
