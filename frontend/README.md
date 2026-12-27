# Pukar Labs frontend

Vite + React + TypeScript chat UI.

```bash
npm install
npm run dev     # http://localhost:5173 (proxies /api to http://localhost:8000)
npm run build
npm run lint
```

## Design system

The UI uses CSS-based, shadcn/ui-compatible semantic tokens in `src/index.css`
and shared controls from `src/components/ui.tsx`, without adding Tailwind or
replacing the existing React/Vite stack. Midnight Indigo is the default dark
theme; Settings offers Dark, Light, and System. The choice is stored as
`cloned-chat-theme` in `localStorage`, and a small bootstrap in `index.html`
applies it before the app loads. Missing or invalid preferences fall back to dark.
Settings is at the bottom of the conversation sidebar; its About section shows
the frontend and backend versions and build commits.

The public `/privacy` page is linked from the sidebar and renders without initializing
the chat or calling its API. Nginx serves the SPA for direct navigation. Any
upstream access service must allow unauthenticated access to `/privacy` and the
frontend assets while continuing to protect the chat and API.

The dark semantic palette is `--background: #101116`, `--sidebar: #17181F`,
`--surface: #1E2029`, `--surface-elevated: #252732`,
`--surface-hover: #303347`, `--border: #2D303B`, `--foreground: #F4F4F5`,
`--muted-foreground: #9CA3AF`, `--primary: #818CF8`,
`--primary-foreground: #101116`, `--success: #4ADE80`,
`--warning: #FBBF24`, and `--error: #F87171`. Light mode overrides these same
semantic tokens. Geist Variable and Geist Mono Variable provide interface and
code typography; Lucide React supplies icons.

The stylesheet also centralizes type scale, spacing, border radii, focus ring,
shadows, and motion values. UI primitives cover buttons, icon buttons, inputs,
textareas, dropdowns, tooltips, popovers, and native modal dialogs. Native
controls retain keyboard semantics and focus states; reduced-motion preferences
disable decorative animation and smooth scrolling.

The composer follows the welcome message on an empty conversation and docks
below messages once a chat starts. Its Tools, Model, and Embedding model
selectors affect the next message; changes made while a response is streaming
do not alter that request. Embedding choices and their metadata come from
`GET /api/models`, with user preferences stored in `localStorage`. The selector
shows backend-reported availability and retrieval capability; it never infers
that retrieval is active. The Disabled option is shown when the backend exposes
embedding metadata and sends `embedding_model: "none"`. Enter sends, Shift+Enter
inserts a newline, and speech transcription appends to the current draft.

Assistant responses render Markdown, including code blocks, lists and tables, while streaming
and in saved conversations. Raw HTML is not executed, and Markdown images show their alt text
instead of loading external content. User messages remain plain text.

## Conversation sidebar

Signed-in conversation history is separated by account; guest history is shared by guests.
Pinned conversations appear first;
the remaining history is sorted by last update and grouped into local-calendar
Today, Yesterday, Previous 7 days, Previous 30 days, and Older sections.
Pinning does not change a conversation's update timestamp. Row action popovers
provide pin/unpin, rename, and confirmed deletion; Settings stays below history.
On screens up to 600px wide, history opens in a modal drawer.

Search conversations with the sidebar button or Ctrl+K / Cmd+K. Search filters
titles case-insensitively across the complete, currently unpaginated
`GET /api/conversations` response, including pinned and older records; it does not
search message content or use semantic retrieval. Existing handled shortcuts,
IME composition, and other open dialogs take precedence.

Run `npm test`, `npm run lint`, and `npm run build` for automated checks.
For desktop and mobile interaction checks, start `npm run dev`, then open
`/tests/sidebar.browser.html` at each viewport size. The fixture exercises real
sidebar components with in-memory callbacks and reports success in the console
and `document.documentElement.dataset.tests`; it makes no backend requests.
Open `/tests/chat-identity.browser.html` to check history loading and stale
responses across account changes; it uses mocked history requests.
