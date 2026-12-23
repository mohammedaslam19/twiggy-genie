# Genie web app redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the Genie web app (`web/`) a professional light design: a sidebar shell, a food-category row, preview cards with quick-reply pills, a stat card, and restyled Auth, Profile and Orders pages. The behaviour stays the same.

**Architecture:** Hand-written CSS with design tokens in `web/src/index.css`. A sidebar shell in `App.jsx` with four pages (chat, orders, profile, mcp). Pure view logic lives in `web/src/lib/view.js` and is unit-tested with Node's built-in test runner (no new test dependency). Visuals are verified with a production build plus Playwright screenshots.

**Tech Stack:** React 19, Vite 8, plain CSS, `lucide-react` (icons), `node --test` (Node 24).

**Spec:** `docs/superpowers/specs/2026-12-23-ui-redesign-design.md`

## Global Constraints

- Light theme. Accent `#f2541b`, text `#191919`, muted `#767676`, lines `#ebebeb`, soft surface `#fafafa`, accent-soft `#fff1ea`.
- Only new runtime dependency: `lucide-react`. No Tailwind, no UI kit, no build or Dockerfile changes.
- No backend, API, MCP or guardrail changes. Files touched are only `web/` and the docs.
- Not DoorDash: no `#ff3008`, no DoorDash wording or logo. The brand mark is "twiggy**genie**" with the 🧞 emoji.
- Quick pills send ordinary chat text through the existing `send()`. Nothing orders without the user's "yes" turn.
- Chat and every page stay mounted across navigation (the existing fix for "chat reset when switching tabs").
- Mobile (≤ 760 px): the sidebar becomes a bottom tab bar, and the right rail stacks below the chat.
- **Must survive the redesign (brief requirements):** signup/login and profile fields (address, diet, allergens, default budget) [M1];
  streaming replies, visible expandable tool calls, live cart [G1, Genie web app]; SSE order tracker [G3]; "Order my usual"
  suggestion [G2]; Hinglish suggestion and the voice button + read-aloud toggle [bonus]; per-reply stats line (tool calls,
  seconds, tokens); Stop button; conversation list + New chat; MCP token + Claude Desktop/Cursor snippets [M3]; Sign out.

## Review Focus

1. A user with no orders, an empty cart or no allergens should see clean empty states, not `₹0 from 0 orders` noise or "avoid ." (pinned in Task 1's `monthStats` tests and Task 3's empty states).
2. Quick pills must disappear once the order is placed or the user has moved on, so a stale "Yes, place it" can't re-confirm an old preview (Task 1, `awaitingYes`).
3. Cancelled orders must not count in "this month" spend (Task 1 test).
4. A long chat must scroll inside the chat column, with the composer always visible, on desktop and mobile (Task 5 Playwright check).
5. The busy and error messages (e.g. "Genie is busy right now") must stay visible and styled as errors (Task 3).

---

### Task 1: View helpers (pure, tested)

**Files:**
- Create: `web/src/lib/view.js`
- Test: `web/src/lib/view.test.js`
- Modify: `web/package.json` (script `"test": "node --test src/lib/"`)

**Interfaces:**
- Produces:
  - `CATEGORIES: {key, label, emoji, tint, prompt}[]` with six entries: Biryani, Healthy, Spicy, Chinese, Dosa (South Indian), Desserts.
  - `previewFrom(tools) -> {restaurant, items, total, eta_minutes, address, high_value} | null`: data of the LAST `preview_order` with `ok === true`.
  - `awaitingYes(messages) -> boolean`: true only if the LAST assistant message holds an ok preview, has no ok `place_order` after it, and is not streaming.
  - `monthStats(orders, now = new Date()) -> {spent, count}`: orders whose `placed_at` falls in `now`'s calendar month, status ≠ `CANCELLED`.
  - `addressText(address) -> string` (`address.text` or `address.line1`, else `''`).

- [ ] **Step 1: Write the failing tests** in `view.test.js` (`node:test` and `node:assert/strict`):
  - `previewFrom` returns null for `[]` and for a failed preview.
  - `previewFrom` returns the second of two ok previews.
  - `awaitingYes`:
    - true for `[user, assistant{tools:[preview ok]}]`
    - false when the same message also has `place_order ok`
    - false when a later user message exists with no assistant reply yet
    - false while `streaming`
  - `monthStats` with `now=2026-12-23` and orders:
    - `{placed_at:'2026-12-02T10:00:00Z', total:300, status:'DELIVERED'}`
    - `{… '2026-12-20…', total:200, status:'CANCELLED'}`
    - `{… '2026-11-30…', total:500, status:'DELIVERED'}`

    → `{spent:300, count:1}`; `[]` → `{spent:0, count:0}`.
  - `CATEGORIES.length === 6`, each with a non-empty `prompt`.
- [ ] **Step 2:** `cd web && npm test`. Expected: FAIL (module not found).
- [ ] **Step 3:** Implement `view.js` with the signatures above.
- [ ] **Step 4:** `npm test`. Expected: all pass.
- [ ] **Step 5:** Commit `feat(web): view helpers for preview cards, quick replies and monthly stats`.

### Task 2: Design tokens + app shell

**Files:**
- Modify: `web/src/index.css` (full rewrite: tokens, base, shell, sidebar, topbar, cards, pills, buttons, forms, mobile tab bar), `web/src/App.jsx`, `web/package.json` (+ `lucide-react`)

**Interfaces:**
- Produces: `App` page keys `'chat' | 'orders' | 'profile' | 'mcp'`. Shared CSS classes, used by later tasks:
  - layout: `.shell .sidebar .nav-item(.active) .topbar .page .page.hidden .content`
  - pieces: `.card .pill .pill.dark .pill.accent .btn .btn.primary .muted .stat`
