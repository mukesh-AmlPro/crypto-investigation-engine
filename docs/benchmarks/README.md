# Forensic benchmark (S13.8)

`cd backend && python -m app.benchmark > ../docs/benchmarks/latest.json` runs AMLPro's detectors on synthetic,
seeded fixtures whose answers are known in advance. `backend/tests/test_benchmark.py` runs the same suite in CI and
fails if any detector misses a positive or raises a false positive on these fixtures.

| Benchmark | Fixture | Result (2026-12-18) |
|---|---|---|
| Exact sanctions screening | 40 listed and 200 unlisted addresses, OFAC-format fixture | precision 1.0, recall 1.0 |
| Address poisoning | 30 poisoned and 30 clean wallets | precision 1.0, recall 1.0 |
| Pass-through (layering) | 20 mule-like and 20 ordinary wallets | precision 1.0, recall 1.0 |

**Tricks meant to deceive them (S13.8.03, 2026-12-25).** "Caught" counts tries in which the trick was flagged and the real address was not.

| Trick | Caught |
|---|---|
| Imitated address writes more rows than the one real payment | 20 of 20 |
| Imitated address sends small real amounts | 20 of 20 |
| The victim has already paid the imitated address | 20 of 20 |
| Imitated address appears before the only visible real payment | 20 of 20 |
| Only the first 3 and last 3 characters copied | 0 of 20 |
| Token name with a Cyrillic, an invisible or full-width letters | 3 of 3 |
| Token name in plain letters that adds a dot ("USDT.") | 0 of 1 |
| Layering within minutes, one payment split five ways | 1 of 1 |
| Layering that waits 61 minutes, splits every payment, or keeps 15 percent | 0 of 3 |

The first run found a fault: looking only at the number of rows, the old rule flagged the *real* address in the first three tricks, 20 of 20 each time. The rule now
starts from the address that the wallet paid. The misses in the table are known limits of fixed rules and stay listed. `test_benchmark.py` fails when a figure
gets worse or when this file is not brought up to date (S13.8.04).

These figures describe the detectors on these synthetic fixtures only. They are not a measure of real-world accuracy,
which needs labelled real cases. The suite runs only from the command line or
CI, never from the web application.

# How often behaviour rules fire on ordinary wallets (S13.8.02, S13.8.05)

`cd backend && PYTHONPATH=. python scripts/behaviour_benchmark.py --sdn sdn.xml --wallets 100 --out ../docs/benchmarks/behaviour.json`

Bitcoin, 2026-12-25. 100 addresses from the official OFAC list and 100 addresses paid in one block, each in SHA-256 order and with at least ten
dated transfers in the first two pages. Nobody checked the ordinary wallets. Wallets with fewer transfers were passed over: 156 and 137.

| Rule | Sanctioned wallets | Ordinary wallets |
|---|---|---|
| Dormant wallet re-activated | 27% | 5% |
| Peel-chain-like spending | 44% | 24% |
| Splitting into many recipients | 28% | 17% |
| Possible layering | 13% | 11% |
| High value against own activity | 77% | 74% |
| Rapid movement | 55% | 56% |
| Unusual frequency | 30% | 31% |
| Repeated counterparty | 59% | 65% |
| Consolidation | 22% | 29% |

**What it means:** only the first two rules clearly separate the groups. 94 of the 100 ordinary wallets showed at least one pattern, and 41 of them showed
enough for the risk score's behaviour rule to set a Medium minimum (46 of the sanctioned ones). The patterns describe a wallet; they do not tell a
criminal wallet from a busy one. The wallet page says so. These are the first two pages of history, and active addresses in a block are often services, so the
figures are a rough guide.

TRON, 2026-12-25, block 89,163,479, the same way with `--network tron --out ../docs/benchmarks/behaviour_tron.json`. Passed over for fewer than ten
transfers: 10 sanctioned and 41 ordinary wallets; one ordinary wallet gave no answer. Read after two fixes of the same day: spending permissions are no longer
read as payments, and the zero address is nobody. Before them every share was within three points of these.

