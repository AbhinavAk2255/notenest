"""
app.py
------
NoteNest - a small personal notes manager built with Flask and SQLite.

Routes
    /                        dashboard
    /notes                   all notes + search / filter / sort
    /notes/add               create a note (GET form, POST save)
    /notes/<id>              view one note
    /notes/edit/<id>         edit a note (GET form, POST save)
    /notes/delete/<id>       delete a note (POST only)
    /notes/pin/<id>          pin or unpin a note (POST only)
    /settings                workspace preferences (GET form, POST save)
    /api/health              small JSON health check
"""

import os
import secrets
from datetime import datetime

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import db

app = Flask(__name__)
# In production set SECRET_KEY in the environment. The fallback keeps local
# development simple (it is only used to sign the session cookie).
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "notenest-dev-secret-key")

db.init_db()

# ---------------------------------------------------------------- helpers

MAX_TITLE = 160
MAX_CONTENT = 20000
MAX_TAGS = 6


@app.template_filter("pretty_date")
def pretty_date(value):
    """Turn '2024-05-01 12:30:00' into 'May 1, 2024'."""
    if not value:
        return ""
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%b %d, %Y")
    except ValueError:
        return value


@app.template_filter("pretty_datetime")
def pretty_datetime(value):
    """Date and time, used on the note page."""
    if not value:
        return ""
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%b %d, %Y at %H:%M")
    except ValueError:
        return value


@app.template_filter("short_excerpt")
def short_excerpt(text, length=140):
    """A plain-text preview for the note cards."""
    clean = " ".join(text.split())
    return clean if len(clean) <= length else clean[:length].rstrip() + "..."


@app.template_filter("split_tags")
def split_tags(value):
    return [tag.strip() for tag in (value or "").split(",") if tag.strip()]


def get_csrf_token():
    """One random token per browser session, reused by every form."""
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)
    return session["_csrf_token"]


app.jinja_env.globals["csrf_token"] = get_csrf_token


@app.before_request
def protect_against_csrf():
    """Reject POST requests that do not carry the session's token."""
    if request.method != "POST":
        return None

    sent_token = request.form.get("csrf_token", "")
    session_token = session.get("_csrf_token", "")

    if not sent_token or not session_token or not secrets.compare_digest(sent_token, session_token):
        flash("Your form expired. Please try again.", "error")
        return redirect(request.referrer or url_for("notes_list"))
    return None


def clean_tags(raw_tags):
    """'Design, #design, ux' -> 'Design, ux' (max 6 unique tags)."""
    tags = []
    seen = set()

    for part in (raw_tags or "").split(","):
        tag = part.strip().lstrip("#").strip()
        if not tag or tag.lower() in seen:
            continue
        seen.add(tag.lower())
        tags.append(tag[:24])
        if len(tags) == MAX_TAGS:
            break

    return ", ".join(tags)


def validate_note_form(form):
    """Validate the note form and return (values, errors, is_pinned)."""
    values = {
        "title": form.get("title", "").strip(),
        "content": form.get("content", "").strip(),
        "category": form.get("category", "").strip(),
        "tags": clean_tags(form.get("tags", "")),
    }
    is_pinned = 1 if form.get("is_pinned") == "on" else 0
    errors = {}

    if not values["title"]:
        errors["title"] = "Please give your note a title."
    elif len(values["title"]) > MAX_TITLE:
        errors["title"] = f"Titles can be at most {MAX_TITLE} characters."

    if not values["content"]:
        errors["content"] = "Please write something in the note."
    elif len(values["content"]) > MAX_CONTENT:
        errors["content"] = f"Notes can be at most {MAX_CONTENT} characters."

    if values["category"] not in db.CATEGORIES:
        values["category"] = "Personal"

    return values, errors, is_pinned


def page_context(**extra):
    """Shared numbers for the sidebar on every page."""
    context = {
        "stats": db.get_stats(),
        "category_counts": db.get_category_counts(),
    }
    context.update(extra)
    return context


@app.context_processor
def inject_template_globals():
    """Values that every template needs (sidebar profile and forms)."""
    return {
        "settings": db.get_settings(),
        "categories": db.CATEGORIES,
    }


# ---------------------------------------------------------------- routes


@app.route("/")
def dashboard():
    recent_notes = db.list_notes(sort="newest")[:4]
    pinned_notes = db.list_notes(pinned=True, sort="updated")[:3]
    settings = db.get_settings()
    today = datetime.now().strftime("%A, %B %d")

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        recent_notes=recent_notes,
        pinned_notes=pinned_notes,
        settings=settings,
        today=today,
        **page_context(),
    )


