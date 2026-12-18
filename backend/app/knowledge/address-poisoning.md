---
title: Address poisoning
version: 1
updated: 2026-12-18
---
**Pattern.** The attacker sends tiny or zero-value transfers from an address that looks like one the victim uses (same first and last characters), hoping the victim copies the wrong address from their history.

**On-chain signs.** Zero-value or dust token transfers, often of look-alike tokens, from a newly created address with a matching prefix and suffix; the victim's next real payment goes to that look-alike address.

**Investigation steps.** Compare the full address, not only its ends; list the dust transfers and the creation time of the look-alike address; trace the stolen payment onward.

**Cautions.** AMLPro flags look-alike addresses and dust tokens in monitoring; a flag is a warning, not proof that a payment was misdirected.