| Rule | Sanctioned wallets | Ordinary wallets |
|---|---|---|
| Dormant wallet re-activated | 51% | 11% |
| High value against own activity | 93% | 61% |
| Rapid movement | 67% | 55% |
| Repeated counterparty | 81% | 76% |
| Possible layering | 8% | 9% |
| Splitting into many recipients | 9% | 12% |
| Consolidation | 34% | 41% |
| Unusual frequency | 31% | 46% |
| Peel-chain-like spending | 0% | 0% |

**What it adds:** a dormant wallet that wakes up is the only rule that clearly separates the groups on both networks. High value separates them on TRON but not
on Bitcoin. Three rules fired more often on ordinary TRON wallets. The peel-chain rule reads Bitcoin-style change outputs, so it says nothing on TRON.
90 of the 100 ordinary wallets showed at least one pattern.

# How often history warnings fire on ordinary wallets (S13.8.02)

`cd backend && PYTHONPATH=. python scripts/flag_benchmark.py --sdn sdn.xml --wallets 100 --height 980482 --out ../docs/benchmarks/flags.json`
(and `--network tron --height 89163479 --out ../docs/benchmarks/flags_tron.json`)

The behaviour rules above describe a whole wallet. A wallet page also warns on single history rows: possible address poisoning and spam tokens.
2026-12-26, the same blocks and the same way of choosing wallets as above (100 and 100 on each network, SHA-256 order, at least ten real dated transfers
in the first two pages). The first two pages were read again on this day, so they are not the same rows as on 2026-12-25. Share of wallets with at least one such row:

| Warning | Bitcoin, sanctioned | Bitcoin, ordinary | TRON, sanctioned | TRON, ordinary |
|---|---|---|---|---|
| Zero-value transfer | 4% | 2% | 42% | 1% |
| Address imitates another counterparty | 0% | 2% | 26% | 8% |
| Token name with look-alike letters | 0% | 0% | 9% | 1% |
| Token dust | 0% | 0% | 1% | 2% |
| Known token symbol from another contract | 0% | 0% | 2% | 0% |
| Token name is a web address or an offer | 0% | 0% | 3% | 1% |
| **Real value sent to an address marked as an imitator** | 0% | 0% | 2% | 0% |
| No warning at all | 96% | 96% | 43% | 88% |

**What it means:** on ordinary wallets the warnings are rare: 4 of 100 on Bitcoin and 12 of 100 on TRON. No ordinary wallet had a real payment
marked as going to an imitator, which is the warning that would hurt most if it were wrong. The two Bitcoin cases were incoming dust (546 and 330 satoshi)
from addresses that copy the first six and the last five or six characters of another counterparty, so they look like real poisoning. Sanctioned TRON wallets
receive far more spam, mostly zero-value rows and imitating addresses.

**Evidence review on 28 December 2026.** The saved TRON sample contains four distinct outgoing transaction hashes across two sanctioned wallets.
Two rows show the symbol USDT (1,200 and 2,700) and two show WRAP (4,500 and 10,530). Each destination shares the first and last four characters
with two or three distinct counterparties. These are reported token amounts. The saved sample omits contract identifiers and settlement status,
so it cannot establish token authenticity, market value, loss or intent. The pairs in `flags_tron.json` still need independent investigator review.
New runs record contract, token ID and status when available and exclude known failed or pending payments. The table above retains its original sample.

**Limits:** nobody checked the ordinary wallets. A Bitcoin address of one type starts with the same characters (`bc1q`, and every TRON address with
`T`), so the rule compares fewer free characters there than on Ethereum. Ethereum-type networks were not measured (see below: the source limited requests).

# Can signals tell theft wallets from ordinary ones? (S7.18.03, S13.8.05, S13.8.02)

**Not measured yet.** On 2026-12-25 the only history source that is open to the measuring machine without a key (Routescan) answered every history
request with "too many requests" for half an hour; Blockscout refuses the machine. No wallet history was read, so nothing is known about any signal,
good or bad, and the wallet page shows none. What is ready: the wallets are chosen and written down, and the signals are written and tested on made-up histories.

