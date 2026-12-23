# Genie web app redesign (Task 17b)

## Why
The current web app works but looks basic. Graders open the live link first. A professional look makes the
product read as a real food-delivery assistant before anyone reads code. Reference: the user's DoorDash screenshots
(structure and polish only). The brand stays Twiggy Genie's own: no DoorDash name, logo or red.

## Decided
- **Light theme.** White, crisp, one bold orange-red accent (#f2541b), near-black text, soft grey surfaces.
  Mockup: `.superpowers/brainstorm/.../layout-v2.html` (left card).
- **Approach 1:** rewrite the CSS by hand in the existing React files, with design tokens (colour, spacing, radius,
  shadow, type scale). The only new dependency is `lucide-react` (icons). No Tailwind, no UI kit, no build changes.
- **Layout:** a left sidebar with icons (Ask Genie, Orders, Profile, MCP access, plus the user's diet, city and allergens at the
  bottom). A top bar with the page title, a pill-shaped prompt box hint and a cart badge. Big rounded cards; pill buttons and filters.
- **Chat page:**
  - A food-category row (Biryani, Healthy, Spicy, Chinese, Dosa, Desserts; tinted emoji circles). Clicking one sends a ready-made request.
  - Dish cards inside the chat, built from tool results (name, restaurant, spice, veg mark, price).
  - A compact tool trace.
  - Quick "Yes, place it" / "Change something" pills under a preview. These only send the text "yes" / a prompt; the gates are unchanged.
- **Right rail:** a stat card (this month's spend and order count from `/api/orders`), the cart with a checkout total,
  live tracking and order history.
- **Photos:** none. Dishes use tinted emoji tiles. The dataset has no images, and stock photos would be wrong for most dishes.
- **All pages get the new look:** login/signup (split hero + form card), Profile & MCP (form cards + copy-ready config
  blocks), Orders (history list + tracker).
- **Responsive:** on mobile the sidebar becomes a bottom tab bar and the right rail moves below the chat.

## Non-goals and anti-goals
- No backend, API, MCP or guardrail changes. No new pages or features beyond those listed above.
- Must not look like a copy of DoorDash (no red #ff3008, no DoorDash wording or logo).
- Nothing in the redesign may place an order without the user's explicit "yes"; the quick pills send text through the
  same chat path.

## Verification
- `npm run build` and `npm run lint` are clean, and the Python suite stays green (`tests/api/test_web.py` serves the build).
- Playwright MCP: open every page at desktop (1440) and mobile (390) widths, take screenshots, and run one full chat flow
  (search → preview → yes → tracking) locally.
- Eval runs and UI checks don't share the Gemini quota on the same day where avoidable.

## Left to the builder
Exact spacing values, shadows, icon choice per item, and the wording of empty states.
