# BOM Screen Polish Implementation Plan

> **For agentic workers:** Execute this plan inline; steps use checkbox syntax.

**Goal:** Make the BOM page easier to scan and more polished on desktop and mobile while preserving all workflows and business behavior.

**Architecture:** Keep the existing Jinja template, shared neutral design system, CSS, and POST/JavaScript behavior. Improve page hierarchy and form density with small semantic markup changes and focused BOM styles.

**Tech Stack:** FastAPI-rendered Jinja, vanilla JavaScript, CSS, pytest, ruff.

**Spec:** User request in this Codex thread; `docs/ui-style-guide.md`.

## Global Constraints

- Preserve the flat, neutral, card-free visual style and existing spacing scale.
- Do not change data models, API contracts, stock or consumption rules, or Alembic schema.
- Keep the BOM row menus, inline forms, keyboard access, and unitless BOM values working.
- Add no dependencies.

## Review Focus

- At 320px wide, row labels and actions remain readable without page-wide overflow; cover in the BOM render and browser viewport review.
- Long component names do not push quantities or actions offscreen; cover in the responsive browser review.
- Create and inline forms remain usable with operational selects; cover in render assertions and browser review.
- Nested rows retain readable depth and branch lines; cover in browser review.
- Menu and form visibility still follows existing click, Escape, and cancel behavior; cover with existing UI tests and browser review.

---

### Task 1: Refine BOM markup and visual hierarchy

**Files:**
- Modify: `erp_production/templates/base.html`
- Modify: `erp_production/templates/boms.html`
- Modify: `erp_production/static/css/app.css`
- Test: `tests/test_bom_tree.py`

**Interfaces:** Reuse existing Jinja context, CSS variables, form actions, and JavaScript data attributes; do not add application endpoints.

- [x] Add a focused render test for BOM page navigation, create-form disclosure, and labeled numeric values; verify it fails before markup changes.
- [x] Remove the duplicate previous/next navigator from the BOM page while leaving other pages unchanged.
- [x] Make new-BOM creation compact until opened, and improve root/component row hierarchy and labels without adding unit text to the tree.
- [x] Restyle row actions and inline forms as a quiet vertical menu and aligned, responsive form; retain neutral colors, thin dividers, and no shadows or nested cards.
- [x] Run focused and full pytest plus `ruff check .`; inspect desktop and 320px layouts in a browser using a temporary database.

## Verification Result

Focused BOM render tests passed (4/4). Ruff and embedded JavaScript syntax checks passed. Full pytest: 48 passed, 21 failed in legacy route/work-order fixtures that reference stale Station and RouteStepInput fields. The browser preview was inspected at 320px and the temporary preview server was stopped.