`backend/scripts/theft_signals.py` (the commands are at its top) · result: `theft_signals.json`

| Group | Available | Design half | Final half | Read, design | Read, final |
|---|---|---|---|---|---|
| Theft and scam wallets | 85 | 43 | 42 | 0 | 0 |
| Ordinary wallets | 271 | 50 | 50 | 0 | 0 |
| Busy ordinary wallets | 195 | 50 | 50 | 0 | 0 |

**How they were chosen:** theft and scam wallets are the Ethereum addresses of the two FBI packs and the US forfeiture complaints. The other two groups
are senders and receivers of Ethereum block 26,703,488, without contracts: under 50 sent transactions, and 50 or more. The block had the most
transactions of 20 blocks. Every list is in SHA-256 order and wallets go to the two halves in turn.

**Signals to be measured:** one large source that is never seen again; near-equal parts to three or more addresses; many tokens from one address that leave
within a day; a large amount in a new wallet; a small first coin and then a large amount; quick exit of a large amount; single-use wallet; and every
combination of two or three. The exact rules are in the result file. A signal may be shown to users only if, in the final half and with at least 20 wallets
read in each group, it fires on at most 5% of both ordinary groups and at least 30% of the theft and scam wallets.

**Limits known before the measurement:** 51 of the 86 listed theft and scam addresses belong to one actor in one event (Bybit, February 2025), so a signal that fits them may only
describe that event. Forfeiture wallets are allegations about investment fraud, not theft. Nobody checked the ordinary wallets. With 50 wallets a true rate of 5% can
show as 0% or 12%. "Fresh" receivers and a gas sender that funded many such wallets need the history of other wallets and are not tested.

# Trace check against a second source (S3.21)

`cd backend && PYTHONPATH=. python scripts/trace_benchmark.py --seeds 12 --networks bitcoin --out ../docs/benchmarks/trace_verification.json`

Seeds are the first addresses, in SHA-256 order, of AMLPro's official label packs, so easy ones cannot be picked by hand. Each seed is traced
two hops forward through Blockstream, and up to 25 transactions per trace are read again from mempool.space.

| Network | Seeds | Transfers compared | Same | Seed transactions on the second source | Missing from the trace |
|---|---|---|---|---|---|
| Bitcoin, 2026-12-24 | 12 | 1,284 | 1,284 (100%) | 248 | 0 |
| ~~Ethereum, 2026-12-24, on production, before #769~~ (withdrawn) | 6 | 190 | 171 (90%) | not measured | not measured |
| ~~Ethereum, 2026-12-24, same seeds after #769~~ (withdrawn) | 6 | 176 | 176 (100%) | not measured | not measured |
| Ethereum, 2026-12-24, on production after #774, explorer history against a node | 6 | 152 | 136 (89%) | not measured | not measured |
| Ethereum, 2026-12-24, same seeds after #775, explorer history against a node | 6 | 177 | 177 (100%) | not measured | not measured |
| Ethereum, 2026-12-24, same seeds after #777 | 6 | 170 | 170 (100%) | not measured | not measured |
| TRON, 2026-12-24, exchange wallets | 6 | 51 | 51 (100%) | not measured | not measured |
| TRON, 2026-12-24, on production with a Tronscan key, all packs | 6 | 150 | 150 (100%) | not measured | not measured |

