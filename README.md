# AgenteComparadorDeOfertas · AI flight-offer comparison agent

An AI agent that takes a travel request in natural language, queries three simulated travel agencies in parallel, compares their offers and recommends the best one, explaining why. The language model decides what to do and writes the answer; plain Python searches, converts prices, filters and **checks that the recommendation really is the best offer**.

> *"I want to fly from Madrid to Rome from 10 to 14 March 2027, two people, 500 euros max."*
> → The agent asks the three agencies, converts every price to a total in euros, keeps the offers within budget and recommends the cheapest one, naming the agency, airline, schedule and price. Follow-up questions such as *"Does the second one include luggage?"* work within the same conversation.

Full documentation (in Spanish) is in [`docs/`](docs/).

## Architecture

![Architecture](docs/img/arquitectura.png)

- **Three simulated agencies** (ViajaYa, TravelPlus, MundoTour): independent FastAPI services, each with its own response format: total price in EUR, USD per person in English, or euro cents with `dd/mm/yyyy` dates. The agent has to normalise them before comparing.
- **The agent** (FastAPI, `POST /chat`): a hand-written agent loop over the Azure OpenAI Responses API with function calling and Structured Outputs. No agent framework: with two tools, an explicit loop is easier to read, test and debug.
- **Azure**: four Azure Container Apps (only the agent is reachable from the internet), Azure Container Registry, Application Insights, all provisioned with Terraform and deployed by an Azure DevOps pipeline.

## Design decisions

| Decision | Why |
| --- | --- |
| **The model decides, the code calculates** | Prices, currency conversion, budget filters and sorting are done in Python, so they are exact and testable. The model only chooses tools and writes the reply. |
| **Recommendation verification** | The model declares its criterion (cheapest, cheapest direct flight…). The code computes the best offer under that criterion from all valid offers and returns `es_la_mejor` plus the price difference. Every recommendation can be checked. |
| **Invented offers are discarded** | Only offers that actually came from an agency can be returned; prices always come from the agencies, never from the model's text. |
| **Short references instead of long ids** | The model was copying long, almost identical ids wrongly. It now sees short references (`VY-3fa9c1`) that the code maps back to real ids. |
| **Stateless server** | The client sends the conversation history, and offer ids encode the search itself. The system behaves the same with one or several replicas and after restarts. |
| **Fault tolerance** | The three agencies are queried in parallel with timeouts and one retry. If one fails, the agent carries on with the others and says so. |
| **Deterministic simulated market** | The same search always returns the same offers, so tests and evaluations are reproducible. |

## Evaluation

Unit tests check the code with a mocked model; the **evaluation checks the decisions of the real model**. 49 test conversations cover 23 behaviours in five groups: recommendations, follow-up questions, missing data, out-of-scope requests and prompt injection, and robustness (an agency down, typos, informal language).

| | Result |
| --- | --- |
| Model selection (same prompt) | gpt-4.1-mini **66 %** vs gpt-5-mini **87 %**. gpt-5-mini was chosen: more accurate, cheaper and faster |
| After diagnosing failures and fixing code and prompt | **98 %** (48/49); best offer recommended in 24/24 cases |
| Cost of a full evaluation run | ~0.14 USD |
| Cost per conversation in Azure | ~0.003 USD (measured in Application Insights) |

The evaluation runs as a pipeline stage: **if the agent scores below 90 %, it is not deployed**. The full story — failures found, wrong first hypotheses and fixes — is in [`docs/02_evaluacion_y_correcciones.md`](docs/02_evaluacion_y_correcciones.md).

## Deployment and operations

- **Terraform** (`infra/terraform`): 17 resources, remote state with locking and versioning.
- **Container Apps** scaling to zero; agencies with internal ingress only; images pulled with a managed identity (AcrPull), no passwords.
- **Azure DevOps pipeline** (`azure-pipelines.yml`): Changes → Test (ruff + pytest) → Build → Evaluate (≥ 90 %) → Deploy. It authenticates to Azure with OIDC federation (no secrets) and skips the code stages when only the infrastructure changes.
- **Application Insights**: request traces, calls to the agencies and to the model, and custom metrics (tokens, cost, latency, model calls, verified recommendations), with a dashboard and three e-mail alerts.
- **Streamlit chat UI** (`interfaz/`) for demos.

