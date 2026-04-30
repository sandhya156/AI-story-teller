from flask import Flask, request, jsonify, render_template, redirect, url_for, flash
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
import google.generativeai as genai

app = Flask(__name__)

app.secret_key = 'AIzaSyBUt2Fd3In9Zvs5qbdEDeij63vQiFA3KW8'


login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# Gemini API
genai.configure(api_key="AIzaSyBUt2Fd3In9Zvs5qbdEDeij63vQiFA3KW8")   # Put your Gemini key here
model = genai.GenerativeModel("gemini-2.0-flash")


# Initialize database
def init_db():
    conn = sqlite3.connect('story.db')
    conn.execute('CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE, password TEXT)')
    conn.execute('CREATE TABLE IF NOT EXISTS stories (id INTEGER PRIMARY KEY, title TEXT, content TEXT, author_id INTEGER, created_at TEXT)')
    conn.execute('CREATE TABLE IF NOT EXISTS ratings (id INTEGER PRIMARY KEY, story_id INTEGER, user_id INTEGER, rating INTEGER)')
    conn.commit()
    conn.close()

init_db()


class User(UserMixin):
    def __init__(self, id, username, password):
        self.id = id
        self.username = username
        self.password = password


@login_manager.user_loader
def load_user(user_id):
    conn = sqlite3.connect('story.db')
    user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    if user:
        return User(user[0], user[1], user[2])
    return None


# Generate story using Gemini
def generate_story(title, characters, genre, length, style, setting, plot_idea, word_count):
    prompt = f"Write a {genre} story titled '{title}'."
    if characters:
        prompt += f" Main characters: {characters}."
    if setting:
        prompt += f" Setting: {setting}."
    if plot_idea:
        prompt += f" Plot idea: {plot_idea}."
    if style:
        prompt += f" Style: {style}."
    prompt += f" Length: {length}, around {word_count} words."

    try:
        response = model.generate_content(prompt)
        story = response.text.strip()
        return story if story else "AI generated empty story. Try again!"
    except Exception as e:
        error = str(e).lower()
        if "quota" in error:
            return "Gemini API Error: Quota exceeded."
        if "key" in error:
            return "Gemini API Error: Invalid API key."
        return f"Gemini API Error: {e}"