**Ethereum, first independent result (2026-12-24):** 136 of 152 compared transfers agree. All 16 differences are in one trace. The four that
were listed are WETH; two of them were read from a node and are wrapped coins, which the explorer lists as a transfer from the zero address while
the chain records a Deposit event. They also showed a real fault: the trace had followed the zero address into the wallets of strangers. A trace
now ends at mint and burn addresses, and the check reads the wrap events. 25 more transfers could not be compared and 3 had no answer. Repeated
after the fix (#775): 177 of 177 the same, no transfer from the zero address, 17 not comparable, 2 without an answer. Three of the six traces hit the time limit.

**Trace time and sent transactions on production after #777 (2026-12-24):** the six Ethereum traces took 12 to 24 seconds. Three of them had been
timed earlier the same evening: 44 to 12, 46 to 24 (and 6 to 367 transfers) and 17 to 12 seconds. One wallet in one trace reached its own time limit. Compared with the
node's count of sent transactions, 10 wallets were read in full, 5 busy ones in part, 6 were contracts, and none had an unexplained gap. 34 transfers had no
answer from the node and 5 could not be compared.

**Withdrawn on 2026-12-24:** the two Ethereum rows are not an independent check. AMLPro labelled the history as coming from a node, although
Blockscout had supplied it, so the check asked Blockscout about Blockscout. The label is fixed and the run has to be repeated against nodes. History
also lacked native coin that contracts pay out inside a call; it is read now.

The 19 Ethereum differences were a fault of the check: the explorer's transaction record holds only ten token transfers, and these transactions
had more (11, 35 and 100 in the three that were read from a node). The reader was fixed in #769 and the run repeated: no differences, one transaction without an
answer, five transfers that could not be checked because the trace had no amount for them, and 82 suspected spam rows left out of the six traces.

What this does not show: the two operators are independent, but both index the same chain with related open-source software; 11 of the 12 traces
had more history than AMLPro reads; the missing-transaction check covers only the seed's newest page; other Ethereum-type networks were not
measured. The TRON node (PublicNode) keeps only recent
transactions (one from 16 days earlier was there, one from 43 days was not), so 84 of the 150 transfers read had no answer (15 more could not be compared: unknown token decimals), and a sample across
all packs, mostly old seized wallets, could compare only 2 of 150. Without a Tronscan
key old TRON cases therefore cannot be checked; with the owner's key the same six seeds were compared in full: 150 of 150 the same. `trace_verification_tron.json`
holds the exchange run: `--networks tron --packs 'exchange_*'`.

# How much work the product asks for (S13.11.01)

`backend/scripts/browser_productivity.cjs` does four standard tasks in Chrome (1440 px) against the local server with invented chain data and counts what the
product asks for. **This is not a study with people** (that is S13.11): a script knows where everything is, never hesitates and reads nothing. It says nothing about how long an
investigator needs or how good the result is.

`node backend/scripts/browser_productivity.cjs --compare docs/benchmarks/productivity.json` shows a new version beside the stored one and fails when a task needs more
clicks or fields. `--write FILE` stores a run with its commit. An element behind a tab costs the click on that tab.

Before (`57e9aa641e`, one long page for each tool) and after (`f81abd5124`, parts as tabs), 2026-12-25, middle of 5 runs:

| Task | Clicks | Fields | Screens scrolled | Seconds of waiting (range after) |
|---|---|---|---|---|
| Look up a wallet | 2 → 2 | 2 → 2 | 0 → 0 | 0.8 → 0.9 (0.57 to 0.98) |
| Save the wallet to the open case | 1 → 1 | 0 → 0 | 0 → 0 | 0.54 → 0.49 (0.2 to 0.63) |
| Trace its funds | 2 → 2 | 0 → 0 | 0 → 0 | 1.41 → 1.42 (0.72 to 1.49) |
| Open the case and download its report | 2 → 2 | 0 → 0 | 2.8 → 0.1 | 1.1 → 0.83 (0.46 to 1.35) |

**What changed:** the way to the case report is short now. The tabs alone had made it one click longer (3 instead of 2); the button "PDF report" in the action row of
the case took that back. The other tasks need the same work as before.

**Limits:** the waiting times are not a comparison. Both versions were timed on a computer on which other jobs ran (load average 8.9 and 9.2 on two processors), and the
differences are smaller than the spread. Real chain sources take seconds; here they answer at once. Only one way through each task is counted, and one width.

# Wallets that Tether froze later, beside ordinary ones (S7.18, S7.18.03, S13.8.02)

`cd backend && PYTHONPATH=. python scripts/frozen_wallets.py pick|freezes|read|design|final --work DIR` (figures: `frozen_wallets.json`)

TRON, 2026-12-25, public data of TronGrid without a key. Frozen: addresses of the USDT contract's own events of the last 120 days, read only up to the moment before the freeze.
Ordinary: addresses of 24 blocks of the same days that were never frozen. Both kept only wallets with three or more USDT payments that received 1,000 USDT or more; nobody checked
the ordinary ones. Order: SHA-256 of the address. One half (80 + 80) was used to choose the signals, the points and the limit. The other half and a group from one year earlier
were measured once, after that.

| | Frozen later and marked | Ordinary, marked by mistake |
|---|---|---|
| Half that was not used | 27 of 80 (34%, range 24 to 45%) | 2 of 80 (2.5%, range 1 to 9%) |
| One year older | 40 of 80 (50%, range 39 to 61%) | 4 of 80 (5%, range 2 to 12%) |

**What carries it:** a payment from or to a wallet that was *already* frozen at that time. Alone it was seen at 14 of 80 and 33 of 80 of the later frozen wallets and at none of the
160 ordinary ones of these two groups. Signals that speak against: passing money on within a day, bursts of payments, uses of other contracts.

**Two other models were compared inside the first half:** a logistic regression gave almost the same order (0.74 against 0.73, where 0.5 is guessing) and marked fewer at the same
error, so the simpler points were kept. The nine present behaviour rules, counted, pointed the wrong way (0.33; later 0.40 and 0.42): busy ordinary wallets fire more of them. That is why
they set no level of their own.

**Drift:** the points of 2026 worked on the wallets of 2025 as well. They have to be measured again when Tether's practice changes.

**What it does not say:** a freeze is a decision of the issuer, no court finding. In real use frozen wallets are far rarer than half, so most marked wallets are ordinary. The mark is a
lead on the wallet page, outside the risk score. A wallet unlike the measured ones gets no answer.

# Text read in chat pictures (S8.20.02)

`cd backend && NODE_PATH=<folder with playwright> PYTHONPATH=. python scripts/picture_text_benchmark.py --out ../docs/benchmarks/picture_text.json`

2026-12-25. 48 made-up chats with 240 made-up addresses, hashes and websites (valid checksums), drawn by Chrome: eight fonts, light and dark, phone and desktop
sizes, PNG and JPEG, one quarter also scaled to 80 percent. They were read by the shipped files under the shipped security policy, which refused nothing.

| | Read exactly | Right spelling suggested | Refused or missed | Wrong, readings differ and are shown | Wrong and not marked |
|---|---|---|---|---|---|
| 144 addresses with a checksum (Bitcoin, TRON, Ethereum in capital and small letters) | 78 (54%) | 46 (32%) | 20 (14%) | 0 | 0 |
| 96 without a checksum (hashes, Ethereum in small letters, Solana, websites) | 77 (80%) | not possible | 7 (7%) | 12 (13%) | 0 |

"Suggested" means that what was read fails its checksum and exactly one spelling with look-alike characters passes; the investigator sees both and decides.
Most addresses and hashes in the phone pictures run over two or three lines. Nine of the twelve wrong ones are Solana keys, whose capital and small letters look alike.

**How it was tuned:** the settings and look-alike lists were made with 48 other pictures (`--seed 20261225`: 81 exact, 48 suggested, 15 refused or missed, 0 wrong). The table
comes from a set that was not looked at before. On the first set an address did pass wrongly: a damaged bc1 address had the length of a Solana key. Such
a key must now mix capital and small letters.

**Limits:** made-up pictures only. No photos of screens, no handwriting, no real messenger screenshots, English letters only (no Hindi or other scripts), one
browser. No mark on a reading does not mean that it is right: two readings can make the same mistake. The checksum of an Ethereum address is weak (about one
wrong spelling in 4,000 passes), so there no character is guessed; only characters that one of the readings has are put together.

**Cost:** half of the pictures took up to 14 seconds and the slowest 19, on a shared two-core machine with two pictures at a time; a 1080 x 2400 chat alone took 8 seconds
and a 1080 x 12000 one 22. The browser needs about 256 MB for it. About 2 MB are loaded (compressed), and only after the button is pressed.
The server does no recognition; checking the text took it 12 ms for half of the pictures and at most about half a second.
