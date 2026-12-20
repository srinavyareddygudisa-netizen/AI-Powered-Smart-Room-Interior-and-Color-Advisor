import json
import math
import os
import secrets
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask, abort, flash, g, redirect, render_template, request, send_from_directory,
    session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from database import close_db, get_db, init_db
from models.database_models import get_room, get_room_data, get_user_by_email
from services.budget_service import calculate_budget
from services.design_service import STYLES, build_design
from services.gemini_service import (
    GeminiServiceError,
    analyze_room,
    demo_analysis,
    generate_chat_response,
    generate_style_advice,
)
from services.image_service import InvalidRoomImage, extract_dominant_colors, save_room_image


load_dotenv()
ROOM_TYPES = ["Living Room", "Bedroom", "Kitchen", "Bathroom", "Dining Room", "Office Room"]


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    with app.app_context():
        init_db()
    app.teardown_appcontext(close_db)
    app.jinja_env.filters["from_json"] = lambda value: json.loads(value)

    @app.before_request
    def protect_forms():
        if request.method == "POST":
            submitted = request.form.get("csrf_token", "")
            if not submitted or not secrets.compare_digest(submitted, session.get("_csrf_token", "")):
                abort(400, description="Your form session expired. Reload the page and try again.")

    @app.context_processor
    def template_context():
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_urlsafe(32)
        return {"csrf_token": session["_csrf_token"], "room_types": ROOM_TYPES, "styles": STYLES}

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to continue.", "info")
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    def owned_room(room_id):
        room = get_room(room_id, session["user_id"])
        if room is None:
            abort(404)
        return room

    def json_value(row, field, fallback):
        if row is None:
            return fallback
        try:
            return json.loads(row[field])
        except (json.JSONDecodeError, TypeError):
            return fallback

    def save_design(room, design):
        db = get_db()
        db.execute(
            "INSERT INTO design_recommendations (room_id, style, recommendations_json) VALUES (?, ?, ?)",
            (room["id"], design["style"], json.dumps(design, ensure_ascii=True)),
        )
        db.execute(
            "INSERT INTO color_palettes (room_id, palette_json) VALUES (?, ?)",
            (room["id"], json.dumps(design["palette"], ensure_ascii=True)),
        )
        db.execute(
            "INSERT INTO furniture_recommendations (room_id, items_json) VALUES (?, ?)",
            (room["id"], json.dumps(design["furniture"], ensure_ascii=True)),
        )
        budget = design["budget"]
        db.execute(
            "INSERT INTO budgets (room_id, available_budget, estimates_json, total_estimate, remaining_budget) VALUES (?, ?, ?, ?, ?)",
            (
                room["id"], budget["available_budget"], json.dumps(budget["estimates"]),
                budget["total_estimate"], budget["remaining_budget"],
            ),
        )
        db.execute(
            "INSERT INTO design_history (room_id, summary, design_json) VALUES (?, ?, ?)",
            (room["id"], design["overview"], json.dumps(design, ensure_ascii=True)),
        )
        db.execute(
            "UPDATE rooms SET selected_style = ?, selected_palette_json = ?, budget = ?, status = 'designed', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (design["style"], json.dumps(design["palette"]), budget["available_budget"], room["id"]),
        )
        db.commit()

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/about")
    def about():
        return render_template("about.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if not name or len(name) > 80 or "@" not in email or len(email) > 254:
                flash("Enter a name and a valid email address.", "error")
            elif len(password) < 8:
                flash("Your password must be at least 8 characters.", "error")
            elif get_user_by_email(email):
                flash("An account already exists for that email.", "error")
            else:
                db = get_db()
                db.execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    (name, email, generate_password_hash(password)),
                )
                db.commit()
                user = get_user_by_email(email)
                session.clear()
                session["user_id"] = user["id"]
                session["user_name"] = user["name"]
                flash("Welcome! Your account is ready.", "success")
                return redirect(url_for("dashboard"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = get_user_by_email(email)
            if user is None or not check_password_hash(user["password_hash"], request.form.get("password", "")):
                flash("Email or password is incorrect.", "error")
            else:
                session.clear()
                session["user_id"] = user["id"]
                session["user_name"] = user["name"]
                flash("Good to see you again.", "success")
                return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        session.clear()
        flash("You have been logged out.", "info")
        return redirect(url_for("index"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        rooms = db.execute(
            "SELECT * FROM rooms WHERE user_id = ? ORDER BY updated_at DESC LIMIT 6",
            (session["user_id"],),
        ).fetchall()
        count = db.execute("SELECT COUNT(*) AS n FROM rooms WHERE user_id = ?", (session["user_id"],)).fetchone()["n"]
        design_count = db.execute(
            "SELECT COUNT(*) AS n FROM rooms WHERE user_id = ? AND status = 'designed'",
            (session["user_id"],),
        ).fetchone()["n"]
        return render_template("dashboard.html", rooms=rooms, room_count=count, design_count=design_count)

    @app.route("/upload", methods=["GET", "POST"])
    @app.route("/upload-room", methods=["GET", "POST"])
    @app.route("/analyze-room", methods=["GET", "POST"])
    @login_required
    def upload():
        if request.method == "POST":
            room_name = request.form.get("room_name", "").strip()
            room_type = request.form.get("room_type", "")
            image_file = request.files.get("room_image")
            if not room_name or len(room_name) > 100:
                flash("Give this room a name (up to 100 characters).", "error")
            elif room_type not in ROOM_TYPES:
                flash("Choose one of the available room types.", "error")
            elif image_file is None or not image_file.filename:
                flash("Choose a room photograph to upload.", "error")
            else:
                try:
                    saved = save_room_image(
                        image_file, app.config["UPLOAD_FOLDER"], app.config["ALLOWED_EXTENSIONS"]
                    )
                except InvalidRoomImage as error:
                    flash(str(error), "error")
                else:
                    db = get_db()
                    cursor = db.execute(
                        "INSERT INTO rooms (user_id, room_name, room_type, image_path) VALUES (?, ?, ?, ?)",
                        (session["user_id"], room_name, room_type, saved["filename"]),
                    )
                    room_id = cursor.lastrowid
                    db.execute(
                        "INSERT INTO uploaded_images (room_id, file_path, original_name, mime_type, width, height) VALUES (?, ?, ?, ?, ?, ?)",
                        (room_id, saved["filename"], saved["original_name"], saved["mime_type"], saved["width"], saved["height"]),
                    )
                    db.commit()
                    warning = None
                    try:
                        result = analyze_room(
                            str(Path(app.config["UPLOAD_FOLDER"]) / saved["filename"]),
                            saved["mime_type"],
                            room_type,
                        )
                    except GeminiServiceError as error:
                        result = demo_analysis(room_type)
                        warning = str(error)
                    if result is None:
                        result = demo_analysis(room_type)
                        warning = "Gemini API key is not configured; showing clearly labeled demo guidance."
                    try:
                        result["dominant_colors"] = extract_dominant_colors(
                            str(Path(app.config["UPLOAD_FOLDER"]) / saved["filename"])
                        )
                    except OSError:
                        result["dominant_colors"] = []
                    source = "gemini" if warning is None else "demo"
                    db.execute(
                        "INSERT INTO room_analysis (room_id, analysis_json, source) VALUES (?, ?, ?)",
                        (room_id, json.dumps(result, ensure_ascii=True), source),
                    )
                    db.execute("UPDATE rooms SET status = 'analysis' WHERE id = ?", (room_id,))
                    db.commit()
                    if warning:
                        flash(warning, "warning")
                    else:
                        flash("Gemini analyzed your room photo.", "success")
                    return redirect(url_for("analysis", room_id=room_id))
        return render_template("upload.html")

    @app.route("/uploads/<path:filename>")
    @login_required
    def uploaded_file(filename):
        db = get_db()
        allowed = db.execute(
            "SELECT 1 FROM uploaded_images i JOIN rooms r ON r.id = i.room_id WHERE i.file_path = ? AND r.user_id = ?",
            (filename, session["user_id"]),
        ).fetchone()
        if not allowed:
            abort(404)
        return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

    @app.route("/rooms")
    @login_required
    def rooms():
        items = get_db().execute(
            "SELECT * FROM rooms WHERE user_id = ? ORDER BY updated_at DESC",
            (session["user_id"],),
        ).fetchall()
        return render_template("rooms.html", rooms=items)

    @app.route("/rooms/<int:room_id>/delete", methods=["POST"])
    @login_required
    def delete_room(room_id):
        room = owned_room(room_id)
        db = get_db()
        db.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
        db.commit()
        try:
            (Path(app.config["UPLOAD_FOLDER"]) / room["image_path"]).unlink(missing_ok=True)
        except OSError:
            app.logger.exception("Could not remove uploaded room image")
        flash("Room project deleted.", "success")
        return redirect(url_for("rooms"))

    @app.route("/rooms/<int:room_id>/analysis")
    @login_required
    def analysis(room_id):
        room = owned_room(room_id)
        data = get_room_data(room_id)
        return render_template(
            "analysis.html", room=room,
            analysis=json_value(data["analysis"], "analysis_json", {}),
            source=data["analysis"]["source"] if data["analysis"] else "demo",
        )

    @app.route("/rooms/<int:room_id>/recommendations", methods=["GET", "POST"])
    @login_required
    def recommendations(room_id):
        room = owned_room(room_id)
        data = get_room_data(room_id)
        if request.method == "POST":
            style = request.form.get("style", "")
            if style not in STYLES:
                flash("Choose a supported design style.", "error")
                return redirect(url_for("recommendations", room_id=room_id))
            try:
                budget_value = float(request.form.get("budget", "0"))
                if not math.isfinite(budget_value) or budget_value < 0 or budget_value > 100000000:
                    raise ValueError
            except ValueError:
                flash("Enter a valid budget between 0 and 100,000,000.", "error")
                return redirect(url_for("recommendations", room_id=room_id))
            observations = json_value(data["analysis"], "analysis_json", {})
            try:
                image = get_db().execute(
                    "SELECT mime_type FROM uploaded_images WHERE room_id = ? ORDER BY id DESC LIMIT 1",
                    (room_id,),
                ).fetchone()
                ai_advice = generate_style_advice(
                    room["room_type"],
                    style,
                    observations,
                    budget_value,
                    str(Path(app.config["UPLOAD_FOLDER"]) / room["image_path"]),
                    image["mime_type"] if image else "image/jpeg",
                )
            except GeminiServiceError as error:
                ai_advice = None
                flash(str(error) + " Using built-in design guidance instead.", "warning")
            design = build_design(room["room_type"], style, observations, budget_value)
            if ai_advice:
                design["overview"] = ai_advice.get("overview", design["overview"])
                design["recommendations"] = ai_advice.get("recommendations", design["recommendations"])
                design["palette"] = ai_advice["palette"]
                design["layout_ideas"] = ai_advice.get("layout_ideas", [])
                design["priority_actions"] = ai_advice.get("priority_actions", [])
                design["budget_tips"] = ai_advice.get("budget_tips", [])
                if ai_advice.get("furniture"):
                    design["furniture"] = ai_advice["furniture"]
                design["source"] = "Gemini"
            else:
                design["source"] = "built-in guidance"
                if not os.getenv("GEMINI_API_KEY"):
                    flash("Gemini is not configured; these are built-in style suggestions, not AI-generated advice.", "warning")
            save_design(room, design)
            flash("Your design, palette, furniture list, and budget estimate are saved.", "success")
            return redirect(url_for("recommendations", room_id=room_id))
        current = get_room_data(room_id)
        design = json_value(current["recommendation"], "recommendations_json", {})
        return render_template("recommendations.html", room=room, design=design)

    @app.route("/rooms/<int:room_id>/palette", methods=["GET", "POST"])
    @login_required
    def palette(room_id):
        room = owned_room(room_id)
        data = get_room_data(room_id)
        if request.method == "POST":
            palette_id = request.form.get("palette_id", type=int)
            selected = get_db().execute(
                "SELECT id FROM color_palettes WHERE id = ? AND room_id = ?", (palette_id, room_id)
            ).fetchone()
            if not selected:
                abort(404)
            get_db().execute(
                "UPDATE color_palettes SET is_favorite = CASE is_favorite WHEN 1 THEN 0 ELSE 1 END WHERE id = ?",
                (palette_id,),
            )
            get_db().commit()
            flash("Palette favorite updated.", "success")
            return redirect(url_for("palette", room_id=room_id))
        palettes = get_db().execute(
            "SELECT * FROM color_palettes WHERE room_id = ? ORDER BY id DESC", (room_id,)
        ).fetchall()
        return render_template(
            "color_palette.html", room=room, palettes=palettes,
            current_palette=json_value(data["palette"], "palette_json", []),
        )

    @app.route("/rooms/<int:room_id>/furniture")
    @login_required
    def furniture(room_id):
        room = owned_room(room_id)
        data = get_room_data(room_id)
        items = json_value(data["furniture"], "items_json", [])
        return render_template("furniture.html", room=room, items=items)

    @app.route("/rooms/<int:room_id>/budget", methods=["GET", "POST"])
    @login_required
    def budget(room_id):
        room = owned_room(room_id)
        if request.method == "POST":
            try:
                amount = float(request.form.get("budget", ""))
                if not math.isfinite(amount) or amount < 0 or amount > 100000000:
                    raise ValueError
            except ValueError:
                flash("Enter a valid budget between 0 and 100,000,000.", "error")
                return redirect(url_for("budget", room_id=room_id))
            result = calculate_budget(amount)
            db = get_db()
            db.execute(
                "INSERT INTO budgets (room_id, available_budget, estimates_json, total_estimate, remaining_budget) VALUES (?, ?, ?, ?, ?)",
                (room_id, amount, json.dumps(result["estimates"]), result["total_estimate"], result["remaining_budget"]),
            )
            db.execute("UPDATE rooms SET budget = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (amount, room_id))
            db.commit()
            flash("Budget estimates updated. Costs are approximate.", "success")
            return redirect(url_for("budget", room_id=room_id))
        row = get_db().execute(
            "SELECT * FROM budgets WHERE room_id = ? ORDER BY id DESC LIMIT 1", (room_id,)
        ).fetchone()
        estimates = json_value(row, "estimates_json", {}) if row else {}
        return render_template("budget.html", room=room, budget=row, estimates=estimates)

    @app.route("/rooms/<int:room_id>/preview")
    @login_required
    def preview(room_id):
        room = owned_room(room_id)
        data = get_room_data(room_id)
        return render_template(
            "preview.html", room=room,
            design=json_value(data["recommendation"], "recommendations_json", {}),
            palette=json_value(data["palette"], "palette_json", []),
        )

    @app.route("/history")
    @login_required
    def history():
        items = get_db().execute(
            "SELECT h.*, r.room_name, r.room_type FROM design_history h "
            "JOIN rooms r ON r.id = h.room_id WHERE r.user_id = ? ORDER BY h.created_at DESC",
            (session["user_id"],),
        ).fetchall()
        favorites = get_db().execute(
            "SELECT p.*, r.room_name FROM color_palettes p JOIN rooms r ON r.id = p.room_id "
            "WHERE r.user_id = ? AND p.is_favorite = 1 ORDER BY p.created_at DESC",
            (session["user_id"],),
        ).fetchall()
        return render_template("history.html", history=items, favorites=favorites)

    @app.route("/history/compare")
    @login_required
    def compare_history():
        db = get_db()
        selected = []
        for key in ("a", "b"):
            history_id = request.args.get(key, type=int)
            if history_id is None:
                abort(404)
            item = db.execute(
                "SELECT h.*, r.room_name, r.room_type, r.image_path FROM design_history h "
                "JOIN rooms r ON r.id = h.room_id WHERE h.id = ? AND r.user_id = ?",
                (history_id, session["user_id"]),
            ).fetchone()
            if item is None:
                abort(404)
            selected.append({
                "record": item,
                "design": json_value(item, "design_json", {}),
            })
        return render_template("compare.html", designs=selected)

    @app.route("/history/<int:history_id>/delete", methods=["POST"])
    @login_required
    def delete_history(history_id):
        db = get_db()
        row = db.execute(
            "SELECT h.id FROM design_history h JOIN rooms r ON r.id = h.room_id "
            "WHERE h.id = ? AND r.user_id = ?", (history_id, session["user_id"]),
        ).fetchone()
        if row is None:
            abort(404)
        db.execute("DELETE FROM design_history WHERE id = ?", (history_id,))
        db.commit()
        flash("Saved design removed from history.", "success")
        return redirect(url_for("history"))

    @app.route("/camera")
    @app.route("/camera-upload", methods=["GET", "POST"])
    @login_required
    def camera_upload():
        if request.method == "POST":
            room_name = request.form.get("room_name", "").strip()
            room_type = request.form.get("room_type", "")
            image_file = request.files.get("room_image")
            if not room_name or len(room_name) > 100:
                flash("Give this room a name (up to 100 characters).", "error")
            elif room_type not in ROOM_TYPES:
                flash("Choose one of the available room types.", "error")
            elif image_file is None or not image_file.filename:
                flash("Capture a room photograph first.", "error")
            else:
                try:
                    saved = save_room_image(image_file, app.config["UPLOAD_FOLDER"], app.config["ALLOWED_EXTENSIONS"])
                except InvalidRoomImage as error:
                    flash(str(error), "error")
                else:
                    db = get_db()
                    cursor = db.execute(
                        "INSERT INTO rooms (user_id, room_name, room_type, image_path) VALUES (?, ?, ?, ?)",
                        (session["user_id"], room_name, room_type, saved["filename"]),
                    )
                    room_id = cursor.lastrowid
                    db.execute(
                        "INSERT INTO uploaded_images (room_id, file_path, original_name, mime_type, width, height) VALUES (?, ?, ?, ?, ?, ?)",
                        (room_id, saved["filename"], saved["original_name"], saved["mime_type"], saved["width"], saved["height"]),
                    )
                    try:
                        result = analyze_room(
                            str(Path(app.config["UPLOAD_FOLDER"]) / saved["filename"]),
                            saved["mime_type"],
                            room_type,
                        )
                    except GeminiServiceError as error:
                        result = demo_analysis(room_type)
                        flash(str(error), "warning")
                    if result is None:
                        result = demo_analysis(room_type)
                        flash("Gemini API key is not configured; showing clearly labeled demo guidance.", "warning")
                    try:
                        result["dominant_colors"] = extract_dominant_colors(
                            str(Path(app.config["UPLOAD_FOLDER"]) / saved["filename"])
                        )
                    except OSError:
                        result["dominant_colors"] = []
                    source = "gemini" if os.getenv("GEMINI_API_KEY") else "demo"
                    db.execute(
                        "INSERT INTO room_analysis (room_id, analysis_json, source) VALUES (?, ?, ?)",
                        (room_id, json.dumps(result, ensure_ascii=True), source),
                    )
                    db.execute("UPDATE rooms SET status = 'analysis' WHERE id = ?", (room_id,))
                    db.commit()
                    return redirect(url_for("analysis", room_id=room_id))
        return render_template("camera.html")

    @app.route("/assistant", methods=["GET", "POST"])
    @app.route("/chat", methods=["GET", "POST"])
    @login_required
    def assistant():
        db = get_db()
        conversation_id = request.args.get("conversation_id", type=int)
        conversation = None
        if conversation_id:
            conversation = db.execute(
                "SELECT * FROM chat_conversations WHERE id = ? AND user_id = ?",
                (conversation_id, session["user_id"]),
            ).fetchone()
            if conversation is None:
                abort(404)
        if request.method == "POST":
            question = request.form.get("message", "").strip()
            if not question:
                flash("Enter a question for the design assistant.", "error")
            else:
                if conversation is None:
                    cursor = db.execute(
                        "INSERT INTO chat_conversations (user_id, title) VALUES (?, ?)",
                        (session["user_id"], question[:60]),
                    )
                    conversation_id = cursor.lastrowid
                history_rows = db.execute(
                    "SELECT sender, message FROM chat_messages "
                    "WHERE conversation_id = ? ORDER BY id DESC LIMIT 10",
                    (conversation_id,),
                ).fetchall()
                history = [{"role": row["sender"], "message": row["message"]} for row in reversed(history_rows)]
                db.execute(
                    "INSERT INTO chat_messages (conversation_id, sender, message) VALUES (?, 'user', ?)",
                    (conversation_id, question),
                )
                db.commit()
                user = db.execute("SELECT preferred_language FROM users WHERE id = ?", (session["user_id"],)).fetchone()
                language = user["preferred_language"] if user else "English"
                try:
                    answer = generate_chat_response(question, language, history)
                except GeminiServiceError as error:
                    answer = None
                    flash(str(error), "warning")
                if answer is None:
                    answer = (
                        "Gemini is not configured. Start with a clear room goal, use one dominant wall color, "
                        "preserve walking paths, and choose furniture that fits measured dimensions."
                    )
                    flash("Built-in assistant guidance is shown because Gemini is unavailable.", "warning")
                db.execute(
                    "INSERT INTO chat_messages (conversation_id, sender, message) VALUES (?, 'assistant', ?)",
                    (conversation_id, answer),
                )
                db.execute(
                    "UPDATE chat_conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (conversation_id,),
                )
                db.commit()
                return redirect(url_for("assistant", conversation_id=conversation_id))
        messages = []
        if conversation:
            messages = db.execute(
                "SELECT * FROM chat_messages WHERE conversation_id = ? ORDER BY id",
                (conversation["id"],),
            ).fetchall()
        return render_template("assistant.html", conversation=conversation, messages=messages)

    @app.route("/chat-history")
    @login_required
    def chat_history():
        conversations = get_db().execute(
            "SELECT * FROM chat_conversations WHERE user_id = ? ORDER BY updated_at DESC",
            (session["user_id"],),
        ).fetchall()
        return render_template("chat_history.html", conversations=conversations)

    @app.route("/chat-history/<int:conversation_id>/delete", methods=["POST"])
    @login_required
    def delete_chat(conversation_id):
        db = get_db()
        row = db.execute(
            "SELECT id FROM chat_conversations WHERE id = ? AND user_id = ?",
            (conversation_id, session["user_id"]),
        ).fetchone()
        if row is None:
            abort(404)
        db.execute("DELETE FROM chat_conversations WHERE id = ?", (conversation_id,))
        db.commit()
        flash("Conversation deleted.", "success")
        return redirect(url_for("chat_history"))

    @app.route("/chat-history/delete-all", methods=["POST"])
    @login_required
    def delete_all_chats():
        get_db().execute("DELETE FROM chat_conversations WHERE user_id = ?", (session["user_id"],))
        get_db().commit()
        flash("All chat history deleted.", "success")
        return redirect(url_for("chat_history"))

    @app.route("/color-advisor")
    @app.route("/budget-planner")
    @login_required
    def advisor_home():
        rooms = get_db().execute(
            "SELECT * FROM rooms WHERE user_id = ? ORDER BY updated_at DESC",
            (session["user_id"],),
        ).fetchall()
        if rooms:
            return redirect(url_for("palette", room_id=rooms[0]["id"]) if request.path == "/color-advisor"
                            else url_for("budget", room_id=rooms[0]["id"]))
        flash("Add a room before using this feature.", "info")
        return redirect(url_for("upload"))

    @app.route("/settings", methods=["GET", "POST"])
    @app.route("/language-settings", methods=["GET", "POST"])
    @login_required
    def settings():
        db = get_db()
        if request.method == "POST":
            language = request.form.get("language", "English")
            if language not in {"English", "Telugu", "Hindi"}:
                flash("Choose a supported language.", "error")
            else:
                db.execute(
                    "UPDATE users SET preferred_language = ? WHERE id = ?",
                    (language, session["user_id"]),
                )
                db.commit()
                flash("Language preference saved.", "success")
                return redirect(url_for("settings"))
        user = db.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        return render_template("settings.html", user=user)

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        db = get_db()
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            if not name or len(name) > 80:
                flash("Enter a valid name (up to 80 characters).", "error")
            else:
                db.execute("UPDATE users SET name = ? WHERE id = ?", (name, session["user_id"]))
                db.commit()
                session["user_name"] = name
                flash("Profile updated.", "success")
                return redirect(url_for("profile"))
        user = db.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
        return render_template("profile.html", user=user)

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            if email:
                flash("If an account exists for that email, password reset instructions would be sent.", "info")
            else:
                flash("Enter your email address.", "error")
        return render_template("forgot_password.html")

    @app.errorhandler(413)
    def file_too_large(_error):
        flash("Image exceeds the 8 MB upload limit.", "error")
        return redirect(url_for("upload"))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
