# app.py
import streamlit as tf
import requests
import json
import time

tf.set_page_config(page_title="OCR Enabled AI Screener", page_icon="💼", layout="wide")

BACKEND_URL = "http://backend:8000/stream-evaluate"
DEFAULT_JD = """### Job Title: Senior AI & Cloud Solutions Engineer...""" # Keep your default JD here

tf.title("💼 Enterprise OCR Resume Screening Assistant")
tf.markdown("---")

col1, col2 = tf.columns([1, 1])

with col1:
    tf.header("📋 Target Job Specification")
    job_desc = tf.text_area("Requirements Criteria:", value=DEFAULT_JD, height=450)

with col2:
    tf.header("📤 Candidate Screening Hub")
    # Updated file uploader to accept PDFs and Images
    uploaded_files = tf.file_uploader(
        "Upload candidate resumes (.pdf, .png, .jpg):", 
        type=["pdf", "png", "jpg", "jpeg"], 
        accept_multiple_files=True
    )
    
    if uploaded_files:
        if tf.button("Run Pipeline via OCR & API", type="primary"):
            for file in uploaded_files:
                
                status_box = tf.empty()
                status_box.info(f"⏳ Sending {file.name} to FastAPI backend for Document Intelligence OCR text extraction...")
                
                tf.write(f"### Real-time Engine Stream ({file.name}):")
                stream_placeholder = tf.empty()
                
                try:
                    # Package data as multipart form-data
                    form_files = {"file": (file.name, file.getvalue(), file.type)}
                    form_data = {"job_description": job_desc}
                    
                    # Make the network request streaming the form content
                    # response = requests.post(
                    #     BACKEND_URL, 
                    #     data=form_data, 
                    #     files=form_files, 
                    #     stream=True
                    # )
                    response = requests.post(
                        BACKEND_URL,
                        data=form_data,
                        files=form_files,
                        stream=True,
                        timeout=300
                    )

                    if response.status_code != 200:
                        error_text = response.text
                        raise Exception(
                            f"Backend returned {response.status_code}: {error_text}"
                        )
                    
                    status_box.info("⏳ OCR complete! Backend is streaming reasoning tokens from Azure OpenAI...")
                    
                    full_raw_response = ""
                    for chunk in response.iter_content(chunk_size=1024, decode_unicode=True):
                        if chunk:
                            full_raw_response += chunk
                            stream_placeholder.code(full_raw_response, language="json")
                    
                    status_box.empty()
                    
                    # Clean and parse JSON
                    cleaned_json = full_raw_response.strip()
                    if cleaned_json.startswith("```json"):
                        cleaned_json = cleaned_json.strip("```json").strip("```")
                    elif cleaned_json.startswith("```"):
                        cleaned_json = cleaned_json.strip("```")
                        
                    evaluation = json.loads(cleaned_json)
                    verdict = evaluation.get("verdict", "REJECT")
                    badge = "🟢" if verdict == "SHORTLIST" else "🟡" if verdict == "HOLD" else "🔴"
                    
                    with tf.expander(f"{badge} Candidate: {evaluation.get('candidate_name')} — Score: {evaluation.get('match_percentage')}%", expanded=True):
                        if verdict == "SHORTLIST":
                            tf.success(f"**Verdict:** {verdict}")
                        elif verdict == "HOLD":
                            tf.warning(f"**Verdict:** {verdict}")
                        else:
                            tf.error(f"**Verdict:** {verdict}")
                        tf.markdown(f"**Justification:** {evaluation.get('justification')}")
                        
                except Exception as net_err:
                    tf.error(f"Backend Server Connection Error: {net_err}")