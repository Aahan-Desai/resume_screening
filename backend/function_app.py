import os
import azure.functions as func
# 💡 Import specialized ASGI-compatible extensions for serverless streaming
from azurefunctions.extensions.http.fastapi import Request, StreamingResponse, Response
from dotenv import load_dotenv
from openai import AzureOpenAI
from azure.ai.documentintelligence.aio import DocumentIntelligenceClient 
from azure.core.credentials import AzureKeyCredential
from pydantic import BaseModel, Field
from typing import List, Literal

load_dotenv()

# Initialize the Native Azure Function App Worker (V2 Programming Model)
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# Initialize Azure OpenAI Client
openai_client = AzureOpenAI(
    api_version=os.environ.get("AZURE_OPENAI_API_VERSION"),
    azure_endpoint=os.environ.get("AZURE_OPENAI_ENDPOINT"),
    api_key=os.environ.get("AZURE_OPENAI_KEY")
)

# 1. Define the Pydantic Schema (Preserved for codebase structural type-safety and integrity)
class ResumeEvaluationSchema(BaseModel):
    candidate_name: str = Field(description="The full name of the candidate extracted from the resume.")
    match_percentage: int = Field(description="Overall match alignment score from 0 to 100 based on the job description criteria.")
    matched_skills: List[str] = Field(description="List of technical skills, tools, or certifications present in both the JD and the resume.")
    missing_skills: List[str] = Field(description="List of mandatory or preferred technical requirements from the JD that the candidate lacks.")
    verdict: Literal["SHORTLIST", "HOLD", "REJECT"] = Field(description="The final screening decision.")
    justification: str = Field(description="A concise 2-sentence summary explaining why this verdict was reached.")


# 2. Expose the endpoint using native Azure Function route handlers
@app.function_name(name="stream_evaluate")
@app.route(route="stream-evaluate", methods=[func.HttpMethod.POST])
async def stream_evaluate(req: Request) -> Response:
    """
    Azure Function endpoint that extracts resume text via Azure Document Intelligence OCR,
    and streams a structured LLM technical matching assessment back through the HTTP gateway.
    """
    try:
        # 3. Asynchronously parse inbound multipart form fields
        form_data = await req.form()
        job_description = form_data.get("job_description")
        file_field = form_data.get("file")

        if not job_description or not file_field:
            return Response(
                content="❌ Missing required form parameters: 'job_description' or 'file'.",
                status_code=400,
                media_type="text/plain"
            )

        # In multipart forms parsed via starlette/fastapi Request, form fields for files 
        # expose their raw bytes via .read() or accessing properties.
        file_bytes = await file_field.read()
        content_type = file_field.content_type if hasattr(file_field, "content_type") else "application/octet-stream"

        # 4. Process document extraction asynchronously using the Azure AI Document Intelligence client
        async with DocumentIntelligenceClient(
            endpoint=os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT"),
            credential=AzureKeyCredential(os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_KEY"))
        ) as async_doc_client:
            
            try:
                # Latest SDK version convention
                poller = await async_doc_client.begin_analyze_document(
                    model_id="prebuilt-layout",
                    body=file_bytes,
                    content_type=content_type
                )
            except TypeError:
                # Fallback implementation for older preview builds
                poller = await async_doc_client.begin_analyze_document(
                    model_id="prebuilt-layout",
                    analyze_request=file_bytes,
                    content_type=content_type
                )
                
            result = await poller.result()
        
        # Assemble extracted text lines from the OCR output payload
        extracted_resume_text = ""
        if hasattr(result, 'paragraphs') and result.paragraphs:
            extracted_resume_text = "\n".join([p.content for p in result.paragraphs])
        elif hasattr(result, 'pages') and result.pages:
            for page in result.pages:
                if page.lines:
                    for line in page.lines:
                        extracted_resume_text += f"{line.content}\n"
                        
        if not extracted_resume_text.strip():
            raise ValueError("OCR text extraction resulted in an empty payload string.")

    except Exception as ocr_exception:
        return Response(
            content=f"❌ Backend Extraction Failure: {str(ocr_exception)}", 
            media_type="text/plain",
            status_code=500
        )

    # Prepare prompt engineering payloads
    system_instruction = "You are an expert AI Technical Recruiter. Evaluate the candidate resume against the provided Job Description criteria."
    user_prompt = f"--- TARGET JD ---\n{job_description}\n\n--- RESUME ---\n{extracted_resume_text}"

    # 5. Token Stream Generation Core utilizing direct JSON Schema configurations
    def generate_stream():
        try:
            response_stream = openai_client.chat.completions.create(
            model=os.environ.get("AZURE_OPENAI_DEPLOYMENT"),
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt}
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
                                "items": {"type": "string"}
                            },
                            "missing_skills": {
                                "type": "array",
                                "items": {"type": "string"}
                            },
                            "verdict": {
                                "type": "string",
                                "enum": ["SHORTLIST", "HOLD", "REJECT"]
                            },
                            "justification": {"type": "string"}
                        },
                        "required": [
                            "candidate_name", 
                            "match_percentage", 
                            "matched_skills", 
                            "missing_skills", 
                            "verdict", 
                            "justification"
                        ],
                        "additionalProperties": False
                    }
                }
            },
            max_completion_tokens=4000,
            stream=True
        )
        
            for chunk in response_stream:
                if not chunk.choices:
                    continue
                    
                delta = chunk.choices[0].delta
                
                # Safe Extraction Harness checking for explicit string validation boundaries
                token = None
                if hasattr(delta, 'content') and delta.content is not None:
                    token = delta.content
                elif hasattr(delta, 'model_extra') and delta.model_extra:
                    token = delta.model_extra.get('content')

                if isinstance(token, str):
                    yield token
                    
        except Exception as stream_err:
            yield f"\n\n⚠️ Stream Interrupted: {str(stream_err)}"

    # 💡 Return the specialized Azure HTTP extension StreamingResponse wrapper
    return StreamingResponse(generate_stream(), media_type="application/json")
