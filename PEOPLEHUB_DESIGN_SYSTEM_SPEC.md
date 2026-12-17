# PeopleHub HRMS — UI audit and Figma-ready design spec

**Scope:** shared responsive system for Employee directory, Attendance, Leave, Payroll, Onboarding, Performance, and Reports.  
**Reference screen audited:** Employee directory screenshot and current PeopleHub implementation.  
**Status:** design handoff; implementation decisions below are proposals until product and engineering confirm the open items.

## 1. Employee directory audit

| Severity | Finding in the current screen | Principle / WCAG 2.2 AA | Recommendation |
|---|---|---|---|
| High | Row checkboxes render at 15×15px and have no larger associated hit area. | 2.5.8 Target Size (Minimum) | Keep the visual checkbox compact, but put it in a 44×44px hit target; use 48×48px on touch layouts. |
| High | The current select controls lose or inconsistently render their custom chevron because the field background shorthand can override the arrow background. | Control affordance; 1.4.11 Non-text Contrast | Use a shared select component with a visible line chevron, applied after field background styles. Keep native select behavior and keyboard support. |
| High | The table has sortable headers and row checkboxes, but the row itself is keyboard-focusable without a native link/button role; the mobile CSS hides the table header visually and from assistive technology. | 1.3.1 Info and Relationships; 2.1.1 Keyboard | Keep a semantic table and its header associations. Make the employee name a real profile link/button and preserve column labels in the mobile card view. |
| High | The overflow popover uses menu roles but has no arrow-key, Home/End, or type-ahead behavior. | 2.1.1 Keyboard; ARIA menu pattern | Implement a complete menu interaction, or use a disclosure popover containing normal buttons. Prefer the latter for this short action list. |
| High | Current field borders use Slate 300 (#CBD5E1), which is only 1.48:1 against white. | 1.4.11 Non-text Contrast | Use a control border token at least 3:1 against the field surface; reserve lighter lines for decorative dividers. |
| Medium | The main employee column combines selection, avatar, name, and email; at narrow widths the relationship between secondary values and their column headings becomes less clear. | Scan hierarchy; 1.3.1 | Preserve name/email as the identity stack; show explicit field labels for Employment, Joined, and Status in card layout. |
| Medium | Global focus uses a translucent indigo outline, and some icon-only controls are only 34–36px. | 2.4.7 Focus Visible; 2.4.11 Focus Not Obscured; 2.5.8 Target Size | Use a solid 2px+ focus ring with at least 3:1 contrast. Make touch hit areas 48px without enlarging the visual glyph. |
| Medium | Current page declares light-only color scheme; there is no paired dark theme. | User requirement; 1.4.3 Contrast; 1.4.11 | Add semantic dark aliases and verify every semantic text/surface pair independently. |
| Medium | Some labels and table headers are 10–11px. Contrast can pass, but the type is difficult to scan at normal zoom and more fragile at 200% text resizing. | Readability; 1.4.4 Resize Text | Use 12px minimum for metadata and 12px semibold table headers; body copy 14px minimum. Let content grow and wrap at zoom. |
| Low | Page-level Add employee and Export CSV are both prominent. The primary should be visually singular. | Visual hierarchy | Add employee is primary; Export CSV is secondary. |
| Low | Search, filters, Clear filters, and result count do not share a consistent layout on small screens. | Responsive layout; 1.4.10 Reflow | Keep search full-width; move filters into a labeled filter panel below 768px; keep result count visible when filters are open. |
| Low | The directory has no explicit table caption and the overflow action trigger depends on its accessible name rather than a visible label. | 1.3.1 Info and Relationships | Add a visually hidden caption and keep the trigger’s employee-specific accessible name. |

**Already working well:** the screen has a clear page heading, Add employee and Export CSV utilities, search and filters, sortable columns, selection and bulk actions, a neutral Inactive badge, a red Delete item in the menu, a named delete confirmation, date formatting in DD MMM YYYY, and a responsive card treatment. Keep these strengths while addressing the findings above.

## 2. Important decisions

1. **Recommended table: semantic table on desktop, labeled employee cards on mobile.** This keeps dense comparison efficient at desktop sizes and avoids squeezing six columns on a phone. The source remains real table markup; the mobile presentation must retain accessible headers/labels.
2. **Reserve red for destructive actions and errors.** Inactive is neutral gray; Absent and Rejected use neutral/amber status treatments with text and icon. Red is used for Delete and validation/server errors.
3. **Resolve the spacing conflict:** Tailwind’s 4px scale is the measurement base; common component gaps use 8px increments. Untitled UI supplies anatomy and variants. Material interaction guidance supplies state feedback and touch sizing. Thus desktop controls may look 40px high, while touch targets expand to 48px.
4. **Resolve the table-density conflict:** Untitled UI tables commonly use 64px small and 72px medium rows; this system uses 64px compact and 72px comfortable rows. A selected row’s checkbox and menu actions still receive 48px hit areas on touch.
5. **Do not create an ARIA grid.** This is a data table, not a spreadsheet. Use native table semantics, ordinary Tab navigation, and arrow-key handling only inside menus and composite widgets.

Untitled UI’s table examples support consistent 64/72px rows, sortable states, selection, and responsive table/card compositions. Its filter guidance recommends moving dense mobile filters into a panel instead of squeezing them into a row. [Untitled UI tables](https://www.untitledui.com/components/tables) · [Untitled UI filters](https://www.untitledui.com/components/filters)

## 3. Design tokens

### Color scales

Color scales are raw palette values. Do not choose arbitrary shades for text; use the semantic aliases and verified pairings below.

| Palette | 50 | 100 | 200 | 300 | 400 | 500 | 600 | 700 | 800 | 900 | 950 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Brand / indigo | #EEF2FF | #E0E7FF | #C7D2FE | #A5B4FC | #818CF8 | #6366F1 | #4F46E5 | #4338CA | #3730A3 | #312E81 | #1E1B4B |
| Neutral / slate | #F8FAFC | #F1F5F9 | #E2E8F0 | #CBD5E1 | #94A3B8 | #64748B | #475569 | #334155 | #1E293B | #0F172A | #020617 |
| Success / emerald | #ECFDF5 | #D1FAE5 | #A7F3D0 | #6EE7B7 | #34D399 | #10B981 | #059669 | #047857 | #065F46 | #064E3B | #022C22 |
| Warning / amber | #FFFBEB | #FEF3C7 | #FDE68A | #FCD34D | #FBBF24 | #F59E0B | #D97706 | #B45309 | #92400E | #78350F | #451A03 |
| Error / rose | #FFF1F2 | #FFE4E6 | #FECDD3 | #FDA4AF | #FB7185 | #F43F5E | #E11D48 | #BE123C | #9F1239 | #881337 | #4C0519 |
| Info / sky | #F0F9FF | #E0F2FE | #BAE6FD | #7DD3FC | #38BDF8 | #0EA5E9 | #0284C7 | #0369A1 | #075985 | #0C4A6E | #082F49 |

### Semantic aliases and measured contrast

Ratios below use the WCAG relative-luminance calculation. Every semantic text/background pairing specified for the system is listed here. AA requires 4.5:1 for normal text and 3:1 for large text and non-text component boundaries. Decorative dividers are not interactive boundaries and may use a lighter token.

| Semantic use | Light theme foreground / background | Ratio | Dark theme foreground / background | Ratio |
|---|---|---:|---|---:|
| text-primary | #0F172A / #F8FAFC page | 17.06:1 | #F8FAFC / #111827 surface | 16.96:1 |
| text-primary | #0F172A / #FFFFFF card | 17.85:1 | #F8FAFC / #0B1220 page | 17.89:1 |
| text-secondary | #475569 / #FFFFFF | 7.58:1 | #CBD5E1 / #111827 | 11.95:1 |
| text-muted | #64748B / #FFFFFF | 4.76:1 | #94A3B8 / #111827 | 6.92:1 |
| text-muted | #64748B / #F8FAFC | 4.55:1 | #94A3B8 / #0B1220 | 7.58:1 |
| text-brand / link | #4338CA / #FFFFFF | 7.90:1 | #A5B4FC / #111827 | 8.90:1 |
| text-brand / link | #4338CA / #EEF2FF | 7.07:1 | #A5B4FC / #0B1220 | 9.55:1 |
| Primary button label | #FFFFFF / #4F46E5 | 6.29:1 | #FFFFFF / #4F46E5 | 6.29:1 |
| Success status | #047857 / #ECFDF5 | 5.21:1 | #6EE7B7 / #064E3B | 6.38:1 |
| Warning status | #92400E / #FFFBEB | 6.84:1 | #FCD34D / #451A03 | 10.39:1 |
| Error/destructive | #B42318 / #FFF1F2 | 5.98:1 | #FDA4AF / #4C0519 | 8.27:1 |
| Info status | #075985 / #F0F9FF | 7.09:1 | #7DD3FC / #082F49 | 8.32:1 |
| Inactive status | #334155 / #F1F5F9 | 9.45:1 | #CBD5E1 / #1E293B | 9.85:1 |
| Table header | #475569 / #F8FAFC | 7.24:1 | #CBD5E1 / #111827 | 11.95:1 |
| Control boundary / icon | #64748B / #FFFFFF | 4.76:1 | #94A3B8 / #111827 | 6.92:1 |
| Control boundary / icon | #64748B / #F8FAFC | 4.55:1 | #94A3B8 / #0B1220 | 7.58:1 |
| Focus ring | #4F46E5 / #FFFFFF | 6.29:1 | #818CF8 / #111827 | 5.95:1 |

**Semantic token mapping:**

| Token | Light | Dark |
|---|---|---|
| surface-page | slate-50 | #0B1220 |
| surface-raised | white | #111827 |
| surface-sunken | slate-100 | #020617 |
| text-primary | slate-900 | slate-50 |
| text-secondary | slate-600 | slate-300 |
| text-muted | slate-500 | slate-400 |
| text-brand | indigo-700 | indigo-300 |
| border-subtle | slate-200, decorative only | #334155, decorative only |
| border-control | slate-500 | slate-400 |
| focus-ring | indigo-600 | indigo-400 |
| status-success | emerald-700 on emerald-50 | emerald-300 on emerald-900 |
| status-warning | amber-800 on amber-50 | amber-300 on amber-950 |
| status-error | rose-800 on rose-50 | rose-300 on rose-950 |
| status-info | sky-800 on sky-50 | sky-300 on sky-950 |
| status-neutral | slate-700 on slate-100 | slate-300 on slate-800 |

### Type, spacing, shape, shadow, elevation

| Token family | Spec |
|---|---|
| Font | Inter when available; system sans-serif fallback. Do not require a remote font to render the page. |
| Display | 30/36px, 700; page title 28/34px, 700. |
| Heading | H2 20/28px, 650; H3 16/24px, 650. Keep headings semantic and sequential. |
| Body | 14/20px regular; form labels 14/20px semibold; table name 14/20px semibold. |
| Secondary | 13/18px regular; dates use tabular numerals. Avoid below 12px for meaningful text. |
| Micro label | 12/16px semibold; uppercase only for short table headers, 0.04em tracking. |
| Spacing base | 4px. Tokens: 1=4, 2=8, 3=12, 4=16, 5=20, 6=24, 8=32, 10=40, 12=48, 16=64px. Prefer 8px increments for component gaps. |
| Radius | xs=4px; sm=8px; md=12px; lg=16px; pill=999px. Use md for fields and cards, sm for menus, pill only for status. |
| Shadow | none for inputs; sm=0 1px 2px / 5%; md=0 8px 24px / 12%; lg=0 16px 40px / 18%. Do not use shadow as the only boundary cue. |
| Z-index | content 0; sticky table header 10; top bar 20; sidebar 30; popover 40; backdrop 50; dialog 60; toast 70. |

## 4. Component specifications

Shared state baseline: hover adds a subtle surface tint; focus-visible uses a solid 2px ring plus 2px offset; pressed uses a darker state layer; disabled is visibly unavailable and not conveyed by color alone; loading keeps the control width stable and exposes busy state; errors pair red, an icon, and explanatory text. Selected states use a visible check/selection and surface tint. Disabled controls are exempt from text contrast under WCAG 1.4.3, but keep their labels legible whenever practical.

| Component | Anatomy, variants, sizes | States | Keyboard and semantics |
|---|---|---|---|
| Buttons | Label; optional leading/trailing icon. Variants: primary (one per view), secondary, tertiary/quiet, destructive. Sizes: sm 36px, md 40px, lg 48px; touch hitbox ≥48px. | Default, hover, focus, pressed, disabled, loading; selected only for toggle buttons. Error state belongs to the form, not the button. | Native button. Enter/Space activate. Icon-only button needs a visible tooltip on hover and an accessible name. Loading uses aria-busy=true and prevents repeat submission. |
| Inputs | Visible label, control, optional leading/trailing icon, helper, inline error icon/message. Sizes 40/44/48px. Text, email, search, number, phone. | Default, hover, focus, filled, disabled, read-only, error, success, loading where async validation applies. | Native input. Tab follows reading order. Escape clears only when explicitly labeled as a clear button. Link errors with aria-describedby and set aria-invalid=true. |
| Selects | Visible label, native select, custom line chevron, optional helper/error. Sizes 40/44/48px; options retain native semantics. | Default, hover, focus, open, selected value, disabled, error. Loading shows an unavailable state and status text. | Keep native select; do not replace with an ARIA listbox unless search/multi-select is required. Arrow keys move options; Home/End and type-to-select follow browser behavior; Enter/Space opens/selects. Chevron is decorative and aria-hidden. |
| Data table | Caption; toolbar; table head with scope=col; select column; sortable columns; body; row actions; pagination. Compact 64px, comfortable 72px rows; 44/48px checkbox hit area. | Default, hover, focus, selected, sorted ascending/descending, loading skeleton, empty, filtered-empty, error. Disabled actions remain discoverable with explanation. | Real table markup, not role=grid. Caption can be visually hidden. aria-sort goes on the sorted th. Checkbox label names employee. Tab traverses controls; Enter activates links/buttons; Space toggles checkbox. Only the overflow menu uses arrow-key navigation. |
| Status badge | Dot or icon + text label; never color alone. Active green; Inactive neutral; Pending amber; Remote/info blue; Absent amber; Rejected neutral. | Default and selected filter state; no hover unless interactive. Error status uses red only for actual error/failure. | Non-interactive text span. If filterable, use a button with aria-pressed and ≥44px hit area. |
| Tabs / segmented filters | Tab list only when switching associated panels; otherwise use a group of filter buttons. Active indicator plus text. | Default, hover, focus, selected, disabled, loading panel. | Tabs: role=tablist/tab/tabpanel, one tab stop, Left/Right and Home/End. Filter buttons: native buttons with aria-pressed; ordinary Tab navigation. |
| Modal/dialog | Backdrop; dialog surface; title; description; scrollable body; footer actions. Width 560px standard, 760px wide; mobile full width with safe margins. | Open, focus, loading, form error, destructive confirmation. | role=dialog, aria-modal=true, aria-labelledby and optional aria-describedby. On open move focus inside; Tab stays inside; Escape closes unless an unsaved-data guard is active; restore focus to trigger. No background keyboard or pointer interaction. |
| Overflow menu | Trigger; popover; normal action buttons, separators, destructive item last. Place View details, Edit details, status action, divider, Delete. | Closed/open, focus, disabled items, destructive hover. | Preferred: disclosure popover with buttons and normal Tab sequence. If role=menu is retained: implement Up/Down, Home/End, Escape, type-ahead, focus return, aria-haspopup and aria-expanded. |
| Toast | Icon + short title/message + optional Undo action; success/info/error. | Enter/exit, persistent error, undo countdown; no rapid flashing. | role=status aria-live=polite for routine updates; role=alert only for urgent errors. Undo is a named button. Auto-dismiss after 5–8s only if user can dismiss and the content is not essential. |
| Empty state | Simple icon/illustration; specific title; short explanation; one primary next step; optional Clear filters. | No data, no filter results, no permission, offline/error. | Heading in page hierarchy; actions are ordinary buttons/links. Filtered-empty state includes Clear filters. |
| Pagination | Result range; rows-per-page select; Previous, current page, Next; optional page number list. | Default, current page, disabled boundary, loading. | Wrap in nav aria-label=Employee directory pagination. Current page uses aria-current=page. Buttons ≥44px touch targets. Changing page returns focus to table heading or keeps focus on paging control and announces range. |
| Date picker | Visible label; native date input; optional calendar affordance; inline validation. Table display is DD MMM YYYY. | Empty, selected, min/max invalid, disabled, error, loading only if calendar data is fetched. | Prefer native input type=date for reliable keyboard access. Label is visible. Do not rely on placeholder for format. Provide min/max and a readable error. |
| File upload / avatar | Circular avatar; pencil overlay; hidden native file input; Remove tertiary button; format/size help; preview/error. | Empty initials, existing photo, selected preview, reading/loading, invalid type/size, removed, disabled. | Pencil button triggers associated input; native file input accepts PNG/JPG/WEBP/GIF up to 1MB. Announce preview/error; remove button has clear name. Do not require drag-and-drop. |

## 5. Employee table layout options

| Option | Layout | Benefits | Trade-offs |
|---|---|---|---|
| A — Recommended | Checkbox + Employee identity + Role/Department + Employment + Joined + Status + one overflow menu. Row name opens details; menu has View details, Edit details, Deactivate/Activate, Delete. | Calm table, aligns with user expectations, destructive action is not repeated in each row. Bulk actions are available when selected. | Requires a clear row-link affordance and complete keyboard menu behavior. |
| B — Frequent status work | Same table; status column includes an explicit switch with Active/Inactive label; overflow contains Edit and Delete. | Fast for daily activation changes. | Accidental toggling risk; must confirm or offer Undo and preserve a textual label. |
| C — Narrow/tablet first | Desktop table; below 768px, employee cards with name/avatar/status at top and labeled role, department, employment, and joined data. | Avoids horizontal page scroll and supports mobile scanning. | Card height grows; bulk selection must remain in each card and header select-all becomes a separate action. |

**Recommended row order:** Employee, Job title / Department, Employment, Date joined, Status, Actions. Name is primary (14px/600); title is 14px/500; email and department 13px/400 muted. Use 64px compact or 72px comfortable. Header is 12px/600 with 0.04em tracking. Date is DD MMM YYYY with tabular numerals.

**Selection and actions:** checkbox in first column; header checkbox selects current page only and shows indeterminate state. On selection replace the filter toolbar’s action area with “N selected”, Deactivate/Activate as applicable, Export, Delete, Clear selection. Delete stays last, red, and opens a confirmation naming the employees. Prefer soft-delete/tombstone so Undo can restore within 5 seconds; if backend cannot restore, do not promise Undo.

**Sticky and responsive behavior:** at 1024–1279px, sticky Employee column with a 1px edge shadow and labeled scroll region; keep horizontal scrolling inside the table only. At ≤768px use cards and keep all six fields labeled. At 320px allow vertical page scrolling only; long email/title text wraps or ellipsizes with an accessible full value. Do not use hover-only actions on touch.

## 6. Page layout and responsive shell

### Figma frames

| Frame | Width | Structure |
|---|---:|---|
| Desktop | 1440px | 256px sidebar; 64px top bar; 12-column content grid; 24px gutters; content max-width 1440px. |
| Laptop | 1024px | Sidebar can collapse to icons or drawer; keep page heading actions visible; filters wrap before they compress below 160px. |
| Tablet | 768px | Drawer navigation; two-column filter panel; table changes to cards at 768px. |
| Mobile | 375px and 360px | Single column, top app bar, filter drawer, card rows; 48px touch targets. |
| Minimum reflow check | 320px | No horizontal page scroll; only explicit data-table scroll region may scroll horizontally. |

**App shell:** left navigation groups Workspace and Preferences; active module has text and icon, not color alone. Top bar has breadcrumb/current page, global search, notifications, and profile menu. On mobile, sidebar becomes a modal drawer with a named close button and focus return. Main uses a 12-column grid desktop, 8 tablet, 4 mobile.

**Page header:** eyebrow/module label; one H1; short purpose sentence; right-side primary action; secondary utilities after it. Use one primary CTA per view. Examples: Employees → Add employee (primary), Export CSV (secondary); Attendance → Add attendance (primary), Export CSV (secondary); Leave → Create request for employee view, Review queue action for HR view.

**Filter bar:** search occupies flexible space at desktop; 1–3 primary selects; Clear filters appears only when an active filter exists or remains visibly secondary. Show applied filter chips and result count. At mobile show Search + “Filters (N)” button; drawer contains filters, Clear all, result count, and Apply. Use immediate search; batch-apply multi-field filters on mobile.

## 7. Key flows and edge states

| Flow/state | Required treatment |
|---|---|
| Loading | Skeleton rows/cards matching final geometry; aria-busy on region; announce “Loading employees”; reduce motion under prefers-reduced-motion. Avoid animated shimmer when reduced motion is enabled. |
| No records | “No employees yet” plus Add employee. Keep the table header out of the empty visual if it adds no value. |
| No filter results | “No employees match these filters” plus Clear filters. Preserve entered search so users can edit it. |
| Server error | Inline error near affected content with Retry. Do not discard filters, form values, or current table page. |
| Offline | Persistent connection banner with retry; read-only cached data only if a freshness timestamp is shown. Do not imply a save succeeded before the server confirms. |
| No permission | Explain which role is required; hide or disable the action consistently. Never reveal sensitive payroll or performance data in a toast or empty state. |
| Long values | Wrap at word boundaries in detail views; ellipsize in dense cells and expose full value in title/accessible text. Never clip focus rings or menu popovers. |
| Bulk actions | Selection count updates; select-all is scoped and announced; confirm Delete with employee names/count; show result toast and Undo only when rollback is supported. |
| Delete | Soft-delete record, preserve an audit entry, show “Deleted N employees — Undo” for 5 seconds; restore exact related data on Undo. If irreversible deletion is required, state that in the confirmation and omit Undo. |
| Form validation | Validate on submit and after correction; field border + error icon + plain-language message; connect message with aria-describedby; move focus to first invalid field. |
| Photo upload | Keep current photo until the chosen image is fully read and validated. Reject unsupported types and files >1MB; preview before saving; removing changes only the draft until Save. |
| Date and leave edge | Show timezone/calendar policy where relevant; use DD MMM YYYY in display; explain rejected or overlapping ranges inline; never signal state with red alone. |

## 8. Accessibility checklist for engineering and QA

### Every page

- [ ] Landmarks are header, nav, main, and footer where needed; exactly one H1; headings are sequential.
- [ ] All controls have visible labels or explicit accessible names; placeholders are not labels.
- [ ] Normal text contrast ≥4.5:1; large text ≥3:1; control boundaries, icons, focus indicators ≥3:1 against adjacent surfaces.
- [ ] Status meaning includes text and icon/dot, not just color. Inactive is neutral; red is reserved for errors/destructive actions.
- [ ] Every interactive element has visible keyboard focus; focus is not hidden by sticky headers, popovers, or dialogs.
- [ ] Keyboard-only test: logical Tab order, Enter/Space activation, Escape dismissal, no trap outside a modal; modal focus is contained and returned on close.
- [ ] Pointer targets meet 24×24px minimum or spacing exception; touch targets are at least 48×48px where practical.
- [ ] 200% zoom and 320px viewport reflow have no page-level horizontal overflow; tables may scroll only inside a labeled region.
- [ ] prefers-reduced-motion disables nonessential movement; no flashing content.
- [ ] Light/dark semantic pairs are individually contrast checked; dark mode is not a simple inversion.

### Employee directory

- [ ] Table has caption, scoped column headers, correct sort announcement, and selection labels naming employees.
- [ ] Sorted header uses aria-sort on its th; sort direction is visible and not color-only.
- [ ] Header checkbox indeterminate state is exposed; its scope (“this page”) is stated.
- [ ] Row link is a native link/button; nested Edit/menu/checkbox actions do not trigger row navigation.
- [ ] Overflow menu either has full menu keyboard behavior or is a disclosure containing normal buttons.
- [ ] Bulk bar announces selection changes; hidden/inapplicable bulk actions are removed from tab order.
- [ ] Mobile cards expose labels for department, employment, date joined, and status to sighted users and screen readers.
- [ ] Sticky first column does not cover focused elements or the menu popover.
- [ ] Filtered-empty, no-data, loading, offline, error, and no-permission states are all distinct and actionable.

### Attendance, Leave, Payroll, Onboarding, Performance, Reports

- [ ] Date range and status filters have labels, keyboard operation, and visible applied values.
- [ ] Attendance Present/Remote/Absent/Not recorded use text and icon; biometric/device source and corrections are auditable.
- [ ] Leave Pending/Approved/Rejected use text and icon; approval/rejection confirmation is clear and decision history is available.
- [ ] Payroll amounts, bank/tax identifiers, performance notes, and onboarding documents have role-based access and no sensitive data in notifications.
- [ ] Reports charts include a textual summary/table alternative; color is not the only series distinction.
- [ ] File/document upload has an ordinary Browse button alternative to drag-and-drop and clear type/size errors.

## 9. Figma and code handoff

**Figma component naming:**

- Button / Primary / sm|md|lg / default|hover|focus|disabled|loading
- Field / Text|Select|Date / sm|md|lg / default|focus|error|disabled
- Badge / Active|Inactive|Pending|Absent|Approved|Rejected|Info
- Table / Employee / Header|Row|Selected|Empty|Loading
- Menu / EmployeeActions / Closed|Open
- Dialog / EmployeeDelete / Default|Loading|Error
- Pagination / Default|FirstPage|LastPage
- Avatar / Employee / Empty|Photo

**Tailwind mapping:** spacing 1=4px, 2=8px, 3=12px, 4=16px, 6=24px, 8=32px, 10=40px, 12=48px. Semantic colors should be CSS variables and mapped to utilities such as text-primary, text-secondary, border-control, bg-surface-raised, ring-focus, bg-status-success-soft, text-status-success. Use variants such as sm/md/lg, destructive, loading, selected, and invalid rather than one-off overrides.

**Engineering notes:** retain native HTML table/select/button/input elements. Put aria-sort on the header cell, error IDs in aria-describedby, and page state in aria-current. Use `:focus-visible` with a solid token. Avoid `display:none` for labels needed by assistive technology. Add the table caption and use mobile labels. Maintain employee photos and selected rows through page changes. Keep all icons decorative unless they convey unique state; if decorative, aria-hidden=true.

**Design/dev clarification before Payroll and Performance release:** confirm permission matrix, salary/currency/timezone formats, audit retention, export scope, and whether data is live or imported. These are assumptions, not implied product behavior.

## 10. Assumptions

- English-only UI for this delivery; date display is DD MMM YYYY. Date-input presentation remains browser/OS-native.
- Employee directory records include name, work email, job title, department, employment type, join date, status, and optional photo.
- “Inactive” means an employee profile remains visible but access is disabled; it is not an error.
- App scope is desktop-first responsive web with 320px minimum reflow and touch support from 360px.
- Existing local SQLite/demo backend is not a production HR system; no payroll provider, attendance hardware, email service, or identity provider is assumed.
- Dark mode is included in the design token plan but may require backend-neutral front-end work and product approval before release.

## 11. Prioritized build order

1. Fix dropdown arrow visibility and shared control boundaries; verify 3:1 non-text contrast.
2. Add semantic table caption, mobile field labels, correct row-link semantics, and complete menu keyboard behavior.
3. Expand checkbox and icon-action hit areas to 44px visual/touch boxes (48px on touch); replace translucent focus with solid 2px ring.
4. Standardize tokens and status aliases across every module; verify the contrast matrix in light and dark.
5. Complete loading, empty, filtered-empty, error, offline, no-permission, and long-text states.
6. Add soft-delete + Undo if persistence supports restoration; otherwise retain explicit irreversible confirmation.
7. Validate 200% zoom, 320px reflow, keyboard-only operation, screen-reader announcements, and prefers-reduced-motion in QA.

## References

- [WCAG 2.2 Recommendation](https://www.w3.org/TR/WCAG22/)
- [WCAG 2.2 contrast minimum](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)
- [WCAG 2.2 target size minimum](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum)
- [WCAG 2.2 reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)
- [WCAG 2.2 focus appearance](https://www.w3.org/WAI/WCAG22/Understanding/focus-appearance)
- [Untitled UI table components](https://www.untitledui.com/components/tables)
- [Untitled UI filter components](https://www.untitledui.com/components/filters)
- [Tailwind CSS responsive design](https://tailwindcss.com/docs/responsive-design)
- [Material Design 3 foundations](https://m3.material.io/foundations/)
- [Material Design 3 adaptive layout examples](https://m3.material.io/foundations/layout/canonical-examples/overview)
