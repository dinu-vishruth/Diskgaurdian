# Model configuration

**Offline** is the default. No inference server is involved. A local intent matcher selects required diagnostics and deterministic templates explain their measured results. This also works if inference is unavailable. The transcript lives in the current tab. The application can resolve [follow-up references](assistant.md) using short-lived local context.

## Ollama

Install Ollama separately and install a tool-capable model locally. Start its loopback service. In Settings → AI & privacy choose Ollama, click **Find local models**, select an installed model and save. [Model discovery](https://docs.ollama.com/api/tags) calls `GET http://127.0.0.1:11434/api/tags` only. It filters obvious remote models and never pulls a model. Use a trusted local installation with cloud features disabled for offline operation. Model discovery alone cannot attest to another process's network behavior.

On chat, the adapter calls [Ollama’s chat endpoint](https://docs.ollama.com/api/chat) with streaming off, an output cap and a temperature. It can request a structured plan on an unsupported-tool 400 response if the remaining budget permits. Models with incompatible outputs safely fall back to local evidence. Keep the local server bound to loopback.

## Groq

Choose Groq and enter a compatible chat model ID and API key. Use the provider’s [tool use guidance](https://console.groq.com/docs/tool-use/overview) to choose a model. Set a monthly USD allowance and a conservative upper price per million tokens covering both input and output. Enable **Share aggregate diagnostics** and save. Cloud inference stays off without all of these settings and a key. Remove the key separately when switching away if desired. The key is Windows DPAPI protected in SQLite. It goes only in the authenticated HTTPS request header.

The endpoint is fixed at `https://api.groq.com/openai/v1/chat/completions`. A request contains model configuration, a fixed diagnostic catalog, the selected intent and aggregate observations. Raw questions, chat history, drive letters, filenames, paths, protected settings, private notes, file contents and API keys never appear in the model prompt. Numeric totals are still private metadata. Remote provider handling is outside this application's control.

Before each attempt the application reserves a conservative token estimate using encoded request length plus 448 units for framing and generation. Generation is capped at 192 tokens. A conservative reservation remains charged even if the call fails. UTC monthly reservations and provider-reported token counts are visible in History. The budget is an application estimate based on your rate, not a billing guarantee. Configure a limit at the provider as well. Requests stop on HTTP 429. Groq pauses further attempts across restarts for the numeric Retry-After interval bounded to 1–3,600 seconds, or 60 seconds if a usable interval is absent. Transport and server failures may retry within configured limits. No provider is silently switched to another inference service.

## Test a saved configuration

Open **AI assistant → Check saved model**. Check the box to allow a test, then choose **Test saved model**. A local check may load the selected model. A Groq check uses the encrypted credential and can incur charges. Requests share the normal retry, token and cloud limits. Keep the configured provider, model and consent unchanged while testing.

The probe sends a fixed synthetic task requesting one disk usage diagnostic. It supplies neither disk observations nor the chat transcript. A successful result means the selected adapter received a valid plan with the expected function. The test never runs that diagnostic. The UI shows the model, time, reported tokens and budget reservation. A valid reply cannot establish real investigation quality. If the request fails, check the saved key and model ID, local availability, rate limits and budget. An invalid plan or missing tool call can indicate an incompatible model.

## Limits and failure handling

Adjust iteration count, distinct tool count, tokens, inference timeout, tool timeout, retries and temperature under AI & privacy. The diagnostic catalog uses one typed `inspect` function. The application validates its name, allowed tool and integer result limit. It discards unknown fields and malformed plans by rejecting the response. Equivalent diagnostics run once. Tools operate on bounded metadata and aggregate local database queries. Responses exceeding a tool deadline are discarded. HTTPX uses network operation timeouts with an elapsed-time and byte check while consuming chat output. These are cooperative limits. They cannot preempt a stalled kernel operation. Budget failures or unavailable models result in an offline answer and a local trace.
