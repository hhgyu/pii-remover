# @pii-remover/backend

Self-built Docker image for the `pii-remover` detection backend. Wraps the
[`openai/privacy-filter`](https://huggingface.co/openai/privacy-filter) (OPF)
token-classification model behind a FastAPI HTTP API whose surface is
compatible with the **gh0stkey OPF HTTP API** (see
[ADR-0008](../../docs/ADR/0008-detection-backend-self-built-docker.md)).

- **License**: Apache-2.0 (this package's code) — same as the underlying OPF
  model and the project at large.
- **Status**: Phase 1 MVP — text only. Vision/multimodal redaction lands in
  Phase 6 (see [ADR-0009](../../docs/ADR/0009-vision-multimodal-v2.md)) and
  is **not** implemented here.

## Image variants

| Tag suffix       | Base                                | Weights           | First boot   | Image size |
| ---------------- | ----------------------------------- | ----------------- | ------------ | ---------- |
| (default)        | `python:3.11-slim`                  | Pre-baked         | ~10s         | ~5-6 GB    |
| `:latest-gpu`    | `nvidia/cuda:12.1.1-runtime`        | Pre-baked         | ~10s         | ~6-7 GB    |
| `:latest-slim`   | `python:3.11-slim`                  | Downloaded on boot | ~5-10 min   | ~500 MB    |

The corresponding Dockerfiles are `Dockerfile`, `Dockerfile.gpu`, and
`Dockerfile.slim`.

## Quick start (CPU, default)

```bash
bun run backend:up        # from the repo root
```

This resolves the host's token key first (see [Token key](#token-key)) and
writes it to `packages/backend/.env`, then runs `docker compose up -d`. To
build from source or watch the logs, run compose directly — the `.env` written
above is picked up automatically:

```bash
bun run backend:env       # once, to create packages/backend/.env
cd packages/backend
docker compose up --build
```

First build pre-downloads the OPF weights (~5 GB) into the image — expect
**5-10 minutes** on a typical home connection. Once the image is built,
subsequent `docker compose up` calls boot in seconds because the weights
live in the image and the HF cache volume is mounted across restarts.

When healthy, exercise the API:

```bash
curl -s http://localhost:8000/health
# {"ok":true,"version":"0.0.6","model":"openai/privacy-filter","device":"cpu","model_loaded":true}

curl -s -X POST http://localhost:8000/redact \
  -H 'content-type: application/json' \
  -d '{"text":"Email alice@example.com about the meeting."}'
# {"detections":[{"start":6,"end":23,"label":"private_email","score":0.99,"text":"alice@example.com"}],
#  "redacted_text":"Email [OPF:PRIVATE_EMAIL] about the meeting."}

curl -s -X POST http://localhost:8000/redact/text \
  -H 'content-type: application/json' \
  -d '{"text":"Call John Smith at +1-415-555-0142."}'
# Call [OPF:PRIVATE_PERSON] at [OPF:PRIVATE_PHONE].

curl -s -X POST http://localhost:8000/redact/batch \
  -H 'content-type: application/json' \
  -d '{"texts":["foo@bar.com","just plain text"]}'
```

## Windows native (no Docker)

Install Python 3.11 with the Windows `py` launcher, then run from the repo root:

```powershell
npm run backend:up:windows -- --host 127.0.0.1 --port 8000
```

Choose the inference runtime with `--variant`:

| Value | Runtime | Virtual environment |
| --- | --- | --- |
| `cpu` (default) | ONNX Runtime on CPU | `.venv` |
| `onnx-gpu` | ONNX Runtime on NVIDIA CUDA | `.venv-gpu` |
| `cuda-fp16` | PyTorch CUDA 12.8, original weights loaded as FP16, no ONNX Runtime | `.venv-torch-cuda` |

```powershell
npm run backend:up:windows -- --variant cuda-fp16 --auto-start
```

GPU variants require a compatible NVIDIA driver. Auto-start saves the variant
you chose. If another variant is already running on the same port, stop it
and rerun the command to switch the live server.

To prefer another pii-remover backend while keeping this backend as a fallback:

```powershell
npm run backend:up:windows -- --variant cpu --primary-url http://192.168.2.22:8000 --auto-start
```

Keep clients pointed at the **local** address. Stop and restart an already
running backend to apply the option. Without `--primary-url` or `PII_PRIMARY_URL`,
requests are handled locally. The remote must report a loaded model or a model
unloaded due to idleness before request content is forwarded. An idle model
reloads on demand. Dispatched requests are never retried.
Use only a trusted remote: it receives unmasked content and proxy credentials.

On macOS, optionally set `PII_MACOS_AWAKE_ON_AC=1` in the backend's environment
(or LaunchAgent). It holds a system sleep assertion on AC power during model
and proxy requests, including streaming. It does not keep the display awake
or override sleep when the lid closes.

The TypeScript launcher uses Bun (the repo's existing runtime). It creates
the selected virtual environment under `packages/backend`, installs its dependencies, and
starts detection and the LLM proxy at `http://127.0.0.1:8000`. No virtualenv
activation is needed. For the ONNX variants, first setup installs the ONNX exporter dependencies,
exports the Korean NER model to INT8 ONNX under `packages/backend/.cache`,
and downloads OPF weights. Both models must load successfully before the server
starts. Subsequent runs reuse the exported weights. `KNER_ONNX_PATH` can point
to an already exported Korean model instead. After setup,
use `--skip-install` to skip dependency installation. `cuda-fp16` downloads the
original model weights instead of exporting ONNX. `--port 8001` selects another
port and `--python-version 3.12` selects the Python version when creating the venv.
Stop with Ctrl+C.

### Windows login auto-start

Register automatic startup for the current Windows user:

```powershell
npm run backend:up:windows -- --host 127.0.0.1 --port 8000 --auto-start
```

This command installs dependencies, prepares and verifies both models, registers
a Startup folder entry, and starts the server immediately in the background.
The command checks `/health` until the server is ready, then returns; the terminal
can be closed. An already healthy server is reused.
At the next login, the server starts in a hidden window using `--skip-install`.
Repeating registration updates the existing entry with the new host and port.
Bun, Python, and the repository must remain at their registered locations.
Background runs append to `packages/backend/.cache/windows-backend-YYYY-MM-DD.log`.
Standard output, errors, server PID and launcher exit status are kept together.
The launcher retains the five most recent dated log files and leaves older
`windows-startup.log` files from previous versions untouched.
To register auto-start but run in the current terminal for debugging:

```powershell
npm run backend:up:windows -- --host 127.0.0.1 --port 8000 --auto-start --foreground
```

Without `--auto-start`, execution stays in the foreground as before. Ctrl+C stops
a foreground server. `--remove-auto-start` unregisters future login startup and
does not stop a background server that is already running.
The token key is reused from the persistent host key file. A shell-only key is
saved there when no host key exists; a conflicting key prevents registration.
Model environment overrides needed at login must be configured as persistent
Windows user environment variables.

Remove automatic startup:

```powershell
npm run backend:up:windows -- --remove-auto-start
```

Removal skips installation and model loading, and is safe to repeat. It removes
only this project's login entry; an already running server continues running.
The registration is for the current user and does not require administrator
rights. Keep the checkout available for the registered script to run.

Token keys are resolved from `PII_REMOVER_TOKEN_KEY`, then the host's
`~/.config/pii-remover/key`. If neither exists, the script adopts the existing
`packages/backend/.env` token key or generates a random 32-byte secret, saving
it to the host key file for reuse by the TypeScript hooks. Key values are never
printed. An explicit environment key must also be set for any separately
launched host hook.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Check `model_loaded: true`; an HTTP response alone does not confirm model loading.
The provider paths are the same as Docker (see below). This script uses CPU;
native GPU dependencies are not installed. Image OCR additionally requires a
local Tesseract installation.

## GPU variant

```bash
cd packages/backend
docker compose -f docker-compose.gpu.yml up --build
```

Requires a host with the NVIDIA Container Toolkit installed and a CUDA
12.1-compatible driver.

## LLM proxy (same port)

This service also hosts the local LLM proxy (ADR-0004), so `docker compose up`
brings up detection **and** the masking proxy as one container on one port.
Providers are selected by path prefix:

| Client sends to | Forwarded to | Body |
| --- | --- | --- |
| `POST /anthropic/v1/messages` | `api.anthropic.com/v1/messages` | masked / restored |
| `POST /openai/v1/chat/completions` | `api.openai.com/v1/chat/completions` | masked / restored |
| `POST /openai/v1/responses` | `api.openai.com/v1/responses` | masked / restored |
| `POST /codex/v1/responses` | `api.openai.com/v1/responses` | masked / restored |
| `/anthropic/api/*`, other `/openai/*` (e.g. `/openai/v1/responses/resp_123`), other `/codex/*` | same host | relayed untouched |

`/openai/v1/responses` and `/codex/v1/responses` carry the same OpenAI
Responses API body — OpenCode's built-in OpenAI provider posts to the first,
Codex CLI to the second — and share the same masking/restoration logic,
while keeping separate upstream identity and route `provider` (`openai` vs
`codex`). That split matches the TypeScript proxy's route shape and the
generated test vectors, which retain both columns — but this backend emits
no audit records today, so `provider` here is parity metadata, not an
audited identity. Only that exact path is masked; child paths like
`/openai/v1/responses/resp_123` pass through untouched.

Point your client at it:

```bash
export ANTHROPIC_BASE_URL=http://localhost:8000/anthropic/v1
export OPENAI_API_BASE=http://localhost:8000/openai/v1
```

Streaming works: tokens split across SSE deltas are buffered and reassembled
before restoration, so the client never sees a half-token.

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `PII_PROXY_ENABLED` | `0` | Master switch. **Off by default** — this image also ships as a standalone shared detection backend, and enabling an outbound proxy there would start relaying callers' API keys. The bundled compose sets it to `1`. |
| `PII_REMOVER_TOKEN_KEY` | (auto-injected) | Secret the token HMAC is derived from. Must match the host-side hook's key — see [Token key](#token-key). |
| `PII_PROXY_ANTHROPIC_UPSTREAM` | `https://api.anthropic.com` | Upstream override |
| `PII_PROXY_OPENAI_UPSTREAM` | `https://api.openai.com` | Upstream override |
| `PII_PROXY_CODEX_UPSTREAM` | `https://api.openai.com` | Upstream override |
| `PII_PROXY_BUFFER_WINDOW` | `64` | SSE token-boundary lookback |
| `PII_PROXY_TIMEOUT_SECONDS` | `600` | Upstream timeout; LLM streams run for minutes |
| `PII_PROXY_EXCLUDED_CATEGORIES` | (unset) | Comma-separated categories the proxy sends **unmasked**. Unset = mask everything detected. See [Excluding a category](#excluding-a-category-from-masking). |

### Excluding a category from masking

Some categories are noise in a given deployment — a team whose prompts are full
of internal URLs gets `private_url` tokens on every request and the model loses
the paths it needs to reason about. `PII_PROXY_EXCLUDED_CATEGORIES` opts out per
category:

```yaml
environment:
  PII_PROXY_EXCLUDED_CATEGORIES: "private_url"
```

Or, without editing compose, in `packages/backend/.env`:

```dotenv
PII_PROXY_EXCLUDED_CATEGORIES=private_url
```

Scope: this narrows **only what the proxy rewrites on the wire**. `/redact` and
the host-side hook's fail-closed gate still see every detection, so an excluded
category still counts as PII for the block/allow decision — it is simply sent
through in the clear.

Values are the `/redact` labels: `private_person`, `private_email`,
`private_phone`, `private_address`, `account_number`, `private_date`,
`private_url`, `secret`, `rrn`, `biz_num`, `card`. Unknown names are ignored,
and an unset or empty value excludes nothing — a typo can never silently widen
what reaches the LLM.

> **Adjacent PII is still masked.** OPF often emits one wide `private_url` span
> that swallows a trailing email. The exclusion is applied before overlapping
> spans are merged, so the narrower `private_email` detection survives and is
> still tokenised. Verified by
> `tests/test_proxy_api.py::test_exclusion_does_not_leak_spans_swallowed_by_the_excluded_span`.

#### …versus `OPF_DISABLED_CATEGORIES`

Two variables switch a category off, at different depths. Reach for the proxy
one unless you specifically want detection itself to stop.

| | `PII_PROXY_EXCLUDED_CATEGORIES` | `OPF_DISABLED_CATEGORIES` |
| --- | --- | --- |
| Acts on | What the proxy rewrites on the wire | Detection itself |
| `/redact` response | Still reports the category | Never reports it |
| Hook's fail-closed gate | Still blocks on it | Stops seeing it |
| Unknown name | Ignored (excludes nothing) | Fails startup |

The proxy variable keeps the category classified as PII and only declines to
tokenise it, so the fail-closed gate is unaffected. `OPF_DISABLED_CATEGORIES`
removes the detection outright — the right tool when a category is a pure false
positive generator for you (and the reason `/redact` consumers such as image
redaction stop paying for it), and the wrong one when you still want the gate to
know that PII is present.

Neither is the way to keep public URLs readable: `private_url` already leaves
public links alone. See [Which URLs count as PII](#which-urls-count-as-pii).

### Two things that will bite you

**Know what the published port exposes.** The bundled compose publishes
`8000:8000`, i.e. on every interface. That was fine when this image only did
detection; with `PII_PROXY_ENABLED=1` the same port also relays the caller's
`Authorization` header upstream and serves PII vaults whose `X-PII-Session`
header is *not* authenticated — any caller that reaches the port can name any
session and read that vault back. There is no auth in front of it.

On a machine that is not alone on a trusted network, pick one:

```yaml
ports:
  - "127.0.0.1:8000:8000"   # single-user workstation: proxy stays local
```

```yaml
environment:
  PII_PROXY_ENABLED: "0"    # shared server: detection only, as before
```

**Don't start this container with a bare `docker compose up`.** See
[Token key](#token-key) — without the host's key injected, the container mints
one of its own and every token it produces is unrestorable on the host.

## Token key

Tokens are `HMAC(key, category + text)`, so the key decides the token. The
TypeScript hook running on the host and this container must derive the same key
or neither can restore the other's tokens.

Both sides resolve the key the same way — `PII_REMOVER_TOKEN_KEY` env var, then
`~/.config/pii-remover/key`, then generate-and-persist. The trap is that the
container's filesystem is its own: left to itself it generates a *different*
key, which no host process holds and which dies with the container.

So the host's key is injected instead, automatically, on both start paths:

| Start path | How the key gets in |
| --- | --- |
| `bun run backend:up` / `bun run backend:env` | `scripts/ensure-backend-env.ts` writes `PII_REMOVER_TOKEN_KEY` into `packages/backend/.env`, which compose interpolates |
| `backend.auto_start: true` ([ADR-0019](../../docs/ADR/0019-backend-auto-start-and-idle-unload.md)) | injected straight into the `docker compose up -d` child environment |

Both reuse an already-set `PII_REMOVER_TOKEN_KEY` and are idempotent, so an
explicit key — a shared team key, a secrets manager — always wins.

`packages/backend/.env` holds a plaintext secret. It is gitignored; keep it
that way.

## HTTP API

All endpoints accept and return `application/json` unless noted otherwise.

### `GET /health`

```json
{
  "ok": true,
  "version": "0.0.6",
  "model": "openai/privacy-filter",
  "device": "cpu",
  "model_loaded": true
}
```

`model_loaded` is `false` between container start and weight load completion.
Docker `HEALTHCHECK` uses this endpoint; the `start_period` is set to 120s
for the prebuilt images and 900s for `:slim` so the first download doesn't
trip the restart policy.

### `POST /warmup`

Forces a synchronous lazy-reload of the OPF runner (and the Korean NER
runner when configured). Designed for the TypeScript core's auto-start
flow ([ADR-0019](../../docs/ADR/0019-backend-auto-start-and-idle-unload.md)):
when the container is up but the model has been idle-unloaded, the
client calls `/warmup` with a generous timeout so the user's first
`/redact` hits a warm model.

Idempotent — already-loaded runners return immediately. `/warmup` **does**
bump the idle timer (unlike `/health`), so the model it just loaded survives
a full idle window instead of being unloaded on the monitor's next tick.

Response (success):
```json
{
  "ok": true,
  "model_loaded": true,
  "korean_ner_loaded": true,
  "elapsed_ms": 1342.8,
  "warnings": []
}
```

Korean NER failures are non-fatal — `/redact` falls through to OPF +
regex without it. The failure is reported via `warnings`:
```json
{
  "ok": true,
  "model_loaded": true,
  "korean_ner_loaded": false,
  "elapsed_ms": 850.1,
  "warnings": ["korean_ner_load_failed: <reason>"]
}
```

OPF load failures map to `503`:
```json
{ "detail": "OPF load failed: <reason>" }
```

### `POST /redact`

Request:
```json
{ "text": "Email alice@example.com about the meeting." }
```

Response:
```json
{
  "detections": [
    { "start": 6, "end": 23, "label": "private_email", "score": 0.99, "text": "alice@example.com" }
  ],
  "redacted_text": "Email [OPF:PRIVATE_EMAIL] about the meeting."
}
```

`label` is one of the eight OPF categories (see
[ADR-0010](../../docs/ADR/0010-pii-categories-opf-plus-korean.md)):
`account_number`, `private_address`, `private_email`, `private_person`,
`private_phone`, `private_url`, `private_date`, `secret`.

> The `redacted_text` placeholders use a stateless `[OPF:<LABEL>]` form. The
> TypeScript core (see ADR-0002) is responsible for promoting them to the
> reversible `__OPF_<CATEGORY>_<INDEX>__` form against a vault.

### `POST /redact/text`

Same input as `/redact`; returns the redacted body as `text/plain`. Useful
for shell pipelines.

### `POST /redact/batch`

Request:
```json
{ "texts": ["foo@bar.com", "plain text"] }
```

Response:
```json
{
  "results": [
    { "detections": [ ... ], "redacted_text": "[OPF:PRIVATE_EMAIL]" },
    { "detections": [], "redacted_text": "plain text" }
  ]
}
```

The batch size is capped by `OPF_BATCH_MAX` (default `32`); over-sized
requests return `413`.

## Configuration

All settings are environment variables consumed by `server.config.Settings`:

| Variable             | Default                | Purpose                                  |
| -------------------- | ---------------------- | ---------------------------------------- |
| `OPF_DEVICE`         | `cpu`                  | `cpu` \| `cuda` \| `mps`                 |
| `OPF_HOST`           | `0.0.0.0`              | Uvicorn bind address                     |
| `OPF_PORT`           | `8000`                 | Uvicorn bind port                        |
| `OPF_MODEL_ID`       | `openai/privacy-filter`| HuggingFace model id                     |
| `OPF_MODEL_REVISION` | (unset)                | Pin a specific HF revision/hash          |
| `OPF_HF_CACHE_DIR`   | (unset)                | Override HF cache dir                    |
| `OPF_BATCH_MAX`      | `32`                   | Max texts per `/redact/batch` request    |
| `OPF_LOG_LEVEL`      | `info`                 | uvicorn / app log level                  |
| `OPF_DISABLED_CATEGORIES` | (unset)           | Comma-separated categories to drop from detection entirely, e.g. `private_url`. An unknown name fails startup rather than silently detecting nothing. Deeper than `PII_PROXY_EXCLUDED_CATEGORIES` — compare them [here](#versus-opf_disabled_categories). |
| `PII_URL_POLICY`     | `heuristic`            | `heuristic` \| `strict` — see below      |
| `PII_PRIVATE_URL_HOSTS` | (unset)             | Comma-separated extra hosts to treat as private, e.g. `acme.com,git.acme.io`. Subdomains included; `*.acme.com` and `.acme.com` also accepted. |

### Which URLs count as PII

The OPF model labels ordinary public links — GitHub repositories, package
registries, documentation — as `private_url`, sometimes at a confidence as low
as 0.15. Masking those breaks the assistant: it is handed `[OPF:PRIVATE_URL]`
instead of the page it was asked to read.

`private_url` means *private* URL, and privacy is not a property of how famous
a domain is — it is whether a stranger can open the link. Under the default
`heuristic` policy a URL is masked only when one of these holds:

- **it carries a credential** — `https://user:pass@host/…`, or a query
  parameter like `token`, `api_key`, `secret`, `sig`, `X-Amz-Signature`
  (a presigned S3 link is on a very public domain and still private);
- **its host is not on the public internet** — an IP literal, a single-label
  host (`http://jenkins/job/…`), `localhost`, an `.internal` / `.corp` / `.lan`
  suffix, or a tunnel (`*.ngrok-free.app`, `*.trycloudflare.com`);
- **its host names a tenant workspace** — `*.atlassian.net`,
  `*.sharepoint.com`, `*.okta.com`, `docs.google.com`, `notion.so` and friends,
  where the content behind the link needs an account.

Everything else passes through untouched.

The trade-off is explicit: an internal URL on an ordinary public-looking domain
(`https://admin.acme.com/users/1234`) is **not** masked by default, because
nothing about it looks non-public from the outside. Add such domains with
`PII_PRIVATE_URL_HOSTS=acme.com`, or set `PII_URL_POLICY=strict` to mask every
URL as before. The rules live in `server/detection_policy.py`, mirrored in
`packages/core/src/detector/url-policy.ts` and pinned by
`tests/fixtures/url-policy.json`.

## Local development

```bash
cd packages/backend
python -m venv .venv
. .venv/Scripts/activate   # PowerShell on Windows: . .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest                    # unit tests use a mocked OPF runner (no downloads)
ruff check .
mypy server
```

The tests never download the real model — a regex-based `FakeOpfRunner`
covers the API plumbing. The real weight download only happens during a
Docker build or the first run of a `:slim` container.

## Release / CI

Multi-arch builds and GHCR pushes are wired up in
[`.github/workflows/backend-build.yml`](../../.github/workflows/backend-build.yml).
The workflow:

- triggers on `push` to `main` and on `v*` tags;
- builds `linux/amd64` + `linux/arm64`;
- caches the HuggingFace download via `actions/cache`;
- pushes to `ghcr.io/<owner>/pii-remover-backend`.

Replace the `hhgyu` placeholder in `docker-compose.yml` and
`docker-compose.gpu.yml` with the actual GHCR org once it is allocated.

## Why not use `gh0stkey/opf-privacy-filter` directly?

Short version: supply-chain control, license clarity, and patch freedom.
The long answer lives in [ADR-0008](../../docs/ADR/0008-detection-backend-self-built-docker.md).
We do, however, intentionally remain **API-compatible** with that image so
the two are drop-in interchangeable for operators.

## Phase 6 (vision) is out of scope here

Image redaction (`/redact/image`, OCR + Pillow boxing) is tracked under
Phase 6 / ADR-0009 and lives behind a future feature flag. This package
intentionally ships text-only.

## Related ADRs

- [ADR-0002](../../docs/ADR/0002-token-format-opf-underscore.md) — token format `__OPF_<CATEGORY>_<INDEX>__`
- [ADR-0005](../../docs/ADR/0005-backend-strategy-trust-tiers.md) — backend trust tiers
- [ADR-0008](../../docs/ADR/0008-detection-backend-self-built-docker.md) — self-built Docker (this package's charter)
- [ADR-0010](../../docs/ADR/0010-pii-categories-opf-plus-korean.md) — PII category taxonomy