@app.route("/notes")
def notes_list():
    query = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "All").strip()
    pinned = request.args.get("pinned", "") == "1"
    sort = request.args.get("sort", "newest")

    if category not in ["All"] + db.CATEGORIES:
        category = "All"
    if sort not in ["newest", "oldest", "updated"]:
        sort = "newest"

    notes = db.list_notes(query=query, category=category, pinned=pinned, sort=sort)

    if pinned:
        heading = "Pinned notes"
    elif category != "All":
        heading = f"{category} notes"
    else:
        heading = "All notes"

    return render_template(
        "notes.html",
        active_page="notes",
        notes=notes,
        query=query,
        category=category,
        pinned=pinned,
        sort=sort,
        heading=heading,
        **page_context(),
    )


@app.route("/notes/add", methods=["GET", "POST"])
def add_note():
    settings = db.get_settings()
    values = {
        "title": "",
        "content": "",
        "category": settings["default_category"],
        "tags": "",
    }

    if request.method == "POST":
        values, errors, is_pinned = validate_note_form(request.form)

        if errors:
            for message in errors.values():
                flash(message, "error")
            return render_template(
                "add_note.html",
                active_page="notes",
                values=values,
                errors=errors,
                is_pinned=bool(is_pinned),
                **page_context(),
            )

        note_id = db.create_note(
            values["title"], values["content"], values["category"], values["tags"], is_pinned
        )
        flash("Note created successfully.", "success")
        return redirect(url_for("view_note", note_id=note_id))

    return render_template(
        "add_note.html",
        active_page="notes",
        values=values,
        errors={},
        is_pinned=False,
        **page_context(),
    )


@app.route("/notes/<int:note_id>")
def view_note(note_id):
    note = db.get_note(note_id)
    if note is None:
        abort(404)
    return render_template("view_note.html", active_page="notes", note=note, **page_context())


@app.route("/notes/edit/<int:note_id>", methods=["GET", "POST"])
def edit_note(note_id):
    note = db.get_note(note_id)
    if note is None:
        abort(404)

    values = {
        "title": note["title"],
        "content": note["content"],
        "category": note["category"],
        "tags": note["tags"],
    }
    is_pinned = bool(note["is_pinned"])

    if request.method == "POST":
        values, errors, is_pinned = validate_note_form(request.form)

        if errors:
            for message in errors.values():
                flash(message, "error")
            return render_template(
                "edit_note.html",
                active_page="notes",
                note=note,
                values=values,
                errors=errors,
                is_pinned=bool(is_pinned),
                **page_context(),
            )

        db.update_note(
            note_id,
            values["title"],
            values["content"],
            values["category"],
            values["tags"],
            is_pinned,
        )
        flash("Note updated successfully.", "success")
        return redirect(url_for("view_note", note_id=note_id))

    return render_template(
        "edit_note.html",
        active_page="notes",
        note=note,
        values=values,
        errors={},
        is_pinned=is_pinned,
        **page_context(),
    )


@app.route("/notes/delete/<int:note_id>", methods=["POST"])
def delete_note(note_id):
    if db.get_note(note_id) is None:
        flash("That note no longer exists.", "error")
        return redirect(url_for("notes_list"))

    db.delete_note(note_id)
    flash("Note deleted.", "success")
    return redirect(url_for("notes_list"))


@app.route("/notes/pin/<int:note_id>", methods=["POST"])
def pin_note(note_id):
    result = db.toggle_pin(note_id)
    if result is None:
        flash("That note no longer exists.", "error")
        return redirect(url_for("notes_list"))

    flash("Note pinned." if result else "Note unpinned.", "success")
    # Send the user back to the page they pinned from.
    return redirect(request.form.get("next") or url_for("notes_list"))


@app.route("/settings", methods=["GET", "POST"])
def settings():
    current = db.get_settings()
    values = {
        "display_name": current["display_name"],
        "default_category": current["default_category"],
    }

    if request.method == "POST":
        values = {
            "display_name": request.form.get("display_name", "").strip(),
            "default_category": request.form.get("default_category", "").strip(),
        }
        errors = []

        if not values["display_name"]:
            errors.append("Please enter a display name.")
        elif len(values["display_name"]) > 60:
            errors.append("Keep the display name under 60 characters.")

        if values["default_category"] not in db.CATEGORIES:
            errors.append("Please choose a valid default category.")

        if errors:
            for message in errors:
                flash(message, "error")
        else:
            db.save_settings(values["display_name"], values["default_category"])
            flash("Settings saved.", "success")
            return redirect(url_for("settings"))

    return render_template(
        "settings.html",
        active_page="settings",
        values=values,
        categories=db.CATEGORIES,
        **page_context(),
    )


@app.route("/api/health")
def health():
    """Used to check that the Flask app and the db are both reachable."""
    db.get_stats()
    return jsonify({"ok": True, "app": "NoteNest", "storage": "sqlite"})


@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html", **page_context()), 404


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", 5001)),
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
        use_reloader=False,
    )
