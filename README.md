# AI Resume Screening Assistant

This project screens resumes against a job description using:

- Azure AI Document Intelligence for OCR and text extraction
- Azure OpenAI for structured candidate evaluation
- FastAPI for the backend API
- Streamlit for the frontend UI
- Docker Compose for local orchestration

The app lets a recruiter paste a job description, upload one or more resumes, and receive a structured JSON evaluation containing:

- `candidate_name`
- `match_percentage`
- `matched_skills`
- `missing_skills`
- `verdict`
- `justification`

## Project Structure

```text
.
├── backend/
│   ├── main.py
│   ├── function_app.py
│   ├── agent_engine.py
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── app.py
│   ├── requirements.txt
│   └── dockerfile
├── docker-compose.yml
├── local.settings.json.example
└── host.json
```

## How It Works

1. The Streamlit frontend collects a job description and resume files.
2. Each resume is sent to the backend as multipart form data.
3. The backend uses Azure Document Intelligence to extract resume text.
4. The extracted text and job description are sent to Azure OpenAI.
5. Azure OpenAI streams back a strict JSON response with the screening result.
6. The frontend displays the streamed response and final verdict.

## Main Components

### Frontend

The UI lives in [frontend/app.py](/B:/atQor/resume/frontend/app.py). It:

- accepts multiple resume uploads
- sends requests to the backend
- streams the model response live
- parses and displays the final JSON verdict

Default frontend port: `8501`

### Backend

The main API lives in [backend/main.py](/B:/atQor/resume/backend/main.py). It exposes:

- `GET /health`
- `POST /stream-evaluate`

The backend:

- reads uploaded files
- runs OCR with Azure Document Intelligence
- prompts Azure OpenAI with the OCR text and job description
- streams structured JSON back to the client
- stores completed results in `/app/results` inside the container

Default backend port: `8000`

### Azure Functions Variant

The repository also includes an Azure Functions implementation in [backend/function_app.py](/B:/atQor/resume/backend/function_app.py). This is useful if you want to deploy the same screening flow as a serverless HTTP endpoint instead of running the FastAPI service directly.

## Requirements

- Python `3.12`
- Docker and Docker Compose
- An Azure OpenAI deployment
- An Azure AI Document Intelligence resource

## Environment Variables

Create a `.env` file in the project root with your own Azure credentials:

```env
AZURE_OPENAI_ENDPOINT="https://your-openai-resource.cognitiveservices.azure.com/"
AZURE_OPENAI_KEY="your-openai-key"
AZURE_OPENAI_DEPLOYMENT="your-deployment-name"
AZURE_OPENAI_API_VERSION="2025-04-01-preview"

AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT="https://your-doc-intelligence-resource.cognitiveservices.azure.com/"
AZURE_DOCUMENT_INTELLIGENCE_KEY="your-document-intelligence-key"
```

If you want to run the Azure Functions version locally, use [local.settings.json.example](/B:/atQor/resume/local.settings.json.example) as your template.

## Run With Docker Compose

From the project root:

```powershell
docker compose up --build
```

Services:

- Frontend: `http://localhost:8501`
- Backend: `http://localhost:8000`

The compose setup also creates a persistent Docker volume named `results_data` for saved backend results.

## Run Locally Without Docker

### 1. Start the backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

### 2. Start the frontend

Open a second terminal:

```powershell
cd frontend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py --server.port 8501
```

Note: the current frontend code targets `http://backend:8000/stream-evaluate`, which works in Docker Compose. For local non-Docker use, update the backend URL in [frontend/app.py](/B:/atQor/resume/frontend/app.py) to `http://localhost:8000/stream-evaluate` or make it configurable through an environment variable.

## API Reference

### `GET /health`

Health check endpoint.

Example response:

```json
{
  "status": "ok"
}
```

### `POST /stream-evaluate`

Evaluates one resume against a job description.

Content type:

```text
multipart/form-data
```

Form fields:

- `job_description`: string
- `file`: uploaded resume file

Supported upload types in the frontend:

- `.pdf`
- `.png`
- `.jpg`
- `.jpeg`

Response:

- streamed JSON text
- final payload matches the evaluation schema below

Example schema:

```json
{
  "candidate_name": "Jane Doe",
  "match_percentage": 84,
  "matched_skills": ["Python", "Azure", "FastAPI"],
  "missing_skills": ["Terraform"],
  "verdict": "SHORTLIST",
  "justification": "Strong alignment with the backend and cloud requirements. Missing one preferred skill, but overall fit is high."
}
```

## Deployment Notes

- `backend/main.py` is the container-friendly FastAPI entry point.
- `backend/function_app.py` is the Azure Functions entry point.
- `host.json` and `backend/host.json` are included for Azure Functions configuration.

## Known Limitations

- The frontend backend URL is currently hardcoded for Docker networking.
- The default job description in the frontend is a placeholder and should be replaced with a real role description.
- Result persistence is handled on the backend container path `/app/results`, so direct host visibility depends on how you run the app.

## Security Notes

- Do not commit real Azure keys or endpoints with privileged credentials.
- Keep `.env` out of version control.
- Rotate any credentials that were ever shared in plain text.

## Future Improvements

- move the frontend backend URL to environment-based config
- add authentication and recruiter access control
- support batch export of screening results
- add richer resume scoring breakdowns
- add tests for OCR extraction and response parsing
