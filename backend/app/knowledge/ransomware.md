---
title: Ransomware payments
version: 1
updated: 2026-12-18
---
**Pattern.** Victims pay a ransom, usually in Bitcoin, to an address given in the ransom note. Operators often use one address per victim and consolidate later.

**On-chain signs.** A single payment to a fresh address, fast onward movement, consolidation with other victim payments, then mixers, cross-chain swaps or exchanges.

**Investigation steps.** Record the ransom note address and payment hash; check AMLPro's ransomware labels (BitcoinHeist and GraphSense research data) and ThreatFox indicators; trace onward and note any exchange deposit.

**Cautions.** Research labels are leads with a stated source and date; ransomware groups reuse infrastructure and tooling, so family names can be uncertain.
