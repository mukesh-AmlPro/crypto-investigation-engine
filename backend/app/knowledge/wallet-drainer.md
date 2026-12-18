---
title: Wallet drainers and malicious approvals
version: 1
updated: 2026-12-18
---
**Pattern.** A phishing site asks the victim to "connect" and sign an approval or permit. The signature lets the attacker move the victim's tokens later, often minutes or months afterwards.

**On-chain signs.** An unlimited or high token approval to an unknown spender, followed by transfers out executed by that spender; many victims approving the same spender contract.

**Investigation steps.** Find the approval transaction and the spender address; list every transfer the spender executed; check the phishing domain; tell the victim to revoke remaining approvals.

**Cautions.** Approvals to well-known protocols are normal. AMLPro never asks for private keys or seed phrases.
