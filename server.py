import io

from flask import Flask, jsonify, render_template, request

import feedback_store
import scheduling
from agent import parse_result, screen_resume_fast
from get_calendar_slots import get_calendar_slots_real

app = Flask(__name__)


def extract_text_from_file(file_storage) -> tuple[str, str | None]:
    """Extract text from an uploaded PDF, DOCX, or TXT file.
    Returns (text, error) — exactly one is falsy."""
    filename = (file_storage.filename or "").lower()
    data = file_storage.read()

    try:
        if filename.endswith(".pdf"):
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif filename.endswith(".docx"):
            from docx import Document
            doc = Document(io.BytesIO(data))
            text = "\n".join(p.text for p in doc.paragraphs)
        elif filename.endswith(".txt"):
            text = data.decode("utf-8", errors="replace")
        else:
            return "", "Unsupported file type — please upload a PDF, DOCX, or TXT file."
    except Exception as e:
        return "", f"Couldn't read that file: {e}"

    if not text.strip():
        return "", "Couldn't extract any text from that file."
    return text, None


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/screen", methods=["POST"])
def screen():
    job_description = (request.form.get("job_description") or "").strip()
    resume_text = (request.form.get("resume_text") or "").strip()

    resume_file = request.files.get("resume_file")
    if resume_file and resume_file.filename:
        extracted, err = extract_text_from_file(resume_file)
        if err:
            return jsonify({"verdict": "error", "reason": err})
        resume_text = extracted

    if not resume_text or not job_description:
        return jsonify({"verdict": "error", "reason": "Job description and resume are both required."})

    raw = screen_resume_fast(resume_text=resume_text, job_description=job_description)
    result = parse_result(raw)
    # Echo back what was actually screened (not just what was submitted) so the
    # frontend can attach correct feedback even when the resume came from an
    # uploaded file rather than pasted text.
    result["resume_text"] = resume_text
    result["job_description"] = job_description
    return jsonify(result)


@app.route("/api/feedback", methods=["POST"])
def feedback():
    data = request.get_json(force=True) or {}
    job_description = (data.get("job_description") or "").strip()
    resume_text = (data.get("resume_text") or "").strip()
    decision = data.get("decision")

    if decision not in ("advance", "reject"):
        return jsonify({"status": "error", "reason": "decision must be 'advance' or 'reject'"}), 400
    if not job_description or not resume_text:
        return jsonify({"status": "error", "reason": "job_description and resume_text are both required"}), 400

    feedback_store.save_feedback(job_description, resume_text, decision)
    return jsonify({"status": "ok"})


@app.route("/api/available-slots", methods=["GET"])
def available_slots():
    """Read-only real Calendar free/busy lookup — no USE_REAL_CALENDAR gate,
    since this never writes anything. Lets the UI show real day/time options
    for a human to pick from before any real write is even considered."""
    try:
        result = get_calendar_slots_real()
    except Exception as error:
        return jsonify({"status": "error", "reason": str(error)}), 500
    return jsonify({
        "status": "ok",
        "free_blocks": result["free_blocks"],
        "proposed_slots": result["proposed_slots"],
    })


@app.route("/api/schedule", methods=["POST"])
def schedule():
    data = request.get_json(force=True) or {}
    candidate_name = (data.get("candidate_name") or "").strip()
    candidate_email = (data.get("candidate_email") or "").strip()
    job_title = (data.get("job_title") or "").strip()
    slot = data.get("slot")

    if not candidate_name or not candidate_email:
        return jsonify({"status": "error", "reason": "candidate_name and candidate_email are both required"}), 400
    if not job_title:
        return jsonify({"status": "error", "reason": "job_title is required"}), 400
    if not slot or not slot.get("start") or not slot.get("end"):
        return jsonify({"status": "error", "reason": "A specific interview slot must be selected"}), 400

    try:
        result = scheduling.create_schedule(candidate_name, candidate_email, job_title, slot=slot)
    except Exception as error:
        return jsonify({"status": "error", "reason": str(error)}), 500

    return jsonify({"status": "ok", **result})


if __name__ == "__main__":
    app.run(debug=True, port=8000)
