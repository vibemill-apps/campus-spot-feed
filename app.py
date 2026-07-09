import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-change-me')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///studyhub.db')

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# ----- Models -----
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    posts = db.relationship('Post', backref='author', lazy='dynamic')
    comments = db.relationship('Comment', backref='author', lazy='dynamic')
    reactions = db.relationship('Reaction', backref='user', lazy='dynamic')

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    location = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    noise_level = db.Column(db.Integer, default=3)  # 1-5
    wifi_quality = db.Column(db.Integer, default=3)  # 1-5
    seat_availability = db.Column(db.Integer, default=3)  # 1-5
    vibe = db.Column(db.String(50), default='casual')  # cramming / casual
    photo_url = db.Column(db.String(500), default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    comments = db.relationship('Comment', backref='post', lazy='dynamic', cascade='all, delete-orphan')
    reactions = db.relationship('Reaction', backref='post', lazy='dynamic', cascade='all, delete-orphan')

    def reaction_count(self):
        return self.reactions.count()

    def comment_count(self):
        return self.comments.count()

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=True)
    replies = db.relationship('Comment', backref=db.backref('parent', remote_side=[id]), lazy='dynamic')

class Reaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reaction_type = db.Column(db.String(20), default='upvote')  # upvote / fire / book
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('user_id', 'post_id', 'reaction_type'),)

with app.app_context():
    db.create_all()

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ----- Filtering & helper -----
BLOCKED_WORDS = ['spam', 'badword', 'slur']

def clean_text(text):
    for word in BLOCKED_WORDS:
        if word in text.lower():
            return None
    return text

# ----- Routes -----
@app.route('/')
def feed():
    vibe_filter = request.args.get('vibe', '')
    time_filter = request.args.get('time', '')
    query = Post.query.order_by(Post.created_at.desc())
    if vibe_filter in ('cramming', 'casual'):
        query = query.filter_by(vibe=vibe_filter)
    if time_filter == 'today':
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        query = query.filter(Post.created_at >= today_start)
    elif time_filter == 'week':
        from datetime import timedelta
        week_ago = datetime.utcnow() - timedelta(days=7)
        query = query.filter(Post.created_at >= week_ago)
    posts = query.all()
    return render_template('feed.html', posts=posts, vibe_filter=vibe_filter, time_filter=time_filter)

@app.route('/posts/<int:post_id>')
def post_detail(post_id):
    post = Post.query.get_or_404(post_id)
    comments = Comment.query.filter_by(post_id=post_id, parent_id=None).order_by(Comment.created_at.asc()).all()
    return render_template('post.html', post=post, comments=comments)

@app.route('/new', methods=['GET', 'POST'])
@login_required
def new_post():
    if request.method == 'POST':
        content = request.form.get('content', '').strip()
        title = request.form.get('title', '').strip()
        location = request.form.get('location', '').strip()
        noise = int(request.form.get('noise_level', 3))
        wifi = int(request.form.get('wifi_quality', 3))
        seats = int(request.form.get('seat_availability', 3))
        vibe = request.form.get('vibe', 'casual')
        photo = request.form.get('photo_url', '')
        if not title or not location or not content:
            flash('Title, location, and content are required.')
            return redirect(url_for('new_post'))
        cleaned = clean_text(content)
        if cleaned is None:
            flash('Your post contains blocked words and cannot be submitted.')
            return redirect(url_for('new_post'))
        post = Post(
            title=title,
            location=location,
            content=cleaned,
            noise_level=noise,
            wifi_quality=wifi,
            seat_availability=seats,
            vibe=vibe,
            photo_url=photo,
            user_id=current_user.id
        )
        db.session.add(post)
        db.session.commit()
        return redirect(url_for('feed'))
    return render_template('new_post.html')

@app.route('/posts/<int:post_id>/comment', methods=['POST'])
@login_required
def add_comment(post_id):
    post = Post.query.get_or_404(post_id)
    content = request.form.get('content', '').strip()
    parent_id = request.form.get('parent_id', type=int)
    if not content:
        flash('Comment cannot be empty.')
        return redirect(url_for('post_detail', post_id=post_id))
    cleaned = clean_text(content)
    if cleaned is None:
        flash('Your comment contains blocked words.')
        return redirect(url_for('post_detail', post_id=post_id))
    comment = Comment(content=cleaned, user_id=current_user.id, post_id=post_id, parent_id=parent_id)
    db.session.add(comment)
    db.session.commit()
    return redirect(url_for('post_detail', post_id=post_id))

@app.route('/posts/<int:post_id>/react', methods=['POST'])
@login_required
def react(post_id):
    post = Post.query.get_or_404(post_id)
    rtype = request.form.get('type', 'upvote')
    existing = Reaction.query.filter_by(user_id=current_user.id, post_id=post_id, reaction_type=rtype).first()
    if existing:
        db.session.delete(existing)
    else:
        reaction = Reaction(user_id=current_user.id, post_id=post_id, reaction_type=rtype)
        db.session.add(reaction)
    db.session.commit()
    return redirect(request.referrer or url_for('feed'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        user = User.query.filter_by(username=username).first()
        if user and user.password == password:
            login_user(user)
            return redirect(url_for('feed'))
        flash('Invalid username or password.')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        if not username or not password:
            flash('Username and password required.')
            return redirect(url_for('register'))
        if User.query.filter_by(username=username).first():
            flash('Username already taken.')
            return redirect(url_for('register'))
        user = User(username=username, password=password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        return redirect(url_for('feed'))
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('feed'))

if __name__ == '__main__':
    app.run(debug=True)
# fix later
