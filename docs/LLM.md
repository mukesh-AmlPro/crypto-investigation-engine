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
