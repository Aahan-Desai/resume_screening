# agent_engine.py
import os
from dotenv import load_dotenv
from openai import AzureOpenAI

load_dotenv()

ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
API_KEY = os.getenv("AZURE_OPENAI_KEY")
DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT")
API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION")

def get_azure_client():
    return AzureOpenAI(
        api_version=API_VERSION,
        azure_endpoint=ENDPOINT,
        api_key=API_KEY
    )

def stream_resume_evaluation(resume_text: str, job_description: str):
    """
    Requests a streaming completion response from Azure OpenAI.
    Yields chunks of text as they arrive from the cloud model.
    """
    client = get_azure_client()
    
    system_instruction = (
        "You are an expert AI Technical Recruiter. Evaluate the candidate resume against the Job Description.\n\n"
        "You must analyze the text and return your evaluation strictly formatted as a valid JSON object with this schema:\n"
        "{\n"
        '  "candidate_name": "Extract candidate name",\n'
        '  "match_percentage": 0,\n'
        '  "matched_skills": ["Skill A"],\n'
        '  "missing_skills": ["Skill X"],\n'
        '  "verdict": "SHORTLIST" or "HOLD" or "REJECT",\n'
        '  "justification": "Provide a concise 2-sentence summary."\n'
        "}\n"
        "Ensure your response contains ONLY the clean JSON block without markdown wrappers or backticks."
    )
    
    user_prompt = f"--- TARGET JD ---\n{job_description}\n\n--- RESUME ---\n{resume_text}"
    
    # Notice stream=True
    response_stream = client.chat.completions.create(
        model=DEPLOYMENT,
        messages=[
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": user_prompt}
        ],
        max_completion_tokens=4000,
        stream=True 
    )
    
    for chunk in response_stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content