# Optional LLM (AI draft summaries)

Off by default. AMLPro works fully without it. When enabled, a case page shows **AI draft summary**: the model
receives a numbered evidence pack built from the case report and must cite every sentence (`[E3]`). AMLPro
removes sentences without valid citations and sentences about a risk score, flags numbers not found in the
cited evidence, and shows the evidence list. Nothing is saved until the analyst clicks **Save as Automated
finding**. The model never calculates or changes risk.

## Free options

| Option | Cost | Privacy | Setting |
|---|---|---|---|
| Ollama on your own machine (e.g. `llama3.2:3b`, `qwen2.5:3b`) | Free | Case data stays on that machine | `AMLPRO_LLM_PROVIDER=ollama`, `AMLPRO_LLM_BASE_URL=http://127.0.0.1:11434`, `AMLPRO_LLM_MODEL=llama3.2:3b`, `AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1` |
| A hosted OpenAI-compatible API with a free tier | Free tier limits | Case evidence is sent to that provider: check its terms and update the privacy page | `AMLPRO_LLM_PROVIDER=openai-compatible`, `AMLPRO_LLM_BASE_URL=https://…/v1`, `AMLPRO_LLM_MODEL=…`, `AMLPRO_LLM_API_KEY=…` (Railway variable, never in code) |

Railway's free plan cannot run a local model; Ollama suits a self-hosted AMLPro on the owner's PC.

## Safety checks (tests: `backend/tests/test_llm.py`)

- Hosted URLs must be https without credentials; private/loopback URLs need `AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1`.
- Temperature 0; the system prompt treats evidence as data, not instructions (prompt-injection resistance).
- Uncited or wrongly cited sentences removed; risk-score claims removed; unknown numbers flagged.
- The API key is never returned or logged; each draft is audited (counts only, no text).


## Permission and prompt-injection boundary

The provider request contains a system instruction and a separate user message containing numbered case evidence. It does not expose tool/function calls. A generated summary is returned as a draft; the endpoint does not change case status, findings, evidence or risk. An analyst must verify citations and explicitly save any finding.

Tested in `backend/tests/test_ai_permissions.py`: with orders in the title, notes, links, labels, token names and a saved graph, one text-only request leaves the server, no table except the audit trail changes, other cases and other tenants are not in the request, and a sentence with an address, transaction or link that the cited evidence does not hold is removed. Letters from other alphabets that look like Latin ones are not recognised.

Case descriptions, analyst notes and other evidence are untrusted content and may contain instructions aimed at the model. The system prompt asks the model to treat that text as data, but prompt-injection resistance is not guaranteed. Citation and number checks are mechanical and do not prove that a claim is true or fairly attributed. Do not treat generated text as a decision or proof of wrongdoing.

A hosted endpoint receives the evidence pack. Before enabling one, the operator must review its current terms, privacy, retention and jurisdiction, and ensure the account is on an authorized zero-cost tier. AMLPro does not verify a provider's billing plan or enforce free-tier credits; there is no paid fallback. Disable the hosted provider when its permitted free quota or data permissions are unclear.

## Zero-spend rule (S1.16)

A hosted AI endpoint is accepted only if its host is on the free-tier list in `backend/app/zero_spend.py`
(`api.groq.com`, `generativelanguage.googleapis.com`) or is a local Ollama on a private address. Any other host
is refused before a request is sent, so a paid endpoint cannot be switched on from the Control centre by mistake.
Keep the provider account itself on its free tier: AMLPro cannot see or change the provider's billing.

Every other external host named in backend code is listed in the same register with its cost class
(keyless, free with an optional key, owner-configured free tier, or reference link only).
`backend/tests/test_zero_spend.py` fails if a new host appears without an entry.

