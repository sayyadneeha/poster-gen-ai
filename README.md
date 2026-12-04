# Poster Gen AI

A web app that generates posters from a title, description and design prompt. Built with Flask, Pillow and Supabase.

## Features
- User registration and login (Supabase Auth)
- Generate a poster image from title, description and design prompt (colour theme picked from words like blue, red, green)
- Posters are saved to a Supabase (PostgreSQL) database
- Personal gallery: each user sees only their own posters
- Download the generated poster

## Tech Stack
Python, Flask, Pillow, Supabase (Auth + PostgreSQL), HTML/CSS

## Setup
1. Clone the repo and install dependencies: `pip install -r requirements.txt`
2. Create a `.env` file with:
   - `SUPABASE_URL`
   - `SUPABASE_KEY` (anon key)
   - `SECRET_KEY` (any long random string)
3. In Supabase, create the `profiles` and `posters` tables (the `posters` table needs a `user_id` column) and enable row level security policies so users can only read and insert their own rows.
4. Run the app: `python app.py`
5. Open http://127.0.0.1:5000

## How to use
1. Register a new account, then log in
2. Enter a title, description and design prompt, then generate
3. Open the gallery to see your saved posters

## Author
sayyadneeha