## Tech stack

Python 3.13 · FastAPI · Pydantic · httpx · Azure OpenAI (gpt-5-mini, Responses API) · pytest · ruff · Docker · Terraform · Azure Container Apps · Azure Container Registry · Application Insights · Azure DevOps · Streamlit

## Project structure

| Folder | Contents |
| --- | --- |
| `agencias/viajaya`, `agencias/travelplus`, `agencias/mundotour` | Simulated agency APIs: `GET /ofertas`, `GET /ofertas/{id}`, `GET /health` |
| `agencias/mercado_comun` | Shared simulated market: flights, prices and self-contained ids |
| `agente/app` | Agent API: `POST /chat`, `GET /health`, agent loop, tools, normalisation, prompts |
| `agente/tests` | 67 tests with a mocked model (12 more per agency) |
| `agente/evaluacion` | Test conversations and evaluation script with the real model |
| `infra` | Terraform and image build script |
| `interfaz` | Streamlit chat interface |
| `docs` | Design, evaluation and deployment write-ups (Spanish) |

Each API follows the same layered structure:

```
app/
├── main.py            creates the FastAPI app and includes the routers
├── core/config.py     configuration
├── routers/           HTTP endpoints
├── schemas/           Pydantic models
├── services/          business logic and validation
└── repositories/      data access and calls to other services
tests/
```

## Running locally

**Setup** (once, from the project root, PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt -r agencias\viajaya\requirements.txt -r agente\requirements.txt
```

**Agencies**, each in its own terminal (ports 8001, 8002 and 8003; docs at `http://localhost:<port>/docs`):

```powershell
cd agencias\viajaya;    uvicorn app.main:app --port 8001
cd agencias\travelplus; uvicorn app.main:app --port 8002
cd agencias\mundotour;  uvicorn app.main:app --port 8003
```

**Agent**: copy `agente\.env.example` to `agente\.env` and fill in your Azure OpenAI endpoint, key and deployment, plus your own `API_KEY_AGENTE` (generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`). Then:

```powershell
cd agente
pytest
uvicorn app.main:app --port 8000 --reload
```

Open `http://localhost:8000/docs`, click **Authorize**, paste your `API_KEY_AGENTE` and try `POST /chat` with:

```json
{"mensaje": "Quiero ir de Madrid a Roma del 10 al 14 de marzo de 2027, somos 2, máximo 500 euros"}
```

To continue the conversation, send the `historial` field of the response back with the next message.

**Chat UI**:

```powershell
pip install -r interfaz/requirements.txt
Copy-Item interfaz\.env.example interfaz\.env   # fill in URL_AGENTE and API_KEY_AGENTE
streamlit run interfaz/app.py                   # http://localhost:8501
```

**Containers** (all four services, connected by name as in Azure): `docker-compose.yml` works with Docker or with Rancher Desktop (`nerdctl compose up --build`).

**Evaluation** (real model, agencies started automatically):

```powershell
cd agente
python -m evaluacion.evaluar gpt-5-mini
```

## Deploying to Azure

Step by step, decisions and problems found are in [`docs/04_despliegue_en_azure.md`](docs/04_despliegue_en_azure.md). In short:

```powershell
terraform -chdir=infra\terraform init
terraform -chdir=infra\terraform apply                         # first apply with a public test image
.\infra\scripts\construir_imagenes.ps1 -Acr <acr-name> -Tag 1  # build the images in Azure
terraform -chdir=infra\terraform apply -var="imagen_tag=1"     # point the apps to them
```

Secrets are passed to Terraform as `TF_VAR_...` environment variables and stored as Container Apps secrets; they are never written to files.

## Security

- `POST /chat` requires the `X-API-Key` header (constant-time comparison); `GET /health` is open for health probes.
- No secrets in the repository: `.env` files and Terraform state are excluded by `.gitignore` and `.dockerignore`.
- Containers run as a non-root user; agencies are not reachable from the internet.
