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
