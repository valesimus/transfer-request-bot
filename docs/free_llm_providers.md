# Бесплатные нейросети (LLM API)

Собрано 07.10.2026 командой `python -m tools.free_llm_list` из списков на GitHub:
[mnfst/awesome-free-llm-apis](https://github.com/mnfst/awesome-free-llm-apis), [open-free-llm-api/awesome-freellm-apis](https://github.com/open-free-llm-api/awesome-freellm-apis), [public-apis](https://github.com/public-apis/public-apis).
Лимиты и модели меняются каждую неделю — перед подключением сверяйтесь со страницей провайдера.

## Как подключить к боту

1. Получите ключ по ссылке из таблицы и впишите его в `.env` (например `NVIDIA_API_KEY=...`).
2. Если провайдера ещё нет в `config.yaml` → `llm.providers`, добавьте блок:

```yaml
    - name: cerebras
      base_url: "https://api.cerebras.ai/v1"   # «Base URL» из таблицы
      model: "имя-модели"                       # из списка моделей ниже
      api_key_env: CEREBRAS_API_KEY
```

3. Проверьте: `python -m tools.llm_check` — кто отвечает и отдаёт ли JSON.

Бот перебирает провайдеров сверху вниз: первый ответивший и используется. Провайдеры без ключа в `.env` пропускаются молча.

⚠️ Бесплатные тарифы часто разрешают провайдеру сохранять запросы и учиться на них. Телефоны бот вырезает сам, остальной текст заявок уходит провайдеру.

## Провайдеры (29)

✅ — уже есть в `config.yaml`. Колонка «Ключ» — ссылка на страницу, где выдают ключ (обычно сначала попросит войти).
Ссылки проверены 07.10.2026: открываются 38 из 41, ⚠️ — не открылась при проверке.

| | Провайдер | Base URL | Ключ | Карта / проверка | Бесплатно | Моделей | Контекст |
|---|---|---|---|---|---|---|---|
| ✅ nvidia | NVIDIA NIM | `https://integrate.api.nvidia.com/v1` | [получить ключ](https://build.nvidia.com/explore/discover) | подтверждение телефона | постоянно бесплатно | 132 | 1M |
| ✅ openrouter | OpenRouter | `https://openrouter.ai/api/v1` | [получить ключ](https://openrouter.ai/keys) | регистрация | обновляемые кредиты (Free tier + $10 topup → 1K RPD) | 32 | 262K |
| ✅ kilo | Kilo Code | `https://api.kilo.ai/api/gateway` | [получить ключ](https://app.kilo.ai/profile) | не нужна · работает без ключа | постоянно бесплатно | 22 | 1M |
| ✅ gemini | Google Gemini | `https://generativelanguage.googleapis.com/v1beta` | [получить ключ](https://aistudio.google.com/app/apikey) | не нужна | постоянно бесплатно | 19 | 1M |
| ✅ mistral | Mistral AI | `https://api.mistral.ai/v1` | [получить ключ](https://console.mistral.ai/api-keys) | не нужна | постоянно бесплатно | 15 | 256K |
| ✅ ovh | OVHcloud AI Endpoints | `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1` | [получить ключ](https://www.ovhcloud.com/en/public-cloud/ai-endpoints/catalog/) | регистрация · работает без ключа | постоянно бесплатно | 15 | 262K |
| ✅ groq | Groq | `https://api.groq.com/openai/v1` | [получить ключ](https://console.groq.com/keys) | не нужна | постоянно бесплатно | 12 | 131K |
| ✅ zai | Z AI (Zhipu AI) | `https://api.z.ai/api/paas/v4` | [получить ключ](https://z.ai/manage-apikey/apikey-list) | не нужна | постоянно бесплатно | 8 | 200K |
|  | ModelScope | `https://api-inference.modelscope.cn/v1` | [получить ключ](https://modelscope.cn/my/myaccesstoken) | регистрация | постоянно бесплатно | 61 | 256K |
|  | Cloudflare Workers AI | `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run` | [получить ключ](https://dash.cloudflare.com/profile/api-tokens) | не нужна | постоянно бесплатно | 40 | 24K |
|  | OpenCode Zen | `https://opencode.ai/zen/v1` | [получить ключ](https://opencode.ai/auth) | регистрация | постоянно бесплатно | 33 | — |
|  | LLM7.io | `https://api.llm7.io/v1` | [получить ключ](https://token.llm7.io) ⚠️ у сайта ошибка сертификата — может не открыться | не нужна · работает без ключа | постоянно бесплатно | 21 | 128K |
|  | Ollama Cloud | `https://ollama.com/api` | [получить ключ](https://ollama.com/settings/keys) | регистрация | постоянно бесплатно | 17 | 1M |
|  | Cohere | `https://api.cohere.com/v2` | [получить ключ](https://dashboard.cohere.com/api-keys) | не нужна | постоянно бесплатно | 12 | 128K |
|  | Aion Labs | `https://api.aionlabs.ai/v1` | [получить ключ](https://www.aionlabs.ai/app/api-keys/) | регистрация | постоянно бесплатно | 11 | 128K |
|  | Hugging Face | `https://router.huggingface.co/v1` | [получить ключ](https://huggingface.co/settings/tokens) | не нужна | постоянно бесплатно | 9 | 128K |
|  | Cerebras | `https://api.cerebras.ai/v1` | [получить ключ](https://cloud.cerebras.ai/) | не нужна | постоянно бесплатно | 6 | — |
|  | Agnes AI | `https://apihub.agnes-ai.com/v1` | [получить ключ](https://platform.agnes-ai.com/settings/apiKeys) | регистрация | постоянно бесплатно | 5 | — |
|  | Alibaba Cloud Model Studio | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` | [получить ключ](https://bailian.console.alibabacloud.com/?apiKey=1) | регистрация | постоянно бесплатно | 5 | — |
|  | SambaNova | `https://api.sambanova.ai/v1` | [получить ключ](https://cloud.sambanova.ai/apis) | регистрация | постоянно бесплатно | 4 | — |
|  | SiliconFlow | `https://api.siliconflow.cn/v1` | [получить ключ](https://cloud.siliconflow.cn/account/ak) | регистрация | постоянно бесплатно | 3 | 128K |
|  | Cline | `—` | — | регистрация | постоянно бесплатно | 3 | — |
|  | Grok (xAI) | `https://api.x.ai/v1` | [получить ключ](https://console.x.ai/) | регистрация | постоянно бесплатно | 2 | — |
|  | Chutes.ai | `https://api.chutes.ai/v1` | [получить ключ](https://chutes.ai/) | регистрация | постоянно бесплатно | 2 | — |
|  | Glhf.chat | `https://glhf.chat/api/openai/v1` | [получить ключ](https://glhf.chat/) ⚠️ сайт не отвечает (522) | регистрация | постоянно бесплатно | 2 | — |
|  | AI21 Labs | `https://api.ai21.com/studio/v1` | [получить ключ](https://studio.ai21.com/account/api-key) | регистрация | постоянно бесплатно | 2 | — |
|  | DeepSeek | `https://api.deepseek.com/v1` | [получить ключ](https://platform.deepseek.com/api_keys) | регистрация | постоянно бесплатно | 2 | — |
|  | Nscale | `https://inference.api.nscale.com/v1` | [получить ключ](https://console.nscale.com/) | регистрация | постоянно бесплатно | 2 | — |
|  | Nebius | `https://api.studio.nebius.com/v1` | [получить ключ](https://studio.nebius.com/settings/api-keys) | регистрация | постоянно бесплатно | 1 | — |

## Модели и лимиты по провайдерам

### NVIDIA NIM

_Free with NVIDIA Developer Program membership. 100+ models. Rate-limited per model._

| Модель | Контекст | Лимит |
|---|---|---|
| `nvidia/nemotron-3-super-120b-a12b` | 1M | 40 RPM, 10,000 RPD |
| `nvidia/llama-3.1-nemotron-ultra-253b-v1` | 128K | 40 RPM, 10,000 RPD |
| `google/gemma-4-31b-it` | 262K | 40 RPM, 10,000 RPD |
| `mistralai/mistral-large-2-instruct` | 128K | 40 RPM, 10,000 RPD |
| `nvidia/nemotron-3-ultra-550b-a55b` | 1M | 40 RPM, 10,000 RPD |
| `openai/gpt-oss-20b` | 131K | 40 RPM, 10,000 RPD |

### OpenRouter

_17 free models (marked with `:free` suffix). OpenAI SDK-compatible. [^4]_

| Модель | Контекст | Лимит |
|---|---|---|
| `nvidia/nemotron-3-super-120b-a12b:free` | 262K | 20 RPM, 50 RPD |
| `cohere/north-mini-code:free` | 256K | 20 RPM, 50 RPD |
| `google/gemma-4-26b-a4b-it:free` | 262K | 20 RPM, 50 RPD |
| `google/gemma-4-31b-it:free` | 262K | 20 RPM, 50 RPD |
| `nvidia/nemotron-nano-9b-v2:free` | 128K | 20 RPM, 50 RPD |
| `nvidia/nemotron-nano-12b-v2-vl:free` | 128K | 20 RPM, 50 RPD |
| `poolside/laguna-s-2.1:free` | 262K | 20 RPM, 50 RPD |
| `poolside/laguna-xs-2.1:free` | 262K | 20 RPM, 50 RPD |
| `apodex/apodex-1.1-mini:free` | 262K | 20 RPM, 50 RPD |
| `inclusionai/ling-3.0-flash-sante:free` | 262K | 20 RPM, 50 RPD |
| `qwen/qwen3.8-27b:free` | 262K | 20 RPM, 50 RPD |
| `dots-studio/dots-3-note-preview:free` | 512K | 20 RPM, 50 RPD |
| `liquid/lfm-2.5-2.6b:free` | 64K | 20 RPM, 50 RPD |
| `nvidia/nemotron-3.5-lightning:free` | 1M | 20 RPM, 50 RPD |
| `thinkingmachines/inkling:free` | 1M | 20 RPM, 50 RPD |
| `nvidia/nemotron-3-ultra-550b-a55b:free` | 1M | 20 RPM, 50 RPD |

### Kilo Code

_Free models with no credit card and no API key required. `kilo-auto/free` auto-router dynamically routes to models in the free pool. [^5]_

| Модель | Контекст | Лимит |
|---|---|---|
| `nvidia/nemotron-3-ultra-550b-a55b:free` | 1M | 200 req/hr |
| `stepfun/step-3.7-flash:free` | 262K | 200 req/hr |
| `nvidia/nemotron-3-super-120b-a12b:free` | 262K | 200 req/hr |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | 256K | 200 req/hr |
| `poolside/laguna-s-2.1:free` | 262K | 200 req/hr |
| `poolside/laguna-xs-2.1:free` | 262K | 200 req/hr |
| `cohere/north-mini-code:free` | 256K | 200 req/hr |
| `openrouter/free` | Varies | 200 req/hr |
| `tencent/hy3:free` | 262K | 200 req/hr |
| `nvidia/nemotron-3.5-lightning:free` | 1M | 200 req/hr |
| `liquid/lfm-2.5-2.6b:free` | 64K | 200 req/hr |
| `kilo-auto/free` | 256K | 200 req/hr |
| `inclusionai/ling-3.1-flash` | 262K | 200 req/hr |
| `inclusionai/ling-3.0-flash-sante:free` | 262K | 200 req/hr |
| `apodex/apodex-1.1-mini:free` | 262K | 200 req/hr |
| `qwen/qwen3.8-27b:free` | 262K | 200 req/hr |
| `dots-studio/dots-3-note-preview:free` | 512K | 200 req/hr |

### Google Gemini

_Free tier, no credit card. Free-tier prompts may be used by Google to improve products. [^1]_

| Модель | Контекст | Лимит |
|---|---|---|
| `Gemini 3.8 Flash` | 1M | — |
| `Gemini 3.7 Flash` | 1M | — |
| `Gemini 3.6 Flash` | 1M | 15 RPM, 1,500 RPD |
| `Gemini 3.5 Flash` | 1M | 15 RPM, 1,500 RPD |
| `Gemini 3.5 Flash-Lite` | 1M | 30 RPM, 1,500 RPD |
| `Gemini 3.1 Flash-Lite` | 1M | 30 RPM, 1,500 RPD |
| `Gemini 2.5 Flash` | 1M | 15 RPM, 1,500 RPD |
| `Gemini 2.5 Flash-Lite` | 1M | 30 RPM, 1,500 RPD |
| `Gemini 2.5 Pro` | 1M | 5 RPM, 50 RPD |
| `Gemma 4 31B` | 256K | — |
| `Gemma 4 26B A4B` | 256K | — |

### Mistral AI

_Free mode, enabled by default, no credit card required. $10/month in API credits, and free-mode prompts may be used to train Mistral models unless you opt out. [^13]_

| Модель | Контекст | Лимит |
|---|---|---|
| `Mistral Medium 3.5 (128B)` | 256K | ~1 RPS, 500K TPM |
| `Mistral Small 4` | 256K | ~1 RPS, 500K TPM |
| `Mistral Large 3` | 256K | ~1 RPS, 500K TPM |
| `Ministral 3 8B` | 256K | ~1 RPS, 500K TPM |
| `Codestral` | 128K | ~1 RPS, 500K TPM |
| `Ministral 3 3B` | 256K | ~1 RPS, 500K TPM |
| `Ministral 3 14B` | 256K | ~1 RPS, 500K TPM |

### OVHcloud AI Endpoints

_Free anonymous tier (no API key, no signup): 2 RPM per IP per model. 20+ open-weight models hosted in EU. OpenAI SDK-compatible. [^7]_

| Модель | Контекст | Лимит |
|---|---|---|
| `Qwen3.5-397B-A17B` | 262K | 2 RPM (anonymous) |
| `gpt-oss-120b` | 128K | 2 RPM (anonymous) |
| `gpt-oss-20b` | 128K | 2 RPM (anonymous) |
| `Meta-Llama-3_3-70B-Instruct` | 131K | 2 RPM (anonymous) |
| `Qwen3.8-27B` | 262K | 2 RPM (anonymous) |
| `Qwen3.6-27B` | 262K | 2 RPM (anonymous) |
| `Qwen3.5-9B` | 262K | 2 RPM (anonymous) |
| `Qwen3-32B` | 131K | 2 RPM (anonymous) |
| `Qwen2.5-VL-72B-Instruct` | 32K | 2 RPM (anonymous) |
| `Mistral-Small-3.2-24B-Instruct` | 128K | 2 RPM (anonymous) |
| `Mistral-Nemo-Instruct-2407` | 128K | 2 RPM (anonymous) |

### Groq

_Free tier, no credit card. Ultra-fast LPU inference. [^2]_

| Модель | Контекст | Лимит |
|---|---|---|
| `openai/gpt-oss-120b` | 131K | 30 RPM, 1,000 RPD |
| `openai/gpt-oss-20b` | 131K | 30 RPM, 1,000 RPD |
| `qwen/qwen3.8-27b` | 131K | 30 RPM, 1,000 RPD |

### Z AI (Zhipu AI)

_Permanent free models, no credit card required. [^12]_

| Модель | Контекст | Лимит |
|---|---|---|
| `GLM-4.7-Flash` | 200K | 1 concurrent request |
| `GLM-4.5-Flash (retirement announced)` | 128K | 1 concurrent request |
| `GLM-4.6V-Flash` | 128K | 1 concurrent request |

### ModelScope

_Free API-Inference for registered users. Requires Alibaba Cloud account binding + real-name verification. [^6]_

| Модель | Контекст | Лимит |
|---|---|---|
| `Qwen/Qwen3.5-35B-A3B` | 256K | 2,000 RPD total; <=500 RPD/model (dynamic) |
| `Qwen/Qwen3.5-27B` | 256K | 2,000 RPD total; <=500 RPD/model (dynamic) |

### Cloudflare Workers AI

_10,000 Neurons/day free, no credit card required. 60+ models available on the free tier. [^11]_

| Модель | Контекст | Лимит |
|---|---|---|
| `@cf/meta/llama-3.3-70b-instruct-fp8-fast` | 24K | 10K neurons/day (shared) |
| `@cf/meta/llama-4-scout-17b-16e-instruct` | 131K | 10K neurons/day (shared) |
| `@cf/openai/gpt-oss-120b` | 128K | 10K neurons/day (shared) |
| `@cf/google/gemma-4-26b-a4b-it` | 256K | 10K neurons/day (shared) |
| `@cf/zai-org/glm-4.7-flash` | 131K | 10K neurons/day (shared) |
| `@cf/mistralai/mistral-small-3.1-24b-instruct` | 128K | 10K neurons/day (shared) |
| `@cf/deepseek-ai/deepseek-r1-distill-qwen-32b` | 80K | 10K neurons/day (shared) |

### LLM7.io

_API gateway with a free tier. Anonymous access needs no key and reaches the `turbo` models; a free token from token.llm7.io raises the rate and token limits but reaches the same models. [^10]_

| Модель | Контекст | Лимит |
|---|---|---|
| `gpt-oss:20b` | 128K | 60 RPM, 250 req/hr (free token) |
| `mistral-Nemo-Instruct-2407` | 128K | 60 RPM, 250 req/hr (free token) |
| `minimax-m2.7` | 180K | 60 RPM, 250 req/hr (free token) |
| `DeepSeek-V4-Flash-0731` | 400K | 60 RPM, 250 req/hr (free token) |

### Ollama Cloud

_Free tier with usage limits. 16 cloud model families from the Ollama library. OpenAI SDK-compatible via https://ollama.com/v1. [^3]_

| Модель | Контекст | Лимит |
|---|---|---|
| `deepseek-v4-pro` | 1M | Session/weekly limits (unpublished) |
| `deepseek-v4-flash` | 1M | Session/weekly limits (unpublished) |
| `minimax-m3` | 512K | Session/weekly limits (unpublished) |
| `kimi-k3` | 1M | Session/weekly limits (unpublished) |
| `gpt-oss:120b` | 128K | Session/weekly limits (unpublished) |
| `gpt-oss:20b` | 131K | Session/weekly limits (unpublished) |
| `nemotron-3-ultra` | 262K | Session/weekly limits (unpublished) |
| `mistral-large-3:675b` | 256K | Session/weekly limits (unpublished) |
| `qwen3.5:397b` | 256K | Session/weekly limits (unpublished) |

### Cohere

_Free "Trial" API key, no credit card. 1,000 API calls/month. Non-commercial use only._

| Модель | Контекст | Лимит |
|---|---|---|
| `Command A+ (218B)` | 128K | 20 RPM |
| `Command A (111B)` | 256K | 20 RPM |
| `Command R+` | 128K | 20 RPM |
| `Command R` | 128K | 20 RPM |
| `Command R7B` | 128K | 20 RPM |
| `Command A Reasoning` | 256K | 20 RPM |
| `Command A Translate` | 8K | 20 RPM |
| `Command A Vision` | 128K | 20 RPM |
| `Command R7B Arabic` | 128K | 20 RPM |
| `Aya Expanse 32B` | 128K | 20 RPM |
| `Aya Vision 32B` | 16K | 20 RPM |

### Aion Labs

_Permanent free tier, no credit card required. 15 RPM, 20K tokens/day. Specialized for roleplay and storytelling._

| Модель | Контекст | Лимит |
|---|---|---|
| `aion-labs/aion-2.0` | 128K | 15 RPM, 20K TPD |
| `aion-labs/aion-rp-llama-3.1-8b` | 32K | 15 RPM, 20K TPD |
| `aion-labs/aion-3.0` | 128K | 15 RPM, 20K TPD |
| `aion-labs/aion-3.0-mini` | 128K | 15 RPM, 20K TPD |

### Hugging Face

_$0.10/month in Inference Provider credits for free users (subject to change). Routes to Fireworks, Together, Hyperbolic, Nebius, Novita, DeepInfra and others. Thousands of models._

| Модель | Контекст | Лимит |
|---|---|---|
| `Meta-Llama-3.1-8B-Instruct` | 128K | Credit-metered |
| `gemma-3-4b-it` | 131K | Credit-metered |
| `phi-4` | 16K | Credit-metered |
| `Qwen2.5-Coder-7B-Instruct` | 131K | Credit-metered |
| `Qwen2.5-7B-Instruct` | 131K | Credit-metered |

### SiliconFlow

_Permanently free models, no credit card required. Identity verification required. 100+ models in the catalog, most of them paid. [^9]_

| Модель | Контекст | Лимит |
|---|---|---|
| `Qwen/Qwen3-8B` | 128K | 1,000 RPM, 50,000 TPM |

## Ещё из public-apis (раздел Machine Learning)

Не все из них бесплатны постоянно — смотрите условия на сайте.

| Сервис | Описание | Доступ |
|---|---|---|
| [AI Economics Tools](https://piszczek.pl/tools/api)  | Token cost, LLM energy, agent-hour and Proof-Adjusted Autonomy calculators by Michał Piszczek | No |
| [DeepAI](https://deepai.org/)  | Provides AI-powered APIs for text generation, image processing, and more | apiKey |
| [GoldBean](https://goldbean-api.xyz/docs) ⚠️ у сайта ошибка сертификата — может не открыться | OCR, Translation, NLP & ERNIE LLM via Baidu AI (free tier available) | apiKey |
| [MessengerX.io](https://messengerx.rtfd.io)  | A FREE API for developers to build and monetize personalized ML based chat apps | apiKey |
| [Modelfax](https://bytebrujo.github.io/modelfax/)  | LLM pricing, context windows and deprecation dates, schema-validated and updated daily | No |
| [Nonobench](https://www.nonobench.com/how-it-works)  | Open-source benchmark of how well LLMs solve nonogram puzzles | No |
| [onomeo](https://onomeo.com/docs)  | OpenAI-compatible, 47 LLMs, small check-in credits, strict limits, optional paid top-up, public beta | apiKey |
| [Requesty](https://docs.requesty.ai)  | OpenAI compatible LLM router for 600+ models, with a free tier for free models | apiKey |
| [Replicate](https://replicate.com/docs/reference/http)  | Run open-source AI models in the cloud including image generation, LLMs and audio models | apiKey |
| [Statlyte](https://statlyte.com/api)  | Live pricing, context windows and model ids for major LLM APIs | No |
| [Together AI](https://docs.together.ai/docs/quickstart)  | Fast inference API for open-source LLMs including Llama, Qwen, DeepSeek with a free tier | apiKey |
| [TokenRoute](https://tokenroute.app/docs/quickstart)  | One OpenAI-compatible endpoint for hundreds of LLMs, with a free tier and per-token pricing | apiKey |
| [Voxell Forge](https://voxell.ai/docs/#forge)  | OpenAI-compatible text embeddings API, free-forever model with no credit card required | apiKey |

