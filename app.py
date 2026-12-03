import logging
import math
import os
import secrets
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask, render_template_string, request, url_for
from PIL import Image, ImageDraw, ImageFont
from supabase import create_client

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

app = Flask(__name__)
# Falls back to a random key so the app still starts if FLASK_SECRET_KEY is missing
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)

# Limits for user input
MAX_TITLE = 120
MAX_DESCRIPTION = 600
MAX_PROMPT = 300

# ---------------------------------------------------------------------------
# Supabase
# ---------------------------------------------------------------------------
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

supabase = None
if SUPABASE_URL and SUPABASE_KEY:
    try:
        supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
        log.info("Supabase client initialized.")
    except Exception as e:
        log.error("Supabase connection error: %s", e)
else:
    log.warning("SUPABASE_URL / SUPABASE_KEY not set. Running without database.")

# ---------------------------------------------------------------------------
# Poster folder
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
POSTER_FOLDER = os.path.join(BASE_DIR, "static", "generated_posters")
os.makedirs(POSTER_FOLDER, exist_ok=True)


# ---------------------------------------------------------------------------
# Image helpers
# ---------------------------------------------------------------------------
def get_font(size, bold=False):
    """Try common fonts (Windows, Linux, Mac); fall back to Pillow default."""
    candidates = (
        ["arialbd.ttf", "DejaVuSans-Bold.ttf", "Helvetica.ttc"]
        if bold
        else ["arial.ttf", "DejaVuSans.ttf", "Helvetica.ttc"]
    )

    for font in candidates:
        try:
            return ImageFont.truetype(font, size)
        except OSError:
            continue

    try:
        # Pillow >= 10.1 supports a size for the default font
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def get_colors(prompt):
    """Pick gradient colours from the keyword that appears first in the prompt."""
    prompt = prompt.lower()

    themes = [
        (("water", "blue", "ocean", "sea"), (10, 70, 150), (20, 180, 220)),
        (("green", "nature", "forest", "tree"), (10, 80, 40), (100, 190, 90)),
        (("red",), (120, 10, 30), (240, 80, 80)),
        (("orange",), (150, 50, 10), (255, 170, 50)),
        (("purple",), (60, 20, 110), (180, 80, 210)),
    ]

    best = None  # (position, color1, color2)
    for keywords, c1, c2 in themes:
        for kw in keywords:
            pos = prompt.find(kw)
            if pos != -1 and (best is None or pos < best[0]):
                best = (pos, c1, c2)

    if best:
        return best[1], best[2]

    return (35, 20, 100), (100, 80, 200)


def text_width(draw, text, font):
    return draw.textbbox((0, 0), text, font=font)[2]


def wrap_text(draw, text, font, max_width, max_lines=None):
    """Wrap text to max_width. If max_lines is hit, the last line ends with '...'."""
    lines = []
    current = ""

    for word in text.split():
        test = (current + " " + word).strip()

        if text_width(draw, test, font) <= max_width:
            current = test
            continue

        if current:
            lines.append(current)
        current = word

    if current:
        lines.append(current)

    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and text_width(draw, last + "...", font) > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "..."

    return lines


def truncate_to_width(draw, text, font, max_width):
    """Cut a single line of text so it fits in max_width."""
    if text_width(draw, text, font) <= max_width:
        return text

    while text and text_width(draw, text + "...", font) > max_width:
        text = text[:-1]

    return text.rstrip() + "..."


def draw_cloud(draw, x, y, scale=1.0):
    """Simple cloud made of overlapping ellipses."""
    parts = [(0, 20, 70, 70), (40, 0, 120, 70), (90, 20, 160, 70), (20, 35, 140, 78)]
    for x1, y1, x2, y2 in parts:
        draw.ellipse(
            (x + x1 * scale, y + y1 * scale, x + x2 * scale, y + y2 * scale),
            fill=(240, 248, 255),
        )


def draw_sun(draw, cx, cy, radius):
    """Sun with rays."""
    for i in range(12):
        angle = math.radians(i * 30)
        x1 = cx + math.cos(angle) * (radius + 8)
        y1 = cy + math.sin(angle) * (radius + 8)
        x2 = cx + math.cos(angle) * (radius + 28)
        y2 = cy + math.sin(angle) * (radius + 28)
        draw.line((x1, y1, x2, y2), fill=(255, 225, 90), width=5)

    draw.ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius), fill=(255, 214, 64)
    )


