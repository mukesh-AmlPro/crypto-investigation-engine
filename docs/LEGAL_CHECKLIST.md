# Legal checklist (India)

Reviewed 2026-12-11 against the DPDP Act 2023, the IT Act 2000 and its rules, the Consumer Protection
(E-Commerce) Rules 2020 and the CCPA dark-pattern guidelines 2023. Not legal advice; have a lawyer review
before commercial launch, then set `AMLPRO_LEGAL_APPROVED=true` to remove the draft notice.

| # | Check | Status |
|---|---|---|
| 1 | Privacy policy | Done: `/legal#privacy`, DPDP-aligned (data, purpose, consent, sharing, cross-border hosting, retention, breach) |
| 2 | Terms and conditions | Done: `/legal#terms`, governing law India |
| 3 | Refund and cancellation | Done: `/legal#refunds` (free, no charges, close the account any time) |
| 4 | Cookie consent | Only strictly necessary cookies; a one-line notice on public pages and the sign-in page; `/legal#cookies` |
| 5 | Consent checkbox where data is collected | Sign-up (18+, Terms, Privacy; stored with version and time) and scam report form; server rejects without it |
| 6 | Collect only needed data (DPDP) | Name, email, optional organisation; no IDs, payment or location data |
| 7 | Analytics and third-party embeds | None. No external scripts, iframes, images or fonts; checked by `scripts/tests/test_legal_ui.cjs` |
| 8 | Business name and address in footer | Footer reads them from settings; shows "will be published before commercial launch" until set |
| 9 | Grievance officer | `/legal#grievance`; name and email come from settings |
| 10 | No fake reviews or testimonials | None on the site |
| 11 | No fake numbers or claims | Network counts come from live checks; demo screens are labelled "illustrative" |
| 12 | No fake countdown timers or false urgency | None |
| 13 | No hidden charges | Service is free; stated in Refunds |
| 14 | Image copyright | No photos or third-party images; fonts are OFL (`frontend/vendor-licenses`); globe data is Natural Earth (public domain) |
| 15 | Text on images | No raster images with text |
| 16 | Children's data | 18+ only, confirmed at sign-up |
| 17 | No promise to recover funds | Disclaimer says AMLPro never recovers funds and warns about recovery scams; "Recovery" scenario renamed "Tracing" |
| 18 | Third-party trademarks | Used only to describe data; no endorsement implied (Terms → Intellectual property) |

## Owner actions before commercial launch

1. Register the business. Then set in Railway: `AMLPRO_OPERATOR_NAME`, `AMLPRO_OPERATOR_ADDRESS`,
   `AMLPRO_CONTACT_EMAIL`, `AMLPRO_GRIEVANCE_OFFICER`, `AMLPRO_GRIEVANCE_EMAIL`. The footer and legal page update
   by themselves.
2. Get the legal text reviewed, then set `AMLPRO_LEGAL_APPROVED=true`.
3. If paid plans are added: show price and taxes before payment, add an invoice with GSTIN, and update the
   Refunds section first.
4. Bump `TERMS_VERSION` in `backend/app/public_site.py` when the policy changes materially, and email users.
