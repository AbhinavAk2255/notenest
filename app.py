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

from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user,
)

from werkzeug.security import generate_password_hash, check_password_hash

import db

app = Flask(__name__)
# In production set SECRET_KEY in the environment. The fallback keeps local
# development simple (it is only used to sign the session cookie).
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "notenest-dev-secret-key")

db.init_db()

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "error"


class User(UserMixin):
    def __init__(self, user_id, name, email, password):
        self.id = str(user_id)
        self.name = name
        self.email = email
        self.password = password


@login_manager.user_loader
def load_user(user_id):
    user = db.get_user_by_id(user_id)

    if user is None:
        return None

    return User(
        user["id"],
        user["name"],
        user["email"],
        user["password"],
    )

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
    if current_user.is_authenticated:
        stats = db.get_stats(current_user.id)
        category_counts = db.get_category_counts(current_user.id)
    else:
        stats = {"total": 0, "pinned": 0}
        category_counts = []

    context = {
        "stats": stats,
        "category_counts": category_counts,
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
@login_required
def dashboard():
    recent_notes = db.list_notes(sort="newest", user_id=current_user.id)[:4]
    pinned_notes = db.list_notes(pinned=True, sort="updated", user_id=current_user.id)[:3]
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


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("Please fill in all fields.", "error")
            return render_template("signup.html", **page_context())

        if len(name) > 60:
            flash("Name must be under 60 characters.", "error")
            return render_template("signup.html", **page_context())

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return render_template("signup.html", **page_context())

        if db.get_user_by_email(email):
            flash("An account with this email already exists.", "error")
            return render_template("signup.html", **page_context())

        password_hash = generate_password_hash(password)

        user_id = db.create_user(name, email, password_hash)

        # Assign old notes to the first registered user.
        db.claim_unassigned_notes(user_id)

        user = User(user_id, name, email, password_hash)
        login_user(user)

        flash("Account created successfully!", "success")
        return redirect(url_for("dashboard"))

    return render_template("signup.html", **page_context())


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = db.get_user_by_email(email)

        if user and check_password_hash(user["password"], password):
            logged_in_user = User(
                user["id"],
                user["name"],
                user["email"],
                user["password"],
            )

            login_user(logged_in_user)
            flash("Welcome back!", "success")

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "error")

    return render_template("login.html", **page_context())


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/notes")
@login_required
def notes_list():
    query = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "All").strip()
    pinned = request.args.get("pinned", "") == "1"
    sort = request.args.get("sort", "newest")

    if category not in ["All"] + db.CATEGORIES:
        category = "All"
    if sort not in ["newest", "oldest", "updated"]:
        sort = "newest"

    notes = db.list_notes(query=query, category=category, pinned=pinned, sort=sort, user_id=current_user.id)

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
@login_required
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
            values["title"], values["content"], values["category"], values["tags"], is_pinned, current_user.id,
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
@login_required
def view_note(note_id):
    note = db.get_note(note_id, current_user.id)
    if note is None:
        abort(404)
    return render_template("view_note.html", active_page="notes", note=note, **page_context())


@app.route("/notes/edit/<int:note_id>", methods=["GET", "POST"])
@login_required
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
            current_user.id,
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
@login_required
def delete_note(note_id):
    if db.get_note(note_id) is None:
        flash("That note no longer exists.", "error")
        return redirect(url_for("notes_list"))

    db.delete_note(note_id, current_user.id)
    flash("Note deleted.", "success")
    return redirect(url_for("notes_list"))


@app.route("/notes/pin/<int:note_id>", methods=["POST"])
@login_required
def pin_note(note_id):
    result = db.toggle_pin(note_id, current_user.id)
    if result is None:
        flash("That note no longer exists.", "error")
        return redirect(url_for("notes_list"))

    flash("Note pinned." if result else "Note unpinned.", "success")
    # Send the user back to the page they pinned from.
    return redirect(request.form.get("next") or url_for("notes_list"))


@app.route("/settings", methods=["GET", "POST"])
@login_required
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
    with db.get_db() as connection:
        connection.execute("SELECT 1").fetchone()

    return jsonify({
        "ok": True,
        "app": "NoteNest",
        "storage": "sqlite"
    })

@app.errorhandler(404)
def page_not_found(error):
    if current_user.is_authenticated:
        return render_template("404.html", **page_context()), 404

    return render_template(
        "404.html",
        stats={"total": 0, "pinned": 0},
        category_counts=[]
    ), 404


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", 5001)),
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
        use_reloader=False,
    )
