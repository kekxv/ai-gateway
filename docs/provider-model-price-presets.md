# Provider model price presets

The console's provider-model price presets are maintained in
[`frontend/src/data/provider-model-price-presets.ts`](../frontend/src/data/provider-model-price-presets.ts).
They are public reference prices in USD per million tokens. Confirm the API model
ID and its billing unit before adding an alias; provider resellers may charge
different prices.

## Official sources checked on 2026-12-14

| Provider | Pricing | Model IDs / model details |
| --- | --- | --- |
| Anthropic | [Claude API pricing](https://platform.claude.com/docs/en/about-claude/pricing) | [Models overview](https://platform.claude.com/docs/en/models/overview), [model IDs and versions](https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions), [deprecations](https://platform.claude.com/docs/en/about-claude/model-deprecations) |
| Google | [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing) | Model IDs are listed alongside each model in the pricing page. |
| xAI | [API pricing](https://docs.x.ai/developers/pricing) | [Models](https://docs.x.ai/developers/models) |
| OpenAI | [API pricing](https://developers.openai.com/api/docs/pricing.md) | Model names and pricing modes are listed in the pricing page. |

## Verified rates

All figures below are USD per million tokens.

| Model | Input | Output | Cached input | Special pricing |
| --- | ---: | ---: | ---: | --- |
| Claude Fable 5.2 | $8 | $40 | $0.20 | 5m cache write $10; 1h cache write $16; Fast $16/$80; Batch $4/$20 |
| Claude Opus 5.5 | $4 | $20 | $0.20 | 5m write $5; 1h write $8; Fast $8/$40; Batch $2/$10 |
| Claude Sonnet 5.5 | $2 | $10 | $0.10 | 5m write $2.50; 1h write $4; Batch $1/$5 |
| Claude Haiku 5.5, prompt ≤100k | $0.10 | $0.50 | $0.01 | Above 100k: $0.50/$2.50/$0.05; 5m/1h writes $0.125/$0.20, or $0.625/$1 above 100k |
| Gemini 4 Carbon | $4 | $20 | $0.20 | Batch/Flex $2/$10; Priority $7.20/$36; 1M context |
| Gemini 4 Neon | $3 | $15 | $0.15 | Batch/Flex $1.50/$7.50; Priority $5.40/$27; 1M context |
| Gemini 4 Hydrogen | $1.50 | $7.50 | $0.075 | Batch/Flex $0.75/$3.75; Priority $2.70/$13.50; 1M context |
| Grok 4.7, prompt <200k | $2 | $6 | $0.50 | At ≥200k: $4/$12/$1; 500k context |
| Gemini 3.8 Flash, through 2026-12-31 | $0.75 | $3.75 | $0.075 | From 2027-01-01: $1.50/$7.50/$0.15 |

Anthropic reports cache writes as 5-minute and 1-hour lifetimes. The gateway's
token billing model uses its existing 30-minute and 12-hour cache-write buckets;
the Claude adapter maps those response counters to the corresponding short and
long buckets, and the preset fills both bucket prices. The additional-rate labels
retain Anthropic's actual lifetime names for display.

Google reports Gemini 4 implicit cache reads per million tokens; cache storage
may be charged separately. Gemini 4 has equal per-token rates throughout its
published 1M context window, so both short and long price fields are filled with
the same rates.

The `deprecated` preset category means an older model generation is superseded
by a newer generation in this preset list. It does not assert that a provider has
officially retired that model, and it does not remove its price-matching aliases.
The console can hide deprecated entries from manual selection while automatic
matching remains available.

## Updating the list

1. Check the provider's API pricing page and its API model ID page.
2. Record the source URL, checked date, context threshold, cache rates, and any
   mode-specific prices in this document and in the preset note.
3. Add or update aliases and literal-rate tests in
   `frontend/tests/provider-model-price-presets.spec.ts`; add a provider-model
   form test when a new mode or context tier is introduced.
4. Update `PROVIDER_MODEL_PRICE_PRESET_CHECKED_AT` after checking the listed
   sources.
