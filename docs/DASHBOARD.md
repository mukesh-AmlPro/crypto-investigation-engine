# AMLPro Trace Investigation Dashboard

The first-party dashboard is served by the same FastAPI application as the investigation API. No separate Node.js build step is required.

## Start locally

From the repository root:

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open:

- Dashboard: http://127.0.0.1:8000/dashboard/
- OpenAPI documentation: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

The dashboard calls the API on the same origin by default. If it is hosted separately, set `window.AMLPRO_API_BASE` before the dashboard script to the API origin and configure the API server's CORS policy for the dashboard origin. Do not put provider credentials in browser code.

## Included workflows

- Loads the network catalog and configured-provider summary.
- Detects possible blockchain networks from a wallet address.
- Requires explicit network selection for ambiguous EVM address formats.
- Loads provider-backed Bitcoin address transactions and paginated TRON wallet history through their existing endpoints.
- Calls the indexed TRON TRC-20 fund-flow endpoint and exports the trace response as JSON.
- Exports loaded activity to CSV and a JSON evidence snapshot.

## Important scope and limitations

- Address-format detection is not identity attribution and does not prove that a provider is configured or reachable.
- The network catalog includes planned networks. "Implemented" does not mean that a provider has been configured or that live connectivity has been verified.
- Wallet history coverage depends on the relevant provider, endpoint, indexing and retention. Incomplete history must not be treated as complete.
- This dashboard does not invent activity when an endpoint is unavailable. Some implemented networks expose transaction, balance or bounded index endpoints rather than a complete wallet-history endpoint; the dashboard reports when a wallet-history workflow is not available.
- Indexed TRON fund-flow uses locally indexed standard TRC-20 Transfer events for one contract. Raw token amounts are preserved; token decimals and symbols are not inferred.
- The fund-flow graphic is an illustrative empty-state visual until a trace response is returned. The downloaded JSON is the authoritative trace output for this initial dashboard.
- CSV/JSON exports are client-side convenience exports, not a tamper-evident evidence vault or a signed forensic report.
- Authentication, role-based access control, server-side case management, persistent analyst notes, audit trails, and production deployment configuration are not included in this milestone.

## Verification

Run backend tests from `backend/`:

```bash
python -m pytest tests/ -v
```

## Investigation workspace shell (master prompt §8)
- **Collapsible sidebar** (☰). The choice is remembered on this browser.
- **Global search** in the top bar on every page. Press `/` to focus it; it runs the same network detection as Quick search.
- **Workspace tabs**: the last 8 wallets, transactions and canvases opened in this browser tab, one click to reopen.
- **Transaction drawer**: clicking any transaction hash opens its details (risk, transfers, parties with sanctions and labels) in a side drawer without leaving the page, with *Open full investigation* and *Open in canvas*. Ctrl/Cmd+click opens the full page directly. Esc closes it.
- **Offline state**: a banner appears when the browser loses its connection.
- **Light theme** (optional): the ☀/☾ button in the top bar. Dark is the default, and the choice is remembered in this browser. Graph canvases keep a dark background so lines and risk colours stay readable.

## Layout (canvas-first)

Inspired by canvas-first tools such as MetaSleuth; the layout, wording and visuals are AMLPro's own (no copied design, logos or assets).

- **Compact top bar**: page title, global search, theme toggle, API status and user on one line.
- **Overview**: a large centred "Start an investigation" search, with the workspace figures below it.
- **Fund flow canvas**: the canvas fills the screen height and the sidebar shrinks to icons while you are on it (your saved sidebar preference is not changed). One toolbar row: network, address, Start canvas, + Address, Find, then Layout / Fit / Undo / Timeline, **Filters** (opens the filter row and analyze options) and **Export** (Save, PNG, PDF, JSON export/import, Clear).