def draw_tree(draw, x, base_y, height):
    """Tree with a brown trunk and a round green crown."""
    trunk_w = height * 0.06
    draw.rectangle(
        (x - trunk_w, base_y - height * 0.38, x + trunk_w, base_y),
        fill=(101, 67, 33),
    )

    crown_r = height * 0.3
    crowns = [
        (x - height * 0.2, base_y - height * 0.5, (22, 100, 45)),
        (x + height * 0.2, base_y - height * 0.5, (22, 100, 45)),
        (x, base_y - height * 0.62, (34, 139, 54)),
    ]
    for cx, cy, color in crowns:
        draw.ellipse(
            (cx - crown_r, cy - crown_r, cx + crown_r, cy + crown_r),
            fill=color,
            outline=(10, 60, 25),
            width=2,
        )


def draw_flower(draw, x, base_y, petal_color):
    """Flower with a stem, 5 petals and a yellow centre."""
    center_y = base_y - 30
    draw.line((x, base_y, x, center_y), fill=(20, 110, 40), width=3)

    for i in range(5):
        angle = math.radians(i * 72 - 90)
        px = x + math.cos(angle) * 8
        py = center_y + math.sin(angle) * 8
        draw.ellipse((px - 6, py - 6, px + 6, py + 6), fill=petal_color)

    draw.ellipse((x - 5, center_y - 5, x + 5, center_y + 5), fill=(255, 214, 64))


def draw_scenery(draw, prompt):
    """Draw sun, clouds, hills, trees and flowers when the prompt mentions them."""
    p = prompt.lower()

    has_tree = "tree" in p or "forest" in p
    has_flower = "flower" in p
    has_sun = "sun" in p
    has_sky = "sky" in p or "cloud" in p

    # Sun (inside the top-right circle decoration)
    if has_sun:
        draw_sun(draw, 710, 200, 55)

    # Clouds (top area, above the title)
    if has_sky:
        draw_cloud(draw, 50, 60, 1.0)
        draw_cloud(draw, 240, 140, 0.8)
        draw_cloud(draw, 420, 50, 0.7)

    # Hills + trees + flowers (bottom area)
    if has_tree or has_flower:
        draw.ellipse((-200, 915, 520, 1200), fill=(30, 120, 50))
        draw.ellipse((280, 930, 1000, 1200), fill=(20, 100, 45))

    if has_tree:
        draw_tree(draw, 500, 985, 140)
        draw_tree(draw, 625, 990, 160)
        draw_tree(draw, 745, 985, 125)

    if has_flower:
        colors = [
            (255, 105, 180),
            (255, 200, 40),
            (255, 255, 255),
            (255, 120, 60),
            (200, 100, 255),
        ]
        for i, x in enumerate(range(40, 790, 60)):
            draw_flower(draw, x, 995 - (i % 2) * 4, colors[i % len(colors)])


