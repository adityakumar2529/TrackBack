import os
import re
import uuid
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-this-key")

db_url = os.getenv("DATABASE_URL", "sqlite:///trackback.db")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # 8 MB
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
ITEM_STATUSES = ["Lost", "Found", "Claim Pending", "Returned"]
CATEGORIES = [
    "Electronics",
    "Wallets & Cards",
    "Keys",
    "Bags",
    "Clothing",
    "Books",
    "Other",
]

# Common words ignored when matching item titles/descriptions
STOP_WORDS = {
    "the", "and", "with", "for", "from", "was", "has", "have", "that", "this",
    "item", "lost", "found", "near", "floor", "room", "black", "white", "blue",
    "red", "green", "brown", "grey", "gray", "silver", "gold", "dark", "light",
    "small", "large", "big", "new", "old", "made", "china",
}

db = SQLAlchemy(app)


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def parse_coord(val):
    try:
        return float(val) if val not in (None, "") else None
    except ValueError:
        return None


def extract_keywords(text):
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {t for t in tokens if len(t) >= 3 and t not in STOP_WORDS}


def get_current_user():
    uid = session.get("uid")
    return db.session.get(User, uid) if uid else None


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="user", nullable=False)


class Item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(60), nullable=False)
    location = db.Column(db.String(120), nullable=False)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    kind = db.Column(db.String(10), nullable=False)  # lost / found
    status = db.Column(db.String(30), nullable=False)
    image_filename = db.Column(db.String(255), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    claims = db.relationship("Claim", backref="item", cascade="all, delete-orphan")


class Claim(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("item.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    prn = db.Column(db.String(50), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    proof_notes = db.Column(db.Text, nullable=True, default="")
    status = db.Column(db.String(20), default="Pending", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    claimant = db.relationship("User", backref="claims")


@app.context_processor
def inject_user():
    return {"current_user": get_current_user()}


@app.route("/")
def home():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    location = request.args.get("location", "").strip()
    status = request.args.get("status", "").strip()

    query = Item.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(Item.title.ilike(like), Item.description.ilike(like))
        )
    if category:
        query = query.filter(Item.category == category)
    if location:
        query = query.filter(Item.location.ilike(f"%{location}%"))
    if status and status in ITEM_STATUSES:
        query = query.filter(Item.status == status)

    items = query.order_by(Item.id.desc()).all()
    return render_template(
        "home.html",
        items=items,
        q=q,
        selected_category=category,
        selected_location=location,
        selected_status=status,
        categories=CATEGORIES,
        statuses=ITEM_STATUSES,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name, email, password = (
            request.form.get(k, "").strip() for k in ("name", "email", "password")
        )
        if not name or not email or len(password) < 8:
            flash("Enter all details and use a password of at least 8 characters.")
        elif User.query.filter_by(email=email.lower()).first():
            flash("That email is already registered.")
        else:
            is_first_user = User.query.count() == 0
            user = User(
                name=name,
                email=email.lower(),
                password=generate_password_hash(password),
                role="admin" if is_first_user else "user",
            )
            db.session.add(user)
            db.session.commit()
            session["uid"] = user.id
            if is_first_user:
                flash("Admin account created! You can verify claims and manage statuses.")
            return redirect(url_for("home"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(
            email=request.form.get("email", "").strip().lower()
        ).first()
        if user and check_password_hash(user.password, request.form.get("password", "")):
            session["uid"] = user.id
            return redirect(url_for("home"))
        flash("Email or password is incorrect.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/report/<kind>", methods=["GET", "POST"])
def report(kind):
    if kind not in ("lost", "found"):
        return redirect(url_for("home"))
    if "uid" not in session:
        flash("Please log in before submitting a report.")
        return redirect(url_for("login"))

    if request.method == "POST":
        saved_filename = None
        photo = request.files.get("photo")

        if photo and photo.filename:
            if not allowed_file(photo.filename):
                flash("Only PNG, JPG, JPEG, WEBP, or GIF images are allowed.")
                return redirect(url_for("report", kind=kind))

            safe_name = secure_filename(photo.filename)
            unique_name = f"{uuid.uuid4().hex}_{safe_name}"
            photo.save(os.path.join(app.config["UPLOAD_FOLDER"], unique_name))
            saved_filename = unique_name

        lat = parse_coord(request.form.get("latitude"))
        lng = parse_coord(request.form.get("longitude"))
        loc_text = request.form.get("location", "").strip()
        if not loc_text and lat is not None and lng is not None:
            loc_text = f"Pinned ({lat:.5f}, {lng:.5f})"

        item = Item(
            title=request.form["title"],
            description=request.form["description"],
            category=request.form["category"],
            location=loc_text or "Location not specified",
            latitude=lat,
            longitude=lng,
            kind=kind,
            status=kind.title(),
            image_filename=saved_filename,
            user_id=session["uid"],
        )
        db.session.add(item)
        db.session.commit()
        flash("Your report has been added.")
        return redirect(url_for("home"))

    return render_template("report.html", kind=kind)


@app.route("/item/<int:item_id>")
def item_detail(item_id):
    item = db.get_or_404(Item, item_id)
    reporter = db.session.get(User, item.user_id)

    opposite_kind = "found" if item.kind == "lost" else "lost"
    item_words = extract_keywords(f"{item.title} {item.description}")
    item_loc_words = extract_keywords(item.location)

    candidates = Item.query.filter(
        Item.id != item.id,
        Item.kind == opposite_kind,
        Item.status != "Returned",
    ).all()

    scored = []
    for c in candidates:
        c_words = extract_keywords(f"{c.title} {c.description}")
        c_loc_words = extract_keywords(c.location)

        shared_keywords = len(item_words & c_words)
        same_category = c.category == item.category
        same_location = bool(item_loc_words & c_loc_words)

        # Only suggest if they share a specific keyword OR share both category & location
        if shared_keywords >= 1 or (same_category and same_location):
            score = (
                shared_keywords * 4
                + (2 if same_category else 0)
                + (2 if same_location else 0)
            )
            scored.append((score, c.id, c))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    suggestions = [entry[2] for entry in scored[:4]]

    return render_template(
        "item.html",
        item=item,
        reporter=reporter,
        statuses=ITEM_STATUSES,
        suggestions=suggestions,
    )


@app.route("/item/<int:item_id>/claim", methods=["POST"])
def submit_claim(item_id):
    user = get_current_user()
    if not user:
        flash("Please log in before claiming an item.")
        return redirect(url_for("login"))

    item = db.get_or_404(Item, item_id)
    if item.status == "Returned":
        flash("This item has already been returned.")
        return redirect(url_for("item_detail", item_id=item.id))

    prn = request.form.get("prn", "").strip()
    phone = request.form.get("phone", "").strip()
    proof_notes = request.form.get("proof_notes", "").strip()

    if not prn or not phone:
        flash("Please enter both your University PRN and phone number.")
        return redirect(url_for("item_detail", item_id=item.id))

    claim = Claim(
        item_id=item.id,
        user_id=user.id,
        prn=prn,
        phone=phone,
        proof_notes=proof_notes,
        status="Pending",
    )
    if item.status in ("Lost", "Found"):
        item.status = "Claim Pending"

    db.session.add(claim)
    db.session.commit()
    flash("Ownership claim submitted with your PRN and contact number!")
    return redirect(url_for("item_detail", item_id=item.id))


@app.route("/claim/<int:claim_id>/<action>", methods=["POST"])
def review_claim(claim_id, action):
    user = get_current_user()
    if not user or user.role != "admin":
        flash("Admin privileges are required to review claims.")
        return redirect(url_for("home"))

    claim = db.get_or_404(Claim, claim_id)
    if action == "approve":
        claim.status = "Approved"
        claim.item.status = "Returned"
        flash("Claim approved and item status updated to Returned.")
    elif action == "reject":
        claim.status = "Rejected"
        has_pending = any(
            c.id != claim.id and c.status == "Pending" for c in claim.item.claims
        )
        if not has_pending and claim.item.status == "Claim Pending":
            claim.item.status = claim.item.kind.title()
        flash("Claim marked as Rejected.")

    db.session.commit()
    return redirect(url_for("item_detail", item_id=claim.item_id))


@app.route("/item/<int:item_id>/status", methods=["POST"])
def update_item_status(item_id):
    user = get_current_user()
    if not user or user.role != "admin":
        flash("Admin privileges are required to change an item's status.")
        return redirect(url_for("item_detail", item_id=item_id))

    item = db.get_or_404(Item, item_id)
    new_status = request.form.get("status", "").strip()
    if new_status not in ITEM_STATUSES:
        flash("Invalid status selected.")
        return redirect(url_for("item_detail", item_id=item.id))

    item.status = new_status
    if new_status == "Lost":
        item.kind = "lost"
    elif new_status == "Found":
        item.kind = "found"

    db.session.commit()
    flash(f"Item status updated to {new_status}.")
    return redirect(url_for("item_detail", item_id=item.id))


with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(debug=True)