import os
import uuid
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session
from PIL import Image, ImageDraw, ImageFont
from supabase import create_client

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")  # anon key

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or "dev-only-secret"

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

POSTER_DIR = os.path.join(app.root_path, "static", "posters")
os.makedirs(POSTER_DIR, exist_ok=True)


# ---------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------
def user_client():
    """Supabase client that acts as the logged-in user (so RLS passes)."""
    client = create_client(SUPABASE_URL, SUPABASE_KEY)
    client.postgrest.auth(session["access_token"])
    return client


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login")
        return f(*args, **kwargs)

    return wrapper


def token_expired(error):
    text = str(error).lower()
    return "jwt" in text or "expired" in text


# ---------------------------------------------------------------
# Poster generation (Pillow)
# ---------------------------------------------------------------
# Design prompt lo ee words unte aa colors vaadutundi
THEMES = {
    "blue": ((20, 60, 160), (90, 180, 255)),
    "red": ((140, 15, 30), (255, 100, 80)),
    "green": ((10, 90, 50), (110, 220, 140)),
    "purple": ((70, 25, 130), (190, 120, 255)),
    "orange": ((170, 70, 10), (255, 180, 70)),
    "pink": ((170, 30, 100), (255, 150, 200)),
    "yellow": ((160, 120, 0), (255, 225, 90)),
    "dark": ((10, 10, 20), (60, 60, 90)),
    "black": ((0, 0, 0), (50, 50, 60)),
}
DEFAULT_THEME = ((40, 30, 120), (140, 80, 220))


def pick_theme(prompt):
    prompt = (prompt or "").lower()
    for word, colors in THEMES.items():
        if word in prompt:
            return colors
    return DEFAULT_THEME


def load_font(size, bold=False):
    names = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold else ["arial.ttf", "DejaVuSans.ttf"]
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def make_gradient(width, height, top, bottom):
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / (height - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        draw.line([(0, y), (width, y)], fill=color)
    return img


def wrap_text(draw, text, font, max_width):
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def draw_centered(draw, lines, font, y, width, fill, line_gap):
    for line in lines:
        w = draw.textlength(line, font=font)
        draw.text(((width - w) / 2, y), line, font=font, fill=fill)
        bbox = draw.textbbox((0, 0), line, font=font)
        y += (bbox[3] - bbox[1]) + line_gap
    return y


def generate_poster_image(title, description, design_prompt, stem):
    """Poster image create chesi static/posters/<stem>.png ga save chestundi."""
    W, H = 800, 1200
    top, bottom = pick_theme(design_prompt)
    base = make_gradient(W, H, top, bottom).convert("RGBA")

    # decorative circles
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.ellipse((-150, -150, 400, 400), fill=(255, 255, 255, 30))
    odraw.ellipse((450, 800, 1000, 1350), fill=(255, 255, 255, 30))
    odraw.ellipse((500, 100, 760, 360), fill=(255, 255, 255, 20))
    img = Image.alpha_composite(base, overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    margin = 70
    max_w = W - 2 * margin

    # title: font size taggistu 4 lines lo fit chestam
    title_font, title_lines = None, []
    for size in (88, 76, 64, 52, 44):
        title_font = load_font(size, bold=True)
        title_lines = wrap_text(draw, title, title_font, max_w)
        if len(title_lines) <= 4:
            break

    y = 260
    y = draw_centered(draw, title_lines, title_font, y, W, "white", 18)

    # divider
    y += 30
    draw.line([(W / 2 - 80, y), (W / 2 + 80, y)], fill="white", width=5)
    y += 50

    # description
    desc_font = load_font(36)
    desc_lines = wrap_text(draw, description, desc_font, max_w)[:10]
    draw_centered(draw, desc_lines, desc_font, y, W, (240, 240, 240), 14)

    # footer
    footer_font = load_font(26)
    footer = "Poster Gen AI"
    fw = draw.textlength(footer, font=footer_font)
    draw.text(((W - fw) / 2, H - 80), footer, font=footer_font, fill=(255, 255, 255))

    filename = f"{stem}.png"
    img.save(os.path.join(POSTER_DIR, filename))
    return filename


# ---------------------------------------------------------------
# Auth routes
# ---------------------------------------------------------------
@app.route("/")
@login_required
def home():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form["email"].strip()
        password = request.form["password"]
        full_name = request.form["full_name"].strip()
        try:
            res = supabase.auth.sign_up(
                {
                    "email": email,
                    "password": password,
                    "options": {"data": {"full_name": full_name}},
                }
            )
            if res.user and getattr(res.user, "identities", None) == []:
                flash("Ee email already registered. Login cheyyi.")
                return redirect("/login")
            if res.user:
                flash("Registered! Ippudu login chey.")
                return redirect("/login")
        except Exception as e:
            flash(f"Register error: {e}")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip()
        try:
            res = supabase.auth.sign_in_with_password(
                {"email": email, "password": request.form["password"]}
            )
            session["user_id"] = res.user.id
            session["access_token"] = res.session.access_token
            session["email"] = res.user.email

            # profile row create cheyyi (first login ki)
            full_name = (res.user.user_metadata or {}).get("full_name") or email
            client = user_client()
            existing = client.table("profiles").select("id").eq("id", res.user.id).execute()
            if not existing.data:
                client.table("profiles").insert(
                    {"id": res.user.id, "full_name": full_name}
                ).execute()
            return redirect("/")
        except Exception as e:
            session.clear()
            flash(f"Login error: {e}")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ---------------------------------------------------------------
# Poster routes
# ---------------------------------------------------------------
@app.route("/generate", methods=["POST"])
@login_required
def generate():
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    prompt = request.form.get("prompt", "").strip()
    design_prompt = prompt

    if not title:
        flash("Title ivvu.")
        return redirect("/")

    # 1) Supabase lo save chesi id teesukuntam
    poster_id = None
    try:
        res = user_client().table("posters").insert(
            {
                "user_id": session["user_id"],
                "title": title,
                "description": description,
                "prompt": prompt,
                "design_prompt": design_prompt,
            }
        ).execute()
        print("INSERT OK:", res.data)
        if res.data:
            poster_id = res.data[0].get("id")
    except Exception as e:
        print("SUPABASE ERROR:", e)
        if token_expired(e):
            session.clear()
            flash("Session expire ayyindi. Malli login cheyyi.")
            return redirect("/login")
        flash("Poster save avvaledu, malli try cheyyi.")

    # 2) Image generate chesi <id>.png ga save chestam
    stem = str(poster_id) if poster_id else uuid.uuid4().hex
    image_file = generate_poster_image(title, description, design_prompt, stem)

    return render_template(
        "result.html",
        title=title,
        description=description,
        prompt=prompt,
        image_file=image_file,
    )


@app.route("/gallery")
@login_required
def gallery():
    posters = []
    try:
        res = (
            user_client()
            .table("posters")
            .select("*")
            .eq("user_id", session["user_id"])
            .order("created_at", desc=True)
            .execute()
        )
        posters = res.data or []
    except Exception as e:
        print("GALLERY ERROR:", e)
        if token_expired(e):
            session.clear()
            flash("Session expire ayyindi. Malli login cheyyi.")
            return redirect("/login")
        flash("Gallery load avvaledu.")

    # prathi poster ki image file undo ledo check chesi image_file set chestam
    for p in posters:
        filename = f"{p.get('id')}.png"
        p["image_file"] = filename if os.path.exists(os.path.join(POSTER_DIR, filename)) else None

    return render_template("gallery.html", posters=posters)


if __name__ == "__main__":
    app.run(debug=True)
