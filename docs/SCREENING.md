# Address screening (master prompt §15) — methodology `screening-0.2`

**Investigate → Screening** screens up to 25 addresses on one network (`POST /api/v1/intel/screen`). Duplicates are removed, and invalid addresses are listed separately. Each address gets **one** status, using the first rule that applies:

1. **Official Sanctions Match**: an exact, network-aware match on an official list (OFAC).
2. **Verified Illicit Attribution**: the address's own label is in an illicit category (sanctioned, scam, ransomware, darknet, hack, mixer, seizure) and is classified OFFICIALLY CONFIRMED or INDEPENDENTLY VERIFIED.
3. **High-Risk Exposure**: a direct counterparty in the recent ~50 transfers is sanctioned or has a verified illicit label. For a single address, an optional 2-hop trace also checks indirect exposure: a chain of payments must lead there in a possible order of time. An address that is only connected (both dealt with the same third wallet) is named among the data gaps and is no exposure.
4. **Suspicious / Under Review**: a potential or historical sanctions match, an illicit label from a less reliable classification, or a record awaiting review.
5. **No Direct Match Found**: the checks ran and found nothing. **This does not mean low risk.**
6. **Insufficient Data**: no sanctions dataset is loaded, or the address's transactions could not be retrieved.

Each result shows:
- the reasons;
- the sanctions matches and the dataset version;
- every label with its classification, source link and review date (source reliability);
- service and entity labels;
- direct and indirect exposure with their transactions;
- data gaps;
- the screening time (freshness).

Results can be downloaded as CSV. Addresses are never fuzzy-matched.


## Transaction participant screening

The screening workspace also supports one transaction at a time through `POST /api/v1/intel/screen/transaction`:

```json
{
  "network": "ethereum",
  "tx_hash": "0x..."
}
```

AMLPro retrieves the normalized transaction and extracts distinct addresses from its sender/recipient, transfers, inputs/outputs, token transfers, internal calls, logs and event participants. It validates them for the selected chain and screens up to 25 distinct addresses against the loaded blockchain-address sanctions dataset and reviewed intelligence labels. The response includes invalid participants, an explicit truncation flag, per-status counts, transaction source/block/time/fee metadata, and each participant's reasons and evidence. The workspace can export these results as CSV.

This is participant screening, not a claim that the transaction hash itself appears on a sanctions list. It does not infer ownership or intent. A participant cap or incomplete provider data must be treated as a data limitation.

Quota: one transaction-search unit per transaction screen; batch address screening consumes one wallet-search unit per distinct valid address. Failed provider calls release the reservation; invalid addresses do not consume quota.