@app.route('/')
def landing():
    return render_template('landing.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        conn = sqlite3.connect('story.db')
        user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        conn.close()

        if user and check_password_hash(user[2], password):
            login_user(User(user[0], user[1], user[2]))
            return redirect(url_for('dashboard'))

        flash("Invalid login details.")

    return render_template('login.html')


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        password = generate_password_hash(request.form['password'])

        conn = sqlite3.connect('story.db')
        try:
            conn.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, password))
            conn.commit()
            flash("Account created.")
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash("Username already exists.")
        finally:
            conn.close()

    return render_template('signup.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('landing'))


@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')


@app.route('/generate', methods=['GET', 'POST']) # generate stories
@login_required
def generate():
    story = None
    if request.method == 'POST':
        title = request.form['title']
        characters = request.form.get('characters', "")
        genre = request.form['genre']
        length = request.form['length']
        style = request.form.get('style', "")
        setting = request.form.get('setting', "")
        plot_idea = request.form.get('plot_idea', "")

        word_map = {"short": 150, "medium": 450, "long": 1200}
        word_count = word_map.get(length, 400)

        story = generate_story(title, characters, genre, length, style, setting, plot_idea, word_count)

    return render_template('generate.html', story=story)


@app.route('/add_generated', methods=['POST']) # save ai story
@login_required
def add_generated():
    title = request.form['title']
    content = request.form['content']

    conn = sqlite3.connect('story.db')
    conn.execute(
        'INSERT INTO stories (title, content, author_id, created_at) VALUES (?, ?, ?, ?)',
        (title, content, current_user.id, datetime.now().strftime("%d %b %Y"))
    )
    conn.commit()
    conn.close()

    flash("Generated story added!")
    return redirect(url_for('browse'))


@app.route('/submit', methods=['GET', 'POST']) # submit user story
@login_required
def submit():
    if request.method == 'POST':
        title = request.form['title']
        content = request.form['content']

        conn = sqlite3.connect('story.db')
        conn.execute(
            'INSERT INTO stories (title, content, author_id, created_at) VALUES (?, ?, ?, ?)',
            (title, content, current_user.id, datetime.now().strftime("%d %b %Y"))
        )
        conn.commit()
        conn.close()

        flash("Story submitted!")
        return redirect(url_for('browse'))

    return render_template('submit.html')


@app.route('/browse')
def browse():
    conn = sqlite3.connect('story.db')
    stories = conn.execute("""
        SELECT s.id, s.title, u.username,
               IFNULL(AVG(r.rating), 0), COUNT(r.id), s.created_at, s.author_id
        FROM stories s
        LEFT JOIN users u ON s.author_id = u.id
        LEFT JOIN ratings r ON s.id = r.story_id
        GROUP BY s.id
        ORDER BY s.id DESC
    """).fetchall()
    conn.close()

    formatted_stories = []
    for s in stories:
        raw_date = s[5]  # original timestamp
        try:
            dt = datetime.fromisoformat(raw_date)
            formatted_date = dt.strftime("%d-%m-%Y, %H:%M:%S")
        except:
            formatted_date = raw_date  # fallback

        formatted_stories.append((
            s[0],  # id
            s[1],  # title
            s[2],  # username
            s[3],  # avg rating
            s[4],  # rating count
            formatted_date,  # FIXED date
            s[6]   # author id
        ))

    return render_template("browse.html", stories=formatted_stories)

@app.route('/story/<int:story_id>', methods=['GET', 'POST'])
def story(story_id):
    conn = sqlite3.connect('story.db')
    story = conn.execute("""
        SELECT s.id, s.title, s.content, u.username, 
               s.created_at, IFNULL(AVG(r.rating), 0), COUNT(r.id), s.author_id
        FROM stories s
        LEFT JOIN users u ON s.author_id = u.id
        LEFT JOIN ratings r ON s.id = r.story_id
        WHERE s.id = ?
        GROUP BY s.id
    """, (story_id,)).fetchone()
    conn.close()

    if not story:
        return "Story not found", 404

    if request.method == 'POST' and current_user.is_authenticated:
        rating = int(request.form['rating'])
        conn = sqlite3.connect('story.db')
        conn.execute("INSERT OR REPLACE INTO ratings (story_id, user_id, rating) VALUES (?, ?, ?)",
                     (story_id, current_user.id, rating))
        conn.commit()
        conn.close()
        flash("Rating submitted!")
        return redirect(url_for('story', story_id=story_id))

    return render_template('story.html', story=story)


# DELETE STORY ROUTE
@app.route('/delete/<int:story_id>', methods=['POST'])
@login_required
def delete_story(story_id):
    conn = sqlite3.connect('story.db')
    s = conn.execute("SELECT author_id FROM stories WHERE id=?", (story_id,)).fetchone()

    if not s:
        flash("Story not found.")
        return redirect(url_for('browse'))

    if s[0] != current_user.id:
        flash("You cannot delete this story.")
        return redirect(url_for('browse'))

    conn.execute("DELETE FROM ratings WHERE story_id=?", (story_id,))
    conn.execute("DELETE FROM stories WHERE id=?", (story_id,))
    conn.commit()
    conn.close()

    flash("Story deleted successfully!")
    return redirect(url_for('browse'))
@app.route('/delete_selected', methods=['POST'])
@login_required
def delete_selected():
    ids = request.form.getlist("delete_ids")  # list of story ids as strings

    if not ids:
        flash("No stories selected.")
        return redirect(url_for('browse'))

    conn = sqlite3.connect('story.db')
    # ensure we only delete stories owned by current user
    for sid in ids:
        try:
            sid_int = int(sid)
        except ValueError:
            continue
        owner = conn.execute("SELECT author_id FROM stories WHERE id = ?", (sid_int,)).fetchone()
        if not owner:
            continue
        if owner[0] != current_user.id:
            # skip any story not owned by current user
            continue
        # delete ratings and story
        conn.execute("DELETE FROM ratings WHERE story_id = ?", (sid_int,))
        conn.execute("DELETE FROM stories WHERE id = ?", (sid_int,))

    conn.commit()
    conn.close()

    flash(f"Selected stories deleted.")
    return redirect(url_for('browse'))
@app.route('/delete_stories', methods=['GET', 'POST']) # multiple stories delete
@login_required
def delete_stories():
    conn = sqlite3.connect('story.db')

    if request.method == 'POST':
        ids = request.form.getlist("delete_ids")
        for sid in ids:
            conn.execute("DELETE FROM ratings WHERE story_id=?", (sid,))
            conn.execute("DELETE FROM stories WHERE id=?", (sid,))
        conn.commit()
        conn.close()
        flash("Selected stories deleted successfully.")
        return redirect(url_for('browse'))

    # GET → show only user's own stories
    stories = conn.execute("""
        SELECT id, title, created_at
        FROM stories
        WHERE author_id = ?
        ORDER BY created_at DESC
    """, (current_user.id,)).fetchall()

    conn.close()
    return render_template("delete_stories.html", stories=stories)




@app.route('/share/<int:story_id>')
def share(story_id):
    return jsonify({"share_url": url_for("story", story_id=story_id, _external=True)})


if __name__ == "__main__":
    app.run(debug=True)
