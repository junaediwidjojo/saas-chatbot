# SaaS Chatbot

A staged AI engineering learning project: build a customer-support chatbot for a **SaaS company**, with fictional committed examples and optional local business knowledge, one concept at a time.

Steps 01–06 are implemented with Python, FastAPI, a plain HTML/CSS/JavaScript frontend, and the official OpenAI SDK. Replies follow a validated contract and use retrieved passages from your selected knowledge file and product-manual PDFs, with source and page citations. A product photo can be attached; a vision model proposes which supported product it shows. The committed examples are fictional; your local dataset can describe your own SaaS. SQLite is used only as the retrieval index. Step 06 adds a local PostgreSQL database of fictional customers and orders, read through one tool, `get_order_status`, for the signed-in demo customer. The Git repository is hosted at [junaediwidjojo/saas-chatbot](https://github.com/junaediwidjojo/saas-chatbot).

## How we will build it

1. Ask to build a step, for example: **“Build step 01 for saas-chatbot.”**
2. Read that step's document and complete only its scope.
3. Explain the concepts and implementation choices as we build.
4. Verify its completion criteria, record commands and decisions, and update the table below.
5. Wait for your request before starting the next step.

The backend uses Python with FastAPI and pip. The frontend is served by the same backend, so no Node build or separate frontend server is required. LLM requests use the OpenAI SDK: Fireworks Chat Completions for DeepSeek, or the OpenAI Responses API when OpenAI is selected. Use fictional customer data throughout the learning project.

## Run locally

Python 3.11+ is required; this build was verified with Python 3.14.6. On this Mac, use Homebrew's Python explicitly: Xcode's Python is 3.9 and cannot install the pinned dependencies.

```sh
cd /Users/junaediwidjojo/HobbyProjects/saas-chatbot
/opt/homebrew/bin/python3.14 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-lock.txt
cp -n .env.example .env
```

Edit `.env` locally and configure Fireworks with DeepSeek-V4.1-Flash:

```dotenv
LLM_PROVIDER=fireworks
FIREWORKS_API_KEY=your-api-key-here
FIREWORKS_MODEL=accounts/fireworks/models/deepseek-v4p1-flash
```

Replace `your-api-key-here` with a key from [Fireworks API Keys](https://app.fireworks.ai/settings/users/api-keys). Keep the key in `.env`, which Git ignores. The backend sends requests to `https://api.fireworks.ai/inference/v1/chat/completions`; no additional SDK is required. Thinking is disabled (`reasoning_effort="none"`) so the 2,048-token budget is used for the final answer.

`cp -n` preserves an existing `.env`, so update its values manually if needed. To use OpenAI instead, set `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, and `OPENAI_MODEL` to a Responses API model you can access. A Codex or ChatGPT sign-in does not configure this application's API key.

```sh
.venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open [the chatbot](http://127.0.0.1:8000). API documentation is at [localhost:8000/docs](http://127.0.0.1:8000/docs). Restart the server after changing `.env`, prompt files, or mock knowledge; a shell environment variable takes precedence over the file. Stop the server with Ctrl+C.

These commands do not require activation. Using `.venv/bin/python` directly avoids a shell alias or function sending `python` to Xcode's interpreter even when the prompt shows `(.venv)`. For another machine, replace `/opt/homebrew/bin/python3.14` with the path to an installed Python 3.11+ interpreter. Check the environment with `.venv/bin/python --version` and `.venv/bin/python -m pip --version`; pip's path should be inside `.venv`.

Before starting chat, build the selected knowledge index:

```sh
.venv/bin/python -m app.ingest
```

This sends the selected knowledge chunks and manual pages to Fireworks for embeddings using `FIREWORKS_API_KEY`, and stores text/vectors locally in the ignored `.rag/` directory. After upgrading to Step 05, run it once: indexes from Step 04 are rejected until re-ingested. Run it again after knowledge edits; unchanged chunks reuse embeddings, changed chunks are updated, and removed chunks disappear. Restart the server after ingestion. For a separate fictional-only trial, use:

```sh
SAAS_KNOWLEDGE_FILE=knowledge/rag-example.md RAG_INDEX_FILE=.rag/example.sqlite3 .venv/bin/python -m app.ingest
SAAS_KNOWLEDGE_FILE=knowledge/rag-example.md RAG_INDEX_FILE=.rag/example.sqlite3 SAAS_NAME=DemoBuilder SAAS_BRAND_FILE= .venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The app loads without an index and shows setup feedback; chat returns a setup error until an index matching the selected source and embedding configuration is available. It never silently falls back to sending the whole file.

Without a key, the interface still loads and shows a setup message. Once configured, each Send calls your selected provider and may incur API usage charges. This is a local learning app, with no authentication or deployment setup.

`requirements.txt` pins direct runtime dependencies, `requirements-dev.txt` adds test dependencies, and `requirements-lock.txt` records the full tested environment. The setup above installs the full lock, including tests.

## Try it

For the DemoBuilder RAG fixture, ask “Apakah Gold punya fitur formulir?” and “Apa kebijakan refund langganan umum?” The first requires Gold inheritance plus Silver features; the second should acknowledge missing general refund information. For your local Jagel dataset, also try “Berapa harga paket Silver?”, “Bagaimana membuat ojek online?”, and “Apakah remote support gratis untuk Platinum?” Knowledge answers never read private records; order lookups (Step 06, below) use only the fictional order database. Prompt instructions and a valid schema do not guarantee factual correctness.

For Step 05, select **＋ Photo** and attach an image from [steps/05-sample-images/](steps/05-sample-images/), e.g. `tp58-labelled.png` with “Bagaimana cara menghubungkan Bluetooth printer ini?” (cited manual pages) or `printer-label-unreadable.png` (asks which model). Sending only a photo uses a default question.

The UI offers sample questions, Enter to send, Shift+Enter for new lines, and Clear chat. A failed request restores your question so you can retry. The visible transcript, recent history, and rolling summary stay in page memory. Each chat request sends the latest question, a summary of older discussion when available, and recent completed exchanges. Clear chat or refresh resets all three. Failed HTTP requests do not enter history; successful fallback and scope reminders do, exactly as displayed.

Before the next chat, the browser requests a summary update when history exceeds five completed exchanges, 16,000 characters, or an estimated 3,000 history tokens. The estimate is UTF-8 bytes divided by three, rounded up; it is a trigger heuristic, not the provider tokenizer, exact usage, or a hard total-context token limit. System instructions, SaaS knowledge, and the latest question are outside that estimate. Hard character/count limits still bound every request.

The backend summarizes the existing summary plus older exchanges, usually preserving the latest two exchanges verbatim (at least one). It returns the new summary, limited to 2,000 characters, and the unchanged recent messages. Only after this response is validated does the browser replace its summary and remove older pairs. The visible transcript remains intact. Recent chat history is capped at ten messages/16,000 characters, each message at 4,000 characters. The summary endpoint allows one extra completed exchange in transit (12 messages/24,000 characters) so nothing must be dropped before compaction.

A summary update makes one extra provider call, capped at 1,200 output tokens and 30 seconds. It runs only when needed. Invalid, refused, incomplete, or failed summary generation leaves local context and the draft intact; retry or Clear chat to continue. A successful compaction remains valid even if the subsequent chat fails, so retry uses that summary without duplicating messages. Summaries are lossy: important omissions or mistakes are possible, and ambiguous references should be clarified.

A direct API check:

```sh
curl http://127.0.0.1:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"What can you help me with?"}'
```

Successful replies follow this contract:

```json
{
  "intent": "unknown",
  "answer": "The demo knowledge does not include a refund policy. Please contact human support.",
  "requires_human": true,
  "confidence": null,
  "citation_ids": [],
  "citations": []
}
```

Factual `product`, `pricing`, and `policy` answers require nonempty `citation_ids`. The backend verifies every ID against the passages retrieved for that request, rejects duplicates/unknown IDs, and supplies `citations` metadata (title, section, document version) from the index. The UI displays these sources as text. Citation validation proves source identity, not factual entailment; the answer still needs review. Greetings, conversation recall, unknown answers, and unavailable account actions can have empty citations.

The UI displays `answer`, keeps the structured fields in page memory, and shows a human-support recommendation when `requires_human` is true. It does not contact anyone or perform account actions. Confidence is an optional, uncalibrated model estimate, never an authorization rule.

Input is limited to 4,000 characters. Each generation is capped at 2,048 tokens. Malformed, incomplete, or schema-invalid output gets one fresh retry, within a total 30-second budget. Persistent invalid output returns a validated `fallback` response with `requires_human=true`. Provider/network failures return readable HTTP errors with a `detail` string; automatic SDK retries remain disabled.

## How the current app works

```text
Browser (chat.js)
  → POST /chat with {"message": "..."}
  → FastAPI validates the message
  → Embed the question with recent user context and search the local SQLite vector index
  → Expand inherited-plan references within the context budget
  → OpenAI SDK sends instructions + selected passages + untrusted summary + recent exchanges + question
  → Provider generates JSON using a supplied schema
  → Backend validates types, fields, escalation rules, and citation IDs (one retry if invalid)
  → Browser displays answer as plain text and retains response metadata
```

- **Instructions:** the versioned prompt defines the assistant’s role, uncertainty, refusal, and action boundaries.
- **User message:** the customer's question is separate from those instructions.
- **Tokens:** models process chunks of text, not a fixed number of words. Input characters and output tokens have separate limits here.
- **Context window:** the maximum input/output context a model can handle. In this stage, context consists of instructions, selected evidence passages, the schema, a bounded summary, recent history, and the latest question; only the bounded recent history is sent, not necessarily the entire visible transcript.
- **Prompt design:** changing the instructions changes behavior, but cannot supply facts the application does not have.
- **Conversation history:** recent exchanges retain exact wording; a rolling summary carries older goals, preferences, references, unresolved questions, and corrections. The backend accepts only user/assistant pairs; system instructions always come from the server. Browser history and summaries are untrusted context, not proof of facts, identity, or completed actions. Durable storage remains Step 10.

Step 02 adds provider-enforced JSON schema output and strict Pydantic backend validation using `AssistantResponse`. Extra fields, incorrect types, empty answers, invalid intents, and out-of-range confidence are rejected. Account, action, unknown, refusal, and fallback intents must recommend human support. The validator checks structure and these rules; it cannot prove that model text is truthful or that the chosen intent is correct.

## Topic boundaries

The active prompt is `support-v8`; earlier prompt versions are preserved for comparison. Greetings and SaaS support questions are allowed. Unrelated code, mathematics, poems, and trivia use `out_of_scope`. The backend discards the model's answer and returns a fixed Indonesian scope reminder with `requires_human=false` and `confidence=null`. This uses the existing single generation on the normal path; no separate classifier call is added.

Mixed requests should answer only the product-related portion and decline the rest. Missing product facts still use `unknown` and recommend human support. Classification and mixed-answer compliance depend on the model; the fixed reply applies only when it selects `out_of_scope`. Restart the server to load the new prompt.

## Adjust the mock knowledge

The committed [knowledge/mock-saas.example.md](knowledge/mock-saas.example.md) supplies fictional features, prices, trial terms, cancellation instructions, and support hours. It intentionally omits refund terms, an SLA, and private customer records. Create your local copy without overwriting an existing file:

```sh
cp -n knowledge/mock-saas.example.md knowledge/mock-saas.md
```

Edit `knowledge/mock-saas.md` freely; Git ignores it. Your existing local file is preserved. Without a custom path setting, the app uses this local file if present and otherwise uses the committed example, so fresh checkouts work immediately.

For a different dataset, put it in the ignored `knowledge/local/` directory and set its path in your ignored `.env`:

```dotenv
SAAS_KNOWLEDGE_FILE=knowledge/local/my-saas.md
```

Relative paths resolve from the project root; absolute paths are also supported. An explicitly configured file must exist; a typo stops startup rather than silently loading the demo. Files elsewhere in the repository need their own ignore rules. Re-ingest and restart the server after changing the file or embedding settings. Knowledge is sent to your selected model provider, even though Git ignores the local file. Use `SAAS_NAME` for the displayed product name; set `SAAS_BRAND_FILE=prompts/local/brand.txt` for server-owned tone rules. The ignored `prompts/local/` directory keeps those custom rules local. Document facts belong in the knowledge file; communication rules should not be retrieved as evidence.

Edit [prompts/support-v7.txt](prompts/support-v7.txt) to experiment with behavior rules; create a new version and update the loader when changing the prompt version. [steps/02-examples.json](steps/02-examples.json) contains illustrative responses to compare with live replies, not claims about actual model answers.

## Step 03: first text RAG

- **Embeddings:** Fireworks `fireworks/qwen3-embedding-8b`, 512 dimensions by default, using the same Fireworks key. A separate client handles embeddings even if chat uses OpenAI. Qwen's query instruction prefix is applied to queries only. Returned vectors are normalized and dimensions checked.
- **Storage:** standard-library SQLite stores chunk text, normalized vectors, and source/model metadata. Retrieval scans the small index with exact cosine similarity; no vector extension, LangChain, or new runtime dependency is required.
- **Chunking:** Markdown heading paths, parent introductions, and paragraph-aware pieces up to 1,800 body characters. IDs remain stable for an unchanged path/heading/part; SHA-256 document versions change when content changes. Explicit plan inheritance links expand relevant plan evidence.
- **Retrieval:** search text contains the current question, up to two recent user messages, and a bounded summary excerpt. Previous assistant answers are not added to the search query. This is a simple heuristic, not a standalone-query rewriting model.
- **Budget:** top three similarity candidates (minimum cosine 0.30), expanded to at most six passages and 8,500 serialized context characters. A threshold is a retrieval heuristic, not calibrated confidence. Missing context should lead to abstention; similar text does not prove an answer exists.
- **Freshness:** changed source hashes, model/dimension changes, missing/corrupt indexes, or empty knowledge require re-ingestion. The app checks document freshness before retrieval; restart after rebuilding the index.
- **Scope:** text-only support knowledge; SQLite here is an index, not a customer database. No tools, account lookup, durable conversation store, or live business records were added.

Representative questions and expected sources are in [steps/03-retrieval-examples.json](steps/03-retrieval-examples.json). Inspect your selected index with:

```sh
.venv/bin/python -m app.evaluate_retrieval
```

The worksheet targets the local Jagel corpus; some questions do not apply to the smaller fictional fixture. Source recall is assessed separately from answer correctness and abstention. Compare retrieved-context size, answer quality, latency, and actual provider token usage against the former full-context baseline before claiming cost savings. For a very small file, metadata and retrieval overhead can outweigh savings.

Official references: [Fireworks embeddings](https://docs.fireworks.ai/guides/querying-embeddings-models), [Qwen3 embeddings](https://huggingface.co/Qwen/Qwen3-Embedding-8B), and [Python SQLite](https://docs.python.org/3/library/sqlite3.html).

## Verify

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m pip check
node --test tests/history.test.cjs
```

The backend checks exercise the real OpenAI SDK with simulated HTTP responses. They cover both provider paths, make no paid calls and ignore your `.env` and API key. Coverage includes requests with and without history, history roles/order/size limits, retry preservation, rolling summaries, failed/refused/invalid summary generation, summary input limits, blank/oversized input, missing keys, provider errors, timeouts, empty/incomplete replies, schema-invalid JSON, bounded recovery, refusals, and private-file access.

Browser verification covered the missing-key message and retry behavior, a simulated-provider round trip, and a live Fireworks refund question with a human-support recommendation. HTML-containing output stayed plain text, and Clear chat removed response metadata. Four live Step 02 API spot checks covered pricing, unknown refunds, missing orders, and unavailable cancellation. Use the [Step 02 examples and completion notes](steps/02-structured-instructions.md) to compare live model behavior with the contract; the [Step 01 baseline](steps/01-baseline.md) preserves the original stage’s observations.

The seven frontend tests run the actual chat script with a simulated DOM and provider responses. They cover compaction before chat, rolling updates, preservation on summary failure, chat retry after compaction, UTF-8 size triggers, reset behavior, citation text display, multipart photo sending, and photo history notes. They use Node’s built-in test runner; no frontend dependencies are installed.

## Files to read first

- `app/main.py` — retrieval, provider lifecycle, structured generation, and citation validation.
- `app/rag.py` — chunking, embedding configuration, SQLite ingestion, and cosine retrieval.
- `app/ingest.py` — repeatable local ingestion command.
- `app/schemas.py` — response contract, photo identification response, and validated fallback.
- `app/manuals.py` — product catalog validation, PDF page/table extraction, model-number mentions.
- `app/uploads.py` — photo type/size/dimension checks and metadata-stripping re-encode.
- `app/vision.py` — identification contract, catalog validation, and fixed uncertain-photo replies.
- `prompts/identify-v2.txt` — photo/screenshot identification rules.
- `app/memory.py` — shared memory limits, validation, size heuristic, and selection of older exchanges.
- `prompts/summarize-v1.txt` — summary update instructions.
- `prompts/support-v8.txt` — versioned behavior rules (v6 added manuals and photos, v7 screenshots, v8 the order tool).
- `app/orders.py` — order tool: argument validation, owner-scoped SQL, sanitized result.
- `app/tools.py` — tool registry, provider tool formats, and the dispatcher.
- `app/identity.py` — development-only customer sessions.
- `app/db.py`, `db/` — migrations, read-only role, and fictional seed data.
- `knowledge/mock-saas.example.md` — committed fictional example; `knowledge/mock-saas.md` is your ignored local copy.
- `app/static/index.html` — chat page structure.
- `app/static/chat.js` — send, render, clear, and retry behavior.
- `app/static/style.css` — responsive layout and visual styling.
- `tests/test_chat.py` — isolated SDK and API checks.
- `tests/test_orders.py` — order tool, identity, tool loop, and guard checks (plus live PostgreSQL checks when running).

Official references: [Fireworks OpenAI compatibility](https://docs.fireworks.ai/tools-sdks/openai-compatibility), [DeepSeek V4.1 Flash on Fireworks](https://fireworks.ai/models/deepseek-ai/deepseek-v4p1-flash), [OpenAI quickstart](https://developers.openai.com/api/docs/quickstart) and [text generation](https://developers.openai.com/api/docs/guides/text).

## Progress

| Step | Build guide | Status |
| --- | --- | --- |
| 01 | [Ordinary chatbot](steps/01-ordinary-chatbot.md) | Implemented; live UI connection verified during Step 02 |
| 02 | [Structured instructions and outputs](steps/02-structured-instructions.md) | Implemented; mock knowledge and validated replies |
| 03 | [First text RAG](steps/03-first-rag.md) | Implemented; fixture and custom knowledge verified |
| 04 | [Improve retrieval](steps/04-better-retrieval.md) | Complete |
| 05 | [Multimodal RAG](steps/05-multimodal-rag.md) | Complete; verified with fictional manuals and local Jagel guides (screenshots) |
| 06 | [Read-only database tools](steps/06-database-tools.md) | Complete; PostgreSQL order tool verified live with seeded customers. Next: Step 07 |
| 07 | [Controlled tools and authorization](steps/07-tool-boundaries.md) | Not started |
| 08 | [Combine RAG and tools](steps/08-rag-and-tools.md) | Not started |
| 09 | [Confirmed write actions](steps/09-confirmed-actions.md) | Not started |
| 10 | [Conversation memory](steps/10-conversation-memory.md) | Durable memory not started; rolling summaries + recent browser history available |
| 11 | [Evaluation and observability](steps/11-evaluation-and-observability.md) | Not started |

## Target capabilities

- Answer company-policy and product questions with citations.
- Read manuals and identify supported products from images.
- Retrieve a customer's own orders using controlled tools.
- Combine policy evidence with live data for return questions.
- Cancel eligible orders after explicit confirmation.
- Understand conversation follow-ups without mixing customer data.
- Measure retrieval quality, tool correctness, task completion, latency, and cost.

## Architecture we will grow toward

```text
Chat UI → Chat API → Orchestrator → LLM
                         ├── Retrieval → Knowledge and manuals
                         ├── Tools → Services → PostgreSQL
                         └── Memory → Conversation state

Across the system: validation, authorization, traces, and evaluation.
```

The step order follows the supplied learning plan. Authorization starts with the first database tool, and small verification examples accumulate from the first stage. Step 07 expands tool boundaries; step 11 turns those examples into a comprehensive evaluation system.

## Step 04: measured retrieval improvements

Vector, local BM25 keyword, and hybrid search are available. Optional Fireworks calls can rewrite the query or rerank candidates. All variants preserve original chunk metadata, citations, source checks, plan inheritance, and bounded evidence.

**The measured default is keyword-only for the current small Jagel corpus**, with rewriting/reranking disabled. It matched the other improved variants on section recall and the answer-screening rubric, with the lowest measured latency/cost. This is a small worksheet, not a guarantee for unseen questions or other knowledge files. Keyword search does not require a query embedding call; vector/hybrid do.

Configure `RAG_SEARCH_MODE=keyword|vector|hybrid`, `RAG_CANDIDATES=10`, `RAG_TOP_K=3`, `RAG_MAX_PASSAGES=6`, and `RAG_CONTEXT_CHARACTERS=8500`. Set `RAG_REWRITE=true` or `RAG_RERANK=true` for additional model calls. Defaults for both flags are false. Restart after edits; no re-ingestion is required.

Run `.venv/bin/python -m app.compare_retrieval --answers` for the full five-variant comparison. It writes the detailed ignored `.rag/retrieval-comparison.json`, with generated answers, token usage, cost estimates, and uncached timings. Without `--answers`, it measures retrieval only (optional rewriting/reranking still make model calls). `--rescore` checks saved results against the current worksheet without API calls.

Read [the aggregate results](steps/04-results.md) and [Step 04 implementation/limitations](steps/04-better-retrieval.md). A remaining driver-menu answer failure shows why retrieving the right source does not guarantee correct interpretation.

## Step 05: manuals and product photos

The committed fictional catalog in [knowledge/manuals/](knowledge/manuals/) has three PDF manuals (DemoPrint TP-58, DemoPrint TP-80, DemoScan BS-100) and one product without a manual (DemoCash CD-40). Ingestion indexes one chunk per PDF page, keeping page numbers and turning ruled tables into Markdown rows. Citations include the page.

`POST /chat/image` accepts one PNG, JPEG, or WebP photo (5 MB max) plus the usual chat state. The server checks the real bytes, strips metadata, and downscales the photo. It then asks the vision model to choose from the catalog only. The backend validates that choice:

- **Identified, with a manual:** retrieval uses only that model's manual pages, plus general knowledge.
- **Ambiguous:** the bot asks for the model label and gives no steps.
- **No manual, not supported, or unclear:** fixed replies.

Typing a model number such as “TP-80” in a text question applies the same manual filter.

The vision model defaults to the chat model (`deepseek-v4p1-flash` accepts images on Fireworks). Set `FIREWORKS_VISION_MODEL` or `OPENAI_VISION_MODEL` to change it, `SAAS_MANUALS_DIR` to use your own catalog folder, or `SAAS_MANUALS_DIR=` (empty) to disable manuals and photos. Re-ingest after any catalog or PDF change. Photos are sent to your provider and never stored.

See [Step 05 notes](steps/05-multimodal-rag.md) for concepts, live results, and limitations.

## Step 06: read-only order tool

Start the isolated local PostgreSQL (socket only, data in the ignored `.pgdata/`, about 15 MB of RAM), then apply migrations and fictional seed data. Both commands are safe to re-run:

```sh
./scripts/dev_postgres.sh init      # first time: creates .pgdata/ and starts it; later: ./scripts/dev_postgres.sh start
.venv/bin/python -m app.db migrate
.venv/bin/python -m app.db seed
```

Restart the server, choose a **Demo customer** at the top of the page, and ask “Pesanan ORD-1001 saya sudah sampai mana?”. Ayu owns ORD-1001, ORD-1002 (with a return request), and ORD-1005; Budi owns ORD-1003 and ORD-1004; Citra has none. Picking Budi and asking about ORD-1001 shows that guessing another customer's order number returns “not found”. Stop the database with `./scripts/dev_postgres.sh stop`.

The model sees one tool, `get_order_status(order_id)`, alongside the usual JSON schema. The customer is never a tool argument: the backend takes it from the server-side session cookie. The backend validates arguments, runs owner-scoped parameterized SQL as a SELECT-only, read-only role, and returns a sanitized result (no address, email, or phone). It allows at most 3 tool rounds of 3 calls. When no order was found because the order is missing, the customer is not signed in, or the database is down, the backend writes the reply itself. An answer that mentions an order number the backend did not check in that turn is rejected. Order lines under a reply come from the database, not the model. The demo-customer picker is a development identity, not authentication; Step 07 replaces it. Server-written replies follow the customer's language (Indonesian or English, detected in `app/language.py`), and the detected language is also stated to the model. See [Step 06 notes](steps/06-database-tools.md).