def generate_poster(title, description, prompt):
    width, height = 800, 1000

    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)

    color1, color2 = get_colors(prompt)

    # Gradient background
    for y in range(height):
        ratio = y / height
        color = tuple(
            int(color1[i] * (1 - ratio) + color2[i] * ratio) for i in range(3)
        )
        draw.line((0, y, width, y), fill=color)

    # Decorations
    draw.ellipse((570, 60, 850, 340), outline="white", width=5)
    draw.ellipse((-100, 700, 200, 1000), outline="white", width=5)

    # Scenery (sun, clouds, hills, trees, flowers) based on the prompt
    draw_scenery(draw, prompt)

    title_font = get_font(65, bold=True)
    desc_font = get_font(30)
    small_font = get_font(22, bold=True)

    # Title (max 3 lines so it never runs into the description)
    y = 300
    for line in wrap_text(draw, title, title_font, 680, max_lines=3):
        draw.text((60, y), line, fill="white", font=title_font)
        y += 85

    # Description (only as many lines as fit above the prompt box at y=750)
    y += 35
    desc_line_height = 45
    desc_max_lines = max(1, (730 - y) // desc_line_height)

    for line in wrap_text(draw, description, desc_font, 680, max_lines=desc_max_lines):
        draw.text((60, y), line, fill="white", font=desc_font)
        y += desc_line_height

    # Design prompt box
    draw.rounded_rectangle((50, 750, 750, 830), radius=20, outline="white", width=2)
    draw.text(
        (75, 775),
        truncate_to_width(draw, prompt, small_font, 640),
        fill="white",
        font=small_font,
    )

    # Footer
    draw.text((60, 920), "CREATED WITH POSTER GEN AI", fill="white", font=small_font)

    filename = "poster_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".png"
    image.save(os.path.join(POSTER_FOLDER, filename))

    return filename


# ---------------------------------------------------------------------------
# HTML templates
# ---------------------------------------------------------------------------
HOME_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Poster Gen AI</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {
            background: linear-gradient(135deg, #141e30, #243b55);
            color: white;
            font-family: Arial, sans-serif;
            text-align: center;
            padding: 30px;
        }
        .container {
            background: #ffffff18;
            padding: 30px;
            border-radius: 20px;
            max-width: 550px;
            margin: auto;
        }
        input, textarea {
            width: 90%;
            padding: 15px;
            margin: 12px 0;
            border-radius: 8px;
            border: none;
            box-sizing: border-box;
            font-size: 16px;
            font-family: inherit;
        }
        textarea { min-height: 100px; }
        button {
            padding: 15px 35px;
            background: #ff4b91;
            color: white;
            border: none;
            border-radius: 10px;
            cursor: pointer;
            font-size: 17px;
        }
        button:hover { background: #e63c80; }
        .link { color: #ff9ccc; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Poster Gen AI</h1>
        <p>Create beautiful posters easily</p>

        <form action="{{ url_for('generate') }}" method="POST">
            <input type="text" name="title" placeholder="Enter poster title"
                   maxlength="{{ max_title }}" required>

            <textarea name="description" placeholder="Enter poster description"
                      maxlength="{{ max_description }}" required></textarea>

            <textarea name="prompt" placeholder="Describe your poster design (e.g. blue water theme)"
                      maxlength="{{ max_prompt }}" required></textarea>

            <button type="submit">Generate Poster</button>
        </form>

        <p><a class="link" href="{{ url_for('gallery') }}">View Gallery</a></p>
    </div>
</body>
</html>
"""

RESULT_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Poster Generated</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {
            background: #15152b;
            color: white;
            font-family: Arial, sans-serif;
            text-align: center;
            padding: 30px;
        }
        img {
            width: 450px;
            max-width: 90%;
            border-radius: 15px;
            margin: 20px;
        }
        a {
            display: inline-block;
            padding: 13px 25px;
            background: #ff4b91;
            color: white;
            text-decoration: none;
            border-radius: 8px;
            margin: 10px;
        }
        .status {
            background: #ffffff18;
            padding: 15px;
            border-radius: 10px;
            margin: 20px auto;
            max-width: 550px;
        }
    </style>
</head>
<body>
    <h1>Poster Generated Successfully!</h1>
    <h2>{{ title }}</h2>

    <img src="{{ image_url }}" alt="Generated Poster">

    <p>{{ description }}</p>

    <div class="status">{{ db_status }}</div>

    <a href="{{ image_url }}" download>Download Poster</a>
    <a href="{{ url_for('home') }}">Create Another Poster</a>
    <a href="{{ url_for('gallery') }}">View Gallery</a>
</body>
</html>
"""

ERROR_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Error</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {
            background: #15152b;
            color: white;
            font-family: Arial, sans-serif;
            text-align: center;
            padding: 30px;
        }
        a {
            display: inline-block;
            padding: 13px 25px;
            background: #ff4b91;
            color: white;
            text-decoration: none;
            border-radius: 8px;
            margin: 10px;
        }
    </style>
</head>
<body>
    <h2>{{ heading }}</h2>
    <p>{{ message }}</p>
    <a href="{{ url_for('home') }}">Go Back</a>
</body>
</html>
"""


GALLERY_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Poster Gallery</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {
            background: #15152b;
            color: white;
            font-family: Arial, sans-serif;
            text-align: center;
            padding: 30px;
        }
        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
            gap: 20px;
            max-width: 1100px;
            margin: 25px auto;
        }
        .card {
            background: #ffffff18;
            border-radius: 15px;
            padding: 12px;
            text-align: left;
        }
        .card img {
            width: 100%;
            border-radius: 10px;
            display: block;
        }
        .card h3 { margin: 12px 0 6px; font-size: 18px; }
        .card p { margin: 0; font-size: 14px; color: #ccc; }
        a.btn {
            display: inline-block;
            padding: 13px 25px;
            background: #ff4b91;
            color: white;
            text-decoration: none;
            border-radius: 8px;
            margin: 10px;
        }
        .msg {
            background: #ffffff18;
            padding: 15px;
            border-radius: 10px;
            max-width: 550px;
            margin: 20px auto;
        }
    </style>
</head>
<body>
    <h1>Poster Gallery</h1>
    <a class="btn" href="{{ url_for('home') }}">Create New Poster</a>

    {% if error %}
        <div class="msg">{{ error }}</div>
    {% elif not posters %}
        <div class="msg">No posters yet. Create your first poster!</div>
    {% else %}
        <div class="grid">
            {% for p in posters %}
            <div class="card">
                <a href="{{ p.image_url }}" target="_blank">
                    <img src="{{ p.image_url }}" alt="{{ p.title }}">
                </a>
                <h3>{{ p.title }}</h3>
                <p>{{ p.description }}</p>
            </div>
            {% endfor %}
        </div>
    {% endif %}
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def home():
    return render_template_string(
        HOME_TEMPLATE,
        max_title=MAX_TITLE,
        max_description=MAX_DESCRIPTION,
        max_prompt=MAX_PROMPT,
    )


@app.route("/generate", methods=["POST"])
def generate():
    try:
        title = request.form.get("title", "").strip()[:MAX_TITLE]
        description = request.form.get("description", "").strip()[:MAX_DESCRIPTION]
        prompt = request.form.get("prompt", "").strip()[:MAX_PROMPT]

        if not title or not description or not prompt:
            return (
                render_template_string(
                    ERROR_TEMPLATE,
                    heading="Missing Fields",
                    message="Please fill in all fields.",
                ),
                400,
            )

        # Generate poster image
        filename = generate_poster(title, description, prompt)
        image_url = url_for("static", filename="generated_posters/" + filename)

        # Save poster details to Supabase
        if supabase:
            try:
                supabase.table("posters").insert(
                    {
                        "title": title,
                        "description": description,
                        "prompt": prompt,
                        "image_filename": filename,
                    }
                ).execute()
                db_status = "Poster generated and details saved to Supabase."
            except Exception as db_error:
                log.error("Supabase insert error: %s", db_error)
                db_status = (
                    "Poster generated successfully, but the database save failed. "
                    "Check the terminal for details."
                )
        else:
            db_status = (
                "Poster generated locally. Supabase connection is not configured."
            )

        return render_template_string(
            RESULT_TEMPLATE,
            title=title,
            description=description,
            image_url=image_url,
            db_status=db_status,
        )

    except Exception as e:
        log.exception("Poster generation error: %s", e)
        return (
            render_template_string(
                ERROR_TEMPLATE,
                heading="Poster Generation Error",
                message="Something went wrong while creating your poster. Please try again.",
            ),
            500,
        )


@app.route("/gallery")
def gallery():
    posters = []
    error = None

    if not supabase:
        error = "Supabase connection is not configured."
    else:
        try:
            try:
                result = (
                    supabase.table("posters")
                    .select("*")
                    .order("created_at", desc=True)
                    .limit(50)
                    .execute()
                )
            except Exception:
                # Table may not have a created_at column
                result = supabase.table("posters").select("*").limit(50).execute()

            for row in result.data or []:
                filename = os.path.basename(row.get("image_filename") or "")

                # Skip rows whose image file is not on this computer
                if not filename or not os.path.exists(
                    os.path.join(POSTER_FOLDER, filename)
                ):
                    continue

                description = row.get("description") or ""
                if len(description) > 120:
                    description = description[:120].rstrip() + "..."

                posters.append(
                    {
                        "title": row.get("title") or "Untitled",
                        "description": description,
                        "image_url": url_for(
                            "static", filename="generated_posters/" + filename
                        ),
                    }
                )
        except Exception as e:
            log.error("Gallery load error: %s", e)
            error = "Could not load posters. Check the terminal for details."

    return render_template_string(GALLERY_TEMPLATE, posters=posters, error=error)


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    app.run(
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
        host="127.0.0.1",
        port=int(os.getenv("PORT", 5000)),
    )
