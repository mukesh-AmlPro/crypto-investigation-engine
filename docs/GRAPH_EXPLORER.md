# Fund flow canvas: graph explorer (master prompt §11)

Every node and edge comes from retrieved transfers. Nothing is inferred or invented.

| Feature | How |
|---|---|
| Drag, zoom, pan, fit, auto layout, undo | Mouse / buttons; Ctrl+Z |
| **Minimap** | Top-left overview; click it to move the view |
| **Multi-node selection** | Shift+click nodes, or Shift+drag a box. Drag one selected node to move all of them; colour or remove them together; Delete removes; Esc clears |
| Expand / **collapse branches** | Node panel: Expand in or out; **Collapse branch** hides every address reachable from the root only through that address (⊕ marker). Saved with the canvas |
| Filters | Asset, minimum amount, date range, **network**, **risk** (labelled or flagged only, sanctioned or high-risk only) |
| **Intelligent highlighting** | Risk (sanctioned or high-risk addresses), top 10% transfer value (per asset), most frequent (top 10% by transfer count) |
| Node and edge details | Side panel: labels with source, sanctions, transfers, notes (memos), custom names and colours |
| **Path discovery** | **Ranked paths from root**: every simple path on the canvas up to a hop limit you choose (1–8), honouring the current time, amount, asset, network and risk filters |
| Search path (auto) | Server-side forward and backward search for a path to a target address, up to 4 hops |
| Save / reopen | Saved investigations (layout, notes, colours and collapsed branches are kept) |
| Export | PNG, **PDF** (the drawing, plus every address and every transfer with its transaction hash and content SHA-256), JSON |

## Auto-trace graph coverage and provenance

Interactive auto-trace edges open their observed transaction evidence, including transaction hash, block when supplied, time, amount, provider source, and retrieval time. Keyboard users can focus an edge and press Enter or Space.

Dashed continuation markers identify an unexpanded trace frontier or partial, unknown, or failed provider history. They link only to the address whose coverage needs review. They carry no destination, transaction hash, or asserted fund movement and must not be interpreted as an observed transfer.


The wallet auto-trace graph displays retrieved-page coverage and a per-address provider provenance table. The table includes the address, page coverage state, returned transfer count, whether another history page is available, source URL, and retrieval time. The transfer table also carries source and retrieval time. A saved graph created before this metadata was introduced is explicitly marked as having no captured provider coverage metadata.

The COMPLETE label is scoped to the provider's returned address-history page and must not be read as complete blockchain history or a complete investigation. Partial, unknown, failed, and paginated history remain visible for analyst review.

A trace-wide 45-second budget now applies to an in-flight provider history request as well as to pagination between requests. If the remaining budget expires, the request is cancelled and the trace returns explicit partial coverage with a timeout reason; it does not claim that unreturned history was empty. Timeout classification uses whether the in-flight request task was cancelled, rather than comparing wall-clock scheduling at the deadline, so platform event-loop timing does not reclassify budget exhaustion as a provider timeout. Cross-page overlap removal includes available log, event and output indexes plus token and provider transfer identifiers in movement identity, preserving distinct indexed/tokenized movements in one transaction. When providers omit stable event indexes, identical-looking movements remain intrinsically ambiguous; the output does not establish that they are separate transfers.

## Path ranking and relationship types
Ranking: directed flows first, then fewer hops, then paths whose weakest step has more transfers. Each step lists its transactions (hash, amount, time), and the intermediate wallets are named. Types:
- **Direct transfer**: one directed hop.
- **Indirect exposure (directed flow)**: several hops, all in the direction of the money.
- **Shared counterparty**: both addresses sent to, or both received from, the same address.
- **Inferred relationship**: a path whose direction changes.
- **Verified attribution**: shown when the target has an officially confirmed or independently verified label.

No path type is ever presented as proof of common ownership.
