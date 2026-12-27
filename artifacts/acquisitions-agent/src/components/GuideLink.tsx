export function GuideLink() {
  return (
    <a
      href={`${import.meta.env.BASE_URL}user-guide.html`}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-block text-sm underline underline-offset-4"
      aria-label="User guide (opens in a new tab)"
    >
      User guide
    </a>
  );
}
