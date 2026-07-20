import json
import uuid
from datetime import datetime
from pathlib import Path
import os
from typing import List, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from azure.ai.documentintelligence.aio import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from openai import AzureOpenAI

load_dotenv()

app = FastAPI(title="Resume Screening API")

RESULTS_DIR = Path("/app/results")
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

def save_result(data: dict):
    filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.json"
    filepath = RESULTS_DIR / filename
    with open(filepath, "w") as f:
        json.dump(data, f, indent=2)

openai_client = AzureOpenAI(
    api_version=os.getenv("AZURE_OPENAI_API_VERSION"),
    azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
    api_key=os.getenv("AZURE_OPENAI_KEY"),
)


class ResumeEvaluationSchema(BaseModel):
    candidate_name: str = Field(description="The full name of the candidate extracted from the resume.")
    match_percentage: int = Field(description="Overall match alignment score from 0 to 100 based on the job description criteria.")
    matched_skills: List[str] = Field(description="List of technical skills, tools, or certifications present in both the JD and the resume.")
    missing_skills: List[str] = Field(description="List of mandatory or preferred technical requirements from the JD that the candidate lacks.")
    verdict: Literal["SHORTLIST", "HOLD", "REJECT"] = Field(description="The final screening decision.")
    justification: str = Field(description="A concise 2-sentence summary explaining why this verdict was reached.")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/stream-evaluate")
async def stream_evaluate(
    job_description: str = Form(...),
    file: UploadFile = File(...),
):
    try:
        file_bytes = await file.read()
        content_type = file.content_type or "application/octet-stream"

        doc_endpoint = os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
        doc_key = os.getenv("AZURE_DOCUMENT_INTELLIGENCE_KEY")

        if not doc_endpoint or not doc_key:
            raise HTTPException(
                status_code=500,
                detail="Missing Azure Document Intelligence configuration.",
            )

        async with DocumentIntelligenceClient(
            endpoint=doc_endpoint,
            credential=AzureKeyCredential(doc_key),
        ) as async_doc_client:
            try:
                poller = await async_doc_client.begin_analyze_document(
                    model_id="prebuilt-layout",
                    body=file_bytes,
                    content_type=content_type,
                )
            except TypeError:
                poller = await async_doc_client.begin_analyze_document(
                    model_id="prebuilt-layout",
                    analyze_request=file_bytes,
                    content_type=content_type,
                )

            result = await poller.result()

        extracted_resume_text = ""
        if hasattr(result, "paragraphs") and result.paragraphs:
            extracted_resume_text = "\n".join([p.content for p in result.paragraphs])
        elif hasattr(result, "pages") and result.pages:
            for page in result.pages:
                if page.lines:
                    for line in page.lines:
                        extracted_resume_text += f"{line.content}\n"

        if not extracted_resume_text.strip():
            raise HTTPException(status_code=500, detail="OCR text extraction resulted in an empty payload.")

        system_instruction = (
            "You are an expert AI Technical Recruiter. Evaluate the candidate resume against the provided Job Description criteria."
        )
        user_prompt = f"--- TARGET JD ---\n{job_description}\n\n--- RESUME ---\n{extracted_resume_text}"

        def generate_stream():
            collected = []
            try:
                response_stream = openai_client.chat.completions.create(
                    model=os.getenv("AZURE_OPENAI_DEPLOYMENT"),
                    messages=[
                        {"role": "system", "content": system_instruction},
                        {"role": "user", "content": user_prompt},
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": "resume_evaluation",
                            "strict": True,
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "candidate_name": {"type": "string"},
                                    "match_percentage": {"type": "integer"},
                                    "matched_skills": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "missing_skills": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                    "verdict": {
                                        "type": "string",
                                        "enum": ["SHORTLIST", "HOLD", "REJECT"],
                                    },
                                    "justification": {"type": "string"},
                                },
                                "required": [
                                    "candidate_name",
                                    "match_percentage",
                                    "matched_skills",
                                    "missing_skills",
                                    "verdict",
                                    "justification",
                                ],
                                "additionalProperties": False,
                            },
                        },
                    },
                    max_completion_tokens=4000,
                    stream=True,
                )

                for chunk in response_stream:
                    if not chunk.choices:
                        continue

                    delta = chunk.choices[0].delta
                    token = None

                    if hasattr(delta, "content") and delta.content is not None:
                        token = delta.content
                    elif hasattr(delta, "model_extra") and delta.model_extra:
                        token = delta.model_extra.get("content")

                    if isinstance(token, str):
                        collected.append(token)
                        yield token

                # Save after stream completes
                full_json = "".join(collected)
                print(f"DEBUG collected length: {len(full_json)}")  # ← add this
                print(f"DEBUG preview: {full_json[:200]}")
                try:
                    parsed = json.loads(full_json)
                    save_result(parsed)
                    print("DEBUG saved successfully")                # ← add this
                except Exception as save_err:
                    print(f"DEBUG save failed: {save_err}")

            except Exception as stream_err:
                yield f"\n\n⚠️ Stream Interrupted: {str(stream_err)}"

        return StreamingResponse(generate_stream(), media_type="application/json")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Backend Failure: {str(e)}")