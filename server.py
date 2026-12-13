import io

from flask import Flask, jsonify, render_template, request

import demo_guard
import feedback_store
import metering
import scheduling
from agent import parse_result
from get_calendar_slots import get_calendar_slots_real
from samples import SAMPLE_JD, SAMPLE_RESUMES
from screening import screen_resume_metered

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


def visitor_id() -> str:
    """Best-effort visitor key for the demo's daily limit. Held in memory
    only for the limit window; never written to the usage log."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() or request.remote_addr or "unknown"


@app.route("/")
def index():
    return render_template(
        "index.html",
        demo_mode=demo_guard.demo_mode(),
        demo_limit=demo_guard.per_visitor_limit(),
    )


@app.route("/api/sample/<kind>")
def sample(kind):
    """Fictional sample data so demo visitors never need to paste real people."""
    if kind not in SAMPLE_RESUMES:
        return jsonify({"status": "error", "reason": "Unknown sample"}), 404
    return jsonify({"status": "ok", "job_description": SAMPLE_JD, "resume_text": SAMPLE_RESUMES[kind]["resume"]})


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

    refusal = demo_guard.check_and_count(resume_text, job_description, visitor_id())
    if refusal:
        return jsonify({"verdict": "error", "reason": refusal}), 429

    try:
        raw, meta = screen_resume_metered(resume_text, job_description)
    except Exception as error:
        metering.record_usage({"status": "error", "error_type": type(error).__name__})
        return jsonify({"verdict": "error", "reason": "The screening service is unavailable right now. Please try again."}), 502

    result = parse_result(raw)
    metering.record_usage({"status": "ok", "visitor": metering.visitor_token(visitor_id()), "verdict": result["verdict"], "score": result.get("score"), **meta})
    result["meta"] = {
        "model": meta["model"],
        "latency_seconds": meta["latency_seconds"],
        "cost_usd": meta["cost_usd"],
    }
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

    if demo_guard.demo_mode():
        # A public demo must not keep strangers' pasted resumes.
        return jsonify({"status": "ok", "stored": False})

    feedback_store.save_feedback(job_description, resume_text, decision)
    return jsonify({"status": "ok"})


@app.route("/api/available-slots", methods=["GET"])
def available_slots():
    """Read-only real Calendar free/busy lookup — no USE_REAL_CALENDAR gate,
    since this never writes anything. Lets the UI show real day/time options
    for a human to pick from before any real write is even considered."""
    if demo_guard.demo_mode():
        return jsonify({"status": "error", "reason": "Scheduling is disabled in the public demo."}), 403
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
    if demo_guard.demo_mode():
        # The public demo must never touch anyone's real calendar, inbox or Slack.
        return jsonify({"status": "error", "reason": "Scheduling is disabled in the public demo."}), 403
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
