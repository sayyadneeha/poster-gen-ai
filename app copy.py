import os
from flask import Flask, render_template, request, redirect, session, flash
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")  # anon key

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)


def user_client():
    """Supabase client that acts as the logged-in user (so RLS passes)."""
    client = create_client(SUPABASE_URL, SUPABASE_KEY)
    client.postgrest.auth(session["access_token"])
    return client


@app.route("/")
def home():
    if "user_id" not in session:
        return redirect("/login")
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]
        full_name = request.form["full_name"]
        try:
            res = supabase.auth.sign_up({"email": email, "password": password})
            if res.user:
                # If email confirmation is ON, there is no session yet.
                # Profile is created on first login instead.
                session["pending_name"] = full_name
                flash("Registered! Please login.")
                return redirect("/login")
        except Exception as e:
            flash(f"Register error: {e}")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            res = supabase.auth.sign_in_with_password({
                "email": request.form["email"],
                "password": request.form["password"],
            })
            session["user_id"] = res.user.id
            session["access_token"] = res.session.access_token

            # create profile row if missing
            client = user_client()
            existing = client.table("profiles").select("id").eq("id", res.user.id).execute()
            if not existing.data:
                client.table("profiles").insert({
                    "id": res.user.id,
                    "full_name": session.pop("pending_name", request.form["email"]),
                }).execute()
            return redirect("/")
        except Exception as e:
            flash(f"Login error: {e}")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/generate", methods=["POST"])
def generate():
    if "user_id" not in session:
        return redirect("/login")

    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    prompt = request.form.get("prompt", "").strip()
    design_prompt = prompt

    # ---- Mee existing poster generation logic ikkada ----
    # (poster HTML/CSS ni render chese part)
    # -----------------------------------------------------

    try:
        res = user_client().table("posters").insert({
            "user_id": session["user_id"],
            "title": title,
            "description": description,
            "prompt": prompt,
            "design_prompt": design_prompt,
        }).execute()
        print("INSERT OK:", res.data)
    except Exception as e:
        print("SUPABASE ERROR:", e)

    # Mee existing result template peru ikkada marchandi
    return render_template(
        "result.html", title=title, description=description, prompt=prompt
    )


@app.route("/my-posters")
def my_posters():
    if "user_id" not in session:
        return redirect("/login")
    res = user_client().table("posters").select("*").order("created_at", desc=True).execute()
    return {"posters": res.data}


if __name__ == "__main__":
    app.run(debug=True)