- Consumes: the existing `user`, `signOut`.

- [ ] **Step 1:** `npm i lucide-react`.
- [ ] **Step 2:** Build the shell:
  - **Sidebar:** logo; nav items with lucide icons (MessageCircle "Ask Genie", Receipt "Orders", User "Profile", Plug "MCP access"); a footer with diet · city, allergens ("No allergies set" when empty) and a Sign out button.
  - **Top bar:** page title, plus a cart badge (ShoppingBag + item count, shown on chat).
  - **Mounting:** every page stays mounted, hidden with `.page.hidden`.
  - **Pages:** the Profile page's MCP half moves to the `mcp` page. Profile gets a prop `section: 'profile' | 'mcp'` (Task 4 restyles it).
  - **Cart badge:** the count comes from Chat via the `onCart` callback prop: `Chat({user, onCart})` calls `onCart(cart)` whenever the cart changes.
- [ ] **Step 3:** `npm run build && npm run lint`. Expected: no errors. `npm test` passes.
- [ ] **Step 4:** Commit `feat(web): light design tokens and sidebar shell`.

### Task 3: Chat page

**Files:**
- Modify: `web/src/pages/Chat.jsx`, `components/MessageList.jsx`, `components/ToolTrace.jsx`, `components/CartPanel.jsx`, `components/OrderTracker.jsx` (styles only), `components/ConversationList.jsx`
- Create: `web/src/components/PreviewCard.jsx`, `web/src/components/CategoryRow.jsx`

**Interfaces:**
- Consumes: Task 1 helpers; Task 2 classes; `onCart`.
- Produces:
  - `PreviewCard({preview, cart})`: restaurant, item rows (qty × name, line total, plus veg mark and spice from the matching `cart.items` dish_id when present), total, ETA, address, and a "High value: Genie will ask you to confirm again" note when `high_value`.
  - `CategoryRow({onPick})`.

- [ ] **Step 1: Empty state.** Greeting; "I'll stick to {diet}" plus "and avoid {allergens}" only when there are allergens; `CategoryRow` (click → `send(prompt)`); the existing suggestions as pills.
- [ ] **Step 2: Messages.**
  - User bubbles in accent, assistant bubbles in white cards.
  - `ToolTrace` becomes compact rows with lucide Check / X / Loader icons; the `<details>` behaviour is kept.
  - `PreviewCard` renders under the assistant text when `previewFrom(m.tools)`.
  - Errors use the `.error` style with an AlertTriangle icon.
- [ ] **Step 3: Quick replies.** When `awaitingYes(messages) && !busy`, show the pills "Yes, place it" (`send('yes')`) and "Change something" (focuses the input).
- [ ] **Step 4: Right rail.**
  - Stat card from `monthStats(orders)`: "This month ₹{spent} · {count} orders", or "No orders yet this month".
  - Restyled `CartPanel`.
  - `OrderTracker` when `orderId`.
  - A compact "Recent orders" card (last 3; click → track; "See all" → Orders page). The full history lives on the Orders page (Task 4).
- [ ] **Step 5: Conversation list.** It becomes a slim column inside the chat page ("New chat" button plus a list); it is hidden on mobile behind a "Chats" pill.
- [ ] **Step 6:** `npm run build && npm run lint && npm test`. Expected: clean.
- [ ] **Step 7:** Commit `feat(web): redesigned chat with preview cards, categories and quick replies`.

### Task 4: Orders, Profile and MCP pages

**Files:**
- Create: `web/src/pages/Orders.jsx`
- Modify: `components/OrderHistory.jsx`, `pages/Profile.jsx`, `App.jsx`
- Move order state: `orders` and `loadOrders` move from Chat into `App`, passed to both Chat and Orders. The Chat `order` and `cancel_order` events call `onOrdersChanged()`.

**Interfaces:**
- `Orders({orders, onChanged})`: stat cards (this month, all-time orders, active order) plus the history list and the tracker for the selected order.
- `Profile({user, onSaved, section})`: `'profile'` renders the form in a card grid; `'mcp'` renders the token card plus the Claude Desktop and Cursor snippets (snippet text unchanged).

- [ ] **Step 1:** Implement both pages. The status pills reuse the existing status colours.
- [ ] **Step 2:** `npm run build && npm run lint && npm test`. Expected: clean.
- [ ] **Step 3:** Commit `feat(web): orders page and restyled profile/MCP`.

### Task 5: Auth page, responsive pass, verification

**Files:**
- Modify: `web/src/pages/Auth.jsx`, `web/src/index.css`

- [ ] **Step 1:** Auth becomes a split layout: a left hero (accent gradient, the logo, three value lines: "Respects your diet & allergies", "Always shows a preview first", "Works in Claude via MCP") and a right form card. On mobile it is one column with the hero above.
- [ ] **Step 2:** Mobile CSS (≤ 760 px): a bottom tab bar, the right rail below the chat, no horizontal scroll.
- [ ] **Step 3:** `npm run build && npm run lint && npm test`; `../.venv/Scripts/python -m pytest -q`. Expected: all green (`tests/api/test_web.py` serves the new build).
- [ ] **Step 4: Playwright check.**
  - Local uvicorn on :8000 with a fresh `npm run build`.
  - Screenshot login, chat (empty), orders, profile and MCP at 1440×900 and 390×844.
  - Then one chat flow: category "Spicy" → preview card → "Yes, place it" → tracker.
  - Run this only after the live eval has finished (shared Gemini quota).
  - Check Review Focus items 1, 2 and 4 on screen.
- [ ] **Step 5:** Commit `feat(web): redesigned auth and mobile layout`. Push only after listing files and getting the user's approval.
