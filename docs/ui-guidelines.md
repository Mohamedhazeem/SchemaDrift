# UI guidelines (web)

Scope: `apps/web`. Stack: Next.js 16 (App Router), React 19, Tailwind CSS v4,
shadcn/ui (new-york), lucide-react, IBM Plex Sans/Mono via `next/font`.

## Identity

Dark "ops console": `--background #0b0e14`, panels `#12161f`, borders `#1f2633`,
text `#e8ecf4`, muted `#8a94a6`, accent `#f5b04c` (hover `#ffc766`). Success
`#34d399`, danger `#f87171`. All colors come from CSS variables in
`app/globals.css` (`@theme`) — never hard-code hex in components; use the semantic
utilities (`bg-card`, `text-muted-foreground`, `border-border`, `text-primary` …).

## Typography

- UI copy: IBM Plex Sans. Data, IDs, SQL, hashes, eyebrow labels: IBM Plex Mono.
- Tabular numerals for numeric columns (`font-tnum` / `font-variant-numeric`).
- Headings use `text-wrap: balance`; body copy `text-wrap: pretty` where it fits.
- Type scale is deliberately small: `text-[11px]` (mono labels) → `text-2xl`
  (page titles). No huge marketing sizes inside the app shell.

## Layout primitives

- App shell = persistent sidebar (240px, off-canvas `<lg`) + top bar with API health
  indicator. Content is centered with `max-w-5xl` and `px-4 sm:px-6 lg:px-8`.
- Cards (`bg-card`, `border-border`, `rounded-xl`) group one concern each; avoid
  nesting cards more than one level deep.
- Exactly one `<h1>` per page, sentence case.

## Interaction states

Every interactive surface must define all four: default, hover, focus-visible,
disabled. Focus ring = 2px `--ring` (amber) with 2px offset — never `outline: none`
without replacement. Loading uses skeletons that match the final geometry (no CLS).
Empty states explain why and offer one primary action. Errors are inline, specific,
and include a recovery action; unexpected failures render `app/(shell)/error.tsx`.

## Destructive & high-impact actions

Not currently present in the UI (no delete/approve/deploy). When they arrive: confirm
via `AlertDialog`, require the object name to be typed for irreversible actions, and
never trigger on a single click without undo or confirmation.

## Data & formatting

- Dates render via `Intl.DateTimeFormat` in the user's locale; raw ISO in `title`.
- UUIDs render truncated (`first…last` is *not* used; show full ID in a mono,
  truncated container with the full value in `title`).
- Money/tokens/hashes: always mono + `truncate`/`break-all`, never wrapping mid-token
  into adjacent columns.
- Lists > ~12 rows: `content-visibility: auto` on rows or virtualize.

## Accessibility

- Skip link is the first focusable element; landmarks (`<main id="main">`, `nav`) set.
- Icon-only buttons carry `aria-label`; decorative icons get `aria-hidden`.
- Async status regions use `aria-live="polite"`; errors use `role="alert"`.
- Tables use real `<table>` semantics with `scope="col"`.
- Contrast: body text ≥ 4.5:1 on its surface; amber on `#0b0e14` passes; verify any
  new pairing before merging.
- Honor `prefers-reduced-motion`: global kill-switch for animations/transitions is in
  `globals.css`; never gate functionality on animation.
- Touch targets ≥ 44px; spacing between adjacent targets ≥ 8px.
- Dark native controls: set `color-scheme: dark` (done on `:root`) so scrollbars/selects
  render dark on Windows/Linux.

## Motion

One orchestrated reveal per page load (`animate-reveal`, ≤ 400 ms, 80 ms stagger,
transform+opacity only). No infinite loops, no parallax, nothing that delays input.
Progress indicators animate `opacity`/`transform` only.

## URL & state

- Pagination/filter/tab state lives in the query string (`?offset=`, later
  `?severity=`, `?tab=`) — shareable and restorable.
- Data mutations invalidate via re-fetch; no client-side cache libraries.

## Security in the UI layer

- No secrets in client bundles — the only public value is `NEXT_PUBLIC_SITE_URL`.
- All API calls go through `/api/*` route handlers; the browser never holds upstream
  tokens or `x-tenant-id`. Tenant context derives from the session server-side.
- Rendering untrusted SQL/finding text: React escaping only; never `dangerouslySetInnerHTML`.

## Do / don't (quick list)

- **Do** reuse `EmptyState`, `ErrorState`, `StatusBadge`, `SeverityBadge`, `Skeleton`.
- **Do** colocate feature components in `features/<feature>/`.
- **Don't** add one-off gray/hex values; extend `@theme` instead.
- **Don't** ship placeholder copy like "Lorem ipsum" or "TODO"; empty states carry real text.
- **Don't** introduce a new dependency for something the stack already does
  (components: shadcn/Radix; forms: native + `useState`; fetching: `fetch`).
