// Mode is fixed for the lifetime of this document. A plain link switches the
// whole app, so even late callbacks, other tabs and cached queries stay scoped.
export const appBase = import.meta.env.BASE_URL.replace(/\/$/, "");
export const demoBase = `${appBase}/demo`;
export const inDemo = window.location.pathname === demoBase || window.location.pathname.startsWith(`${demoBase}/`);
export const apiBase = inDemo ? `${appBase}/api/demo` : appBase;
export const modeHref = inDemo ? `${appBase}/` : `${demoBase}/pipeline`;
