from datetime import datetime, timedelta, date
from functools import wraps
import io
import os

from flask import render_template, redirect, url_for, request, flash, send_file, abort, session, jsonify
from flask_bcrypt import Bcrypt
from flask_login import login_user, login_required, logout_user, current_user
from sqlalchemy import case, or_
from werkzeug.utils import secure_filename

from app import app
from models import db, User, Post, Comment, Category, Tag, post_likes, post_favorites, user_follows, comment_likes, ViewEvent, FollowEvent, post_tags, Notification

bcrypt = Bcrypt(app)
PER_PAGE = 6
VIEW_DEDUPE_SECONDS = 600


@app.errorhandler(404)
def not_found(_e):
    return render_template('404.html'), 404


@app.errorhandler(500)
def server_error(_e):
    db.session.rollback()
    return render_template('500.html'), 500


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('仅管理员可执行此操作', 'danger')
            return redirect(url_for('home'))
        return view_func(*args, **kwargs)

    return wrapped


@app.route('/admin')
@login_required
@admin_required
def admin_dashboard():
    total_posts = Post.query.count()
    total_comments = Comment.query.count()
    total_users = User.query.count()
    admin_count = User.query.filter_by(is_admin=True).count()
    latest_posts = Post.query.order_by(Post.date_posted.desc()).limit(5).all()
    latest_users = User.query.order_by(User.id.desc()).limit(5).all()
    return render_template(
        'admin_dashboard.html',
        total=dict(posts=total_posts, comments=total_comments, users=total_users, admins=admin_count),
        latest_posts=latest_posts,
        latest_users=latest_users,
    )


@app.route('/admin/posts')
@login_required
@admin_required
def admin_posts():
    page = request.args.get('page', 1, type=int)
    q = Post.query.order_by(Post.date_posted.desc())
    posts = q.paginate(page=page, per_page=PER_PAGE, error_out=False)
    enrich_posts_with_actions(posts.items)
    return render_template('admin_posts.html', posts=posts)


@app.route('/admin/comments')
@login_required
@admin_required
def admin_comments():
    page = request.args.get('page', 1, type=int)
    q = Comment.query.order_by(Comment.date_posted.desc())
    comments = q.paginate(page=page, per_page=PER_PAGE, error_out=False)
    return render_template('admin_comments.html', comments=comments)


@app.route('/admin/comment/<int:comment_id>/delete', methods=['POST'])
@login_required
@admin_required
def admin_delete_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    db.session.delete(comment)
    db.session.commit()
    flash('评论已删除', 'success')
    return redirect(request.referrer or url_for('admin_comments'))


@app.route('/admin/users')
@login_required
@admin_required
def admin_users():
    page = request.args.get('page', 1, type=int)
    q = User.query.order_by(User.id.asc())
    users = q.paginate(page=page, per_page=PER_PAGE, error_out=False)
    return render_template('admin_users.html', users=users)


@app.route('/admin/user/<int:user_id>/toggle_admin', methods=['POST'])
@login_required
@admin_required
def admin_toggle_user_admin(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash('用户不存在', 'danger')
        return redirect(request.referrer or url_for('admin_users'))

    if user.is_admin:
        admin_count = User.query.filter_by(is_admin=True).count()
        if admin_count <= 1:
            flash('至少保留一个管理员，无法撤销最后一个管理员', 'danger')
            return redirect(request.referrer or url_for('admin_users'))
        user.is_admin = False
        msg = f'已撤销 {user.username} 的管理员权限'
    else:
        user.is_admin = True
        msg = f'已将 {user.username} 设为管理员'

    db.session.commit()
    flash(msg, 'success')
    return redirect(request.referrer or url_for('admin_users'))


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']


def ensure_post_image_folder():
    os.makedirs(app.config['POST_IMAGE_FOLDER'], exist_ok=True)


def save_post_image(file):
    if not file or file.filename == '' or not allowed_file(file.filename):
        return None

    filename = secure_filename(file.filename)
    filename = f"{current_user.id}_{datetime.utcnow().timestamp()}_{filename}"

    ensure_post_image_folder()
    file.save(os.path.join(app.config['POST_IMAGE_FOLDER'], filename))
    return filename


def build_image_html(images):
    return ''.join(
        f'<img src="{url_for("static", filename="post_images/" + image)}" '
        f'style="max-width: 100%; height: auto; margin: 10px 0;">'
        for image in images
    )


def extract_selected_tags():
    tag_ids = request.form.getlist('tag_ids')
    if not tag_ids:
        return []
    return Tag.query.filter(Tag.id.in_(tag_ids)).all()


def build_page_url(endpoint, page_num, **kwargs):
    args = dict(request.args)
    args.update(kwargs)
    args['page'] = page_num
    return url_for(endpoint, **args)


def enrich_posts_with_actions(posts):
    post_ids = [p.id for p in posts]
    like_counts = {}
    favorite_counts = {}
    liked_ids = set()
    favorited_ids = set()

    if post_ids:
        like_rows = (
            db.session.query(post_likes.c.post_id, db.func.count(post_likes.c.user_id))
            .filter(post_likes.c.post_id.in_(post_ids))
            .group_by(post_likes.c.post_id)
            .all()
        )
        favorite_rows = (
            db.session.query(post_favorites.c.post_id, db.func.count(post_favorites.c.user_id))
            .filter(post_favorites.c.post_id.in_(post_ids))
            .group_by(post_favorites.c.post_id)
            .all()
        )
        like_counts = {post_id: count for post_id, count in like_rows}
        favorite_counts = {post_id: count for post_id, count in favorite_rows}

        if current_user.is_authenticated:
            liked_rows = (
                db.session.query(post_likes.c.post_id)
                .filter(post_likes.c.post_id.in_(post_ids), post_likes.c.user_id == current_user.id)
                .all()
            )
            favorited_rows = (
                db.session.query(post_favorites.c.post_id)
                .filter(post_favorites.c.post_id.in_(post_ids), post_favorites.c.user_id == current_user.id)
                .all()
            )
            liked_ids = {post_id for (post_id,) in liked_rows}
            favorited_ids = {post_id for (post_id,) in favorited_rows}

    follow_user_ids = set()
    if current_user.is_authenticated:
        author_ids = [p.user_id for p in posts]
        if author_ids:
            followed_rows = (
                db.session.query(user_follows.c.followed_id)
                .filter(user_follows.c.follower_id == current_user.id, user_follows.c.followed_id.in_(author_ids))
                .all()
            )
            follow_user_ids = {user_id for (user_id,) in followed_rows}

    for p in posts:
        p.like_count = like_counts.get(p.id, 0)
        p.favorite_count = favorite_counts.get(p.id, 0)
        p.is_liked = p.id in liked_ids
        p.is_favorited = p.id in favorited_ids
        p.author_followers_count = p.author.followers.count()
        p.is_following_author = p.author.id in follow_user_ids


def create_notification(*, recipient_id: int, actor_id: int | None, type_: str, post_id: int | None = None, comment_id: int | None = None, dedupe: bool = False):
    if recipient_id is None:
        return
    if actor_id is not None and recipient_id == actor_id:
        return

    if dedupe:
        exists = (
            Notification.query.filter_by(
                recipient_id=recipient_id,
                actor_id=actor_id,
                type=type_,
                post_id=post_id,
                comment_id=comment_id,
            )
            .first()
            is not None
        )
        if exists:
            return

    db.session.add(
        Notification(
            recipient_id=recipient_id,
            actor_id=actor_id,
            type=type_,
            post_id=post_id,
            comment_id=comment_id,
            is_read=False,
        )
    )


@app.route('/avatar/<int:user_id>')
def avatar_image(user_id):
    user = db.session.get(User, user_id)
    if not user or not user.avatar_data:
        abort(404)

    return send_file(io.BytesIO(user.avatar_data), mimetype=user.avatar_mime or 'image/png')


@app.route('/')
def home():
    page = request.args.get('page', 1, type=int)
    sort = request.args.get('sort', 'latest')

    query = Post.query
    if sort == 'hot':
        query = query.order_by(Post.views.desc(), Post.date_posted.desc())
    else:
        sort = 'latest'
        query = query.order_by(Post.date_posted.desc())

    posts = query.paginate(page=page, per_page=PER_PAGE, error_out=False)
    enrich_posts_with_actions(posts.items)
    pagination_params = dict(request.args)
    pagination_params.pop('page', None)
    return render_template('home.html', posts=posts, sort=sort, pagination_endpoint='home', pagination_params=pagination_params)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('home'))

    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']

        if User.query.filter_by(username=username).first():
            flash('用户名已存在', 'danger')
            return redirect(url_for('register'))

        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')
        user = User(username=username, password=hashed_password, is_admin=False)
        db.session.add(user)
        db.session.commit()
        flash('您的账号已创建成功！', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('home'))

    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        user = User.query.filter_by(username=username).first()

        if user and bcrypt.check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('home'))

        flash('登录失败，请检查用户名和密码', 'danger')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))


@app.route('/profile')
@login_required
def profile():
    page = request.args.get('page', 1, type=int)
    tab = request.args.get('tab', 'posts')
    sort = request.args.get('sort', 'latest')

    # Data cards
    posts_count = Post.query.filter_by(user_id=current_user.id).count()
    total_views = db.session.query(db.func.coalesce(db.func.sum(Post.views), 0)).filter(Post.user_id == current_user.id).scalar() or 0
    followers_count = current_user.followers.count()
    following_count = current_user.following.count()

    likes_received = (
        db.session.query(db.func.count(post_likes.c.user_id))
        .join(Post, Post.id == post_likes.c.post_id)
        .filter(Post.user_id == current_user.id)
        .scalar()
    ) or 0
    favorites_received = (
        db.session.query(db.func.count(post_favorites.c.user_id))
        .join(Post, Post.id == post_favorites.c.post_id)
        .filter(Post.user_id == current_user.id)
        .scalar()
    ) or 0

    liked_posts_count = current_user.liked_posts.count()
    favorited_posts_count = current_user.favorite_posts.count()

    # Trends (last 7 days): views (by events), followers/following net change (by follow events)
    labels, idx = _series_last_days(7)
    views_series = [0] * 7
    followers_net_series = [0] * 7
    following_net_series = [0] * 7

    start_dt = datetime.combine(date.today(), datetime.min.time()) - timedelta(days=6)

    view_rows = (
        db.session.query(db.func.date(ViewEvent.created_at).label('d'), db.func.count(ViewEvent.id))
        .join(Post, Post.id == ViewEvent.post_id)
        .filter(ViewEvent.created_at >= start_dt, Post.user_id == current_user.id)
        .group_by(db.text('d'))
        .all()
    )
    for d, c in view_rows:
        if d in idx:
            views_series[idx[d]] = int(c)

    followers_rows = (
        db.session.query(
            db.func.date(FollowEvent.created_at).label('d'),
            db.func.sum(case((FollowEvent.action == 'follow', 1), else_=-1)),
        )
        .filter(FollowEvent.created_at >= start_dt, FollowEvent.target_id == current_user.id)
        .group_by(db.text('d'))
        .all()
    )
    for d, net in followers_rows:
        if d in idx:
            followers_net_series[idx[d]] = int(net or 0)

    following_rows = (
        db.session.query(
            db.func.date(FollowEvent.created_at).label('d'),
            db.func.sum(case((FollowEvent.action == 'follow', 1), else_=-1)),
        )
        .filter(FollowEvent.created_at >= start_dt, FollowEvent.actor_id == current_user.id)
        .group_by(db.text('d'))
        .all()
    )
    for d, net in following_rows:
        if d in idx:
            following_net_series[idx[d]] = int(net or 0)

    trend = dict(labels=labels, views=views_series, followers=followers_net_series, following=following_net_series)

    unread_notifications = Notification.query.filter_by(recipient_id=current_user.id, is_read=False).count()

    # Tab list
    if tab == 'likes':
        query = current_user.liked_posts.order_by(Post.date_posted.desc())
    elif tab == 'favorites':
        query = current_user.favorite_posts.order_by(Post.date_posted.desc())
    elif tab == 'notifications':
        notes = Notification.query.filter_by(recipient_id=current_user.id).order_by(Notification.created_at.desc()).paginate(
            page=page, per_page=PER_PAGE, error_out=False
        )
        pagination_params = dict(request.args)
        pagination_params.pop('page', None)
        return render_template(
            'profile.html',
            user=current_user,
            tab=tab,
            sort=sort,
            posts=None,
            users=None,
            notifications=notes,
            stats=dict(
                posts_count=posts_count,
                total_views=total_views,
                likes_received=likes_received,
                favorites_received=favorites_received,
                followers_count=followers_count,
                following_count=following_count,
                liked_posts_count=liked_posts_count,
                favorited_posts_count=favorited_posts_count,
                unread_notifications=unread_notifications,
                trend=trend,
            ),
            pagination_endpoint='profile',
            pagination_params=pagination_params
        )
    elif tab == 'following':
        users = current_user.following.order_by(User.username.asc()).paginate(page=page, per_page=PER_PAGE, error_out=False)
        pagination_params = dict(request.args)
        pagination_params.pop('page', None)
        return render_template(
            'profile.html',
            user=current_user,
            tab=tab,
            sort=sort,
            posts=None,
            users=users,
            notifications=None,
            stats=dict(
                posts_count=posts_count,
                total_views=total_views,
                likes_received=likes_received,
                favorites_received=favorites_received,
                followers_count=followers_count,
                following_count=following_count,
                liked_posts_count=liked_posts_count,
                favorited_posts_count=favorited_posts_count,
                unread_notifications=unread_notifications,
                trend=trend,
            ),
            pagination_endpoint='profile',
            pagination_params=pagination_params
        )
    elif tab == 'followers':
        users = current_user.followers.order_by(User.username.asc()).paginate(page=page, per_page=PER_PAGE, error_out=False)
        pagination_params = dict(request.args)
        pagination_params.pop('page', None)
        return render_template(
            'profile.html',
            user=current_user,
            tab=tab,
            sort=sort,
            posts=None,
            users=users,
            notifications=None,
            stats=dict(
                posts_count=posts_count,
                total_views=total_views,
                likes_received=likes_received,
                favorites_received=favorites_received,
                followers_count=followers_count,
                following_count=following_count,
                liked_posts_count=liked_posts_count,
                favorited_posts_count=favorited_posts_count,
                unread_notifications=unread_notifications,
                trend=trend,
            ),
            pagination_endpoint='profile',
            pagination_params=pagination_params
        )
    else:
        tab = 'posts'
        query = Post.query.filter_by(user_id=current_user.id)
        if sort == 'hot':
            query = query.order_by(Post.views.desc(), Post.date_posted.desc())
        else:
            sort = 'latest'
            query = query.order_by(Post.date_posted.desc())

    posts = query.paginate(page=page, per_page=PER_PAGE, error_out=False)
    enrich_posts_with_actions(posts.items)
    pagination_params = dict(request.args)
    pagination_params.pop('page', None)
    return render_template(
        'profile.html',
        user=current_user,
        posts=posts,
        pagination_endpoint='profile',
        sort=sort,
        tab=tab,
        users=None,
        notifications=None,
        stats=dict(
            posts_count=posts_count,
            total_views=total_views,
            likes_received=likes_received,
            favorites_received=favorites_received,
            followers_count=followers_count,
            following_count=following_count,
            liked_posts_count=liked_posts_count,
            favorited_posts_count=favorited_posts_count,
            unread_notifications=unread_notifications,
            trend=trend,
        ),
        pagination_params=pagination_params
    )


@app.route('/profile/<int:user_id>')
@login_required
def user_profile(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash('用户不存在', 'danger')
        return redirect(url_for('home'))

    page = request.args.get('page', 1, type=int)
    tab = request.args.get('tab', 'posts')
    sort = request.args.get('sort', 'latest')

    is_self = current_user.is_authenticated and current_user.id == user.id
    if is_self:
        return redirect(url_for('profile', tab=tab, sort=sort, page=page))

    # Data cards (public)
    posts_count = Post.query.filter_by(user_id=user.id).count()
    total_views = db.session.query(db.func.coalesce(db.func.sum(Post.views), 0)).filter(Post.user_id == user.id).scalar() or 0
    followers_count = user.followers.count()
    following_count = user.following.count()

    likes_received = (
        db.session.query(db.func.count(post_likes.c.user_id))
        .join(Post, Post.id == post_likes.c.post_id)
        .filter(Post.user_id == user.id)
        .scalar()
    ) or 0
    favorites_received = (
        db.session.query(db.func.count(post_favorites.c.user_id))
        .join(Post, Post.id == post_favorites.c.post_id)
        .filter(Post.user_id == user.id)
        .scalar()
    ) or 0

    labels, idx = _series_last_days(7)
    views_series = [0] * 7
    followers_net_series = [0] * 7
    following_net_series = [0] * 7
    start_dt = datetime.combine(date.today(), datetime.min.time()) - timedelta(days=6)

    view_rows = (
        db.session.query(db.func.date(ViewEvent.created_at).label('d'), db.func.count(ViewEvent.id))
        .join(Post, Post.id == ViewEvent.post_id)
        .filter(ViewEvent.created_at >= start_dt, Post.user_id == user.id)
        .group_by(db.text('d'))
        .all()
    )
    for d, c in view_rows:
        if d in idx:
            views_series[idx[d]] = int(c)

    followers_rows = (
        db.session.query(
            db.func.date(FollowEvent.created_at).label('d'),
            db.func.sum(case((FollowEvent.action == 'follow', 1), else_=-1)),
        )
        .filter(FollowEvent.created_at >= start_dt, FollowEvent.target_id == user.id)
        .group_by(db.text('d'))
        .all()
    )
    for d, net in followers_rows:
        if d in idx:
            followers_net_series[idx[d]] = int(net or 0)

    following_rows = (
        db.session.query(
            db.func.date(FollowEvent.created_at).label('d'),
            db.func.sum(case((FollowEvent.action == 'follow', 1), else_=-1)),
        )
        .filter(FollowEvent.created_at >= start_dt, FollowEvent.actor_id == user.id)
        .group_by(db.text('d'))
        .all()
    )
    for d, net in following_rows:
        if d in idx:
            following_net_series[idx[d]] = int(net or 0)

    trend = dict(labels=labels, views=views_series, followers=followers_net_series, following=following_net_series)
    unread_notifications = None

    # Public tabs only: posts / following / followers
    if tab == 'following':
        users = user.following.order_by(User.username.asc()).paginate(page=page, per_page=PER_PAGE, error_out=False)
        pagination_params = dict(request.args)
        pagination_params.pop('page', None)
        return render_template(
            'profile.html',
            user=user,
            is_self=False,
            tab=tab,
            sort=sort,
            posts=None,
            users=users,
            notifications=None,
            stats=dict(
                posts_count=posts_count,
                total_views=total_views,
                likes_received=likes_received,
                favorites_received=favorites_received,
                followers_count=followers_count,
                following_count=following_count,
                liked_posts_count=None,
                favorited_posts_count=None,
                unread_notifications=unread_notifications,
                trend=trend,
            ),
            pagination_endpoint='user_profile',
            pagination_params=pagination_params
        )
    if tab == 'followers':
        users = user.followers.order_by(User.username.asc()).paginate(page=page, per_page=PER_PAGE, error_out=False)
        pagination_params = dict(request.args)
        pagination_params.pop('page', None)
        return render_template(
            'profile.html',
            user=user,
            is_self=False,
            tab=tab,
            sort=sort,
            posts=None,
            users=users,
            notifications=None,
            stats=dict(
                posts_count=posts_count,
                total_views=total_views,
                likes_received=likes_received,
                favorites_received=favorites_received,
                followers_count=followers_count,
                following_count=following_count,
                liked_posts_count=None,
                favorited_posts_count=None,
                unread_notifications=unread_notifications,
                trend=trend,
            ),
            pagination_endpoint='user_profile',
            pagination_params=pagination_params
        )

    tab = 'posts'
    query = Post.query.filter_by(user_id=user.id)
    if sort == 'hot':
        query = query.order_by(Post.views.desc(), Post.date_posted.desc())
    else:
        sort = 'latest'
        query = query.order_by(Post.date_posted.desc())

    posts = query.paginate(page=page, per_page=PER_PAGE, error_out=False)
    enrich_posts_with_actions(posts.items)
    pagination_params = dict(request.args)
    pagination_params.pop('page', None)
    return render_template(
        'profile.html',
        user=user,
        posts=posts,
        pagination_endpoint='user_profile',
        sort=sort,
        tab=tab,
        users=None,
        notifications=None,
        is_self=False,
        stats=dict(
            posts_count=posts_count,
            total_views=total_views,
            likes_received=likes_received,
            favorites_received=favorites_received,
            followers_count=followers_count,
            following_count=following_count,
            liked_posts_count=None,
            favorited_posts_count=None,
            unread_notifications=unread_notifications,
            trend=trend,
        ),
        pagination_params=pagination_params
    )


@app.route('/upload_avatar', methods=['POST'])
@login_required
def upload_avatar():
    file = request.files.get('file')

    if not file or file.filename == '':
        flash('请选择文件', 'danger')
        return redirect(url_for('profile'))

    if not allowed_file(file.filename):
        flash('不支持的文件类型', 'danger')
        return redirect(url_for('profile'))

    current_user.avatar_data = file.read()
    current_user.avatar_mime = file.mimetype or 'image/png'
    db.session.commit()
    flash('头像上传成功', 'success')
    return redirect(url_for('profile'))


@app.route('/post/new', methods=['GET', 'POST'])
@login_required
def new_post():
    categories = Category.query.order_by(Category.name.asc()).all()
    tags = Tag.query.order_by(Tag.name.asc()).all()

    if request.method == 'POST':
        title = request.form['title'].strip()
        content = request.form['content']
        category_id = request.form.get('category_id', type=int)
        selected_tags = extract_selected_tags()

        images = []
        for file in request.files.getlist('image'):
            filename = save_post_image(file)
            if filename:
                images.append(filename)

        if images:
            content = build_image_html(images) + '<br>' + content

        post_obj = Post(
            title=title,
            content=content,
            author=current_user,
            category_id=category_id if category_id else None
        )
        post_obj.tags = selected_tags

        db.session.add(post_obj)
        db.session.commit()
        flash('您的文章已创建成功！', 'success')
        return redirect(url_for('content_management'))

    return render_template('create_post.html', categories=categories, tags=tags)


@app.route('/content_management')
@login_required
def content_management():
    page = request.args.get('page', 1, type=int)
    posts = Post.query.filter_by(user_id=current_user.id).order_by(Post.date_posted.desc()).paginate(page=page, per_page=PER_PAGE, error_out=False)
    return render_template('content_management.html', user=current_user, posts=posts)


@app.route('/add_category', methods=['GET', 'POST'])
@login_required
@admin_required
def add_category():
    next_url = request.args.get('next') or request.form.get('next') or url_for('new_post')

    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('分类名称不能为空', 'danger')
            return redirect(next_url)

        if Category.query.filter_by(name=name).first():
            flash('分类已存在', 'danger')
            return redirect(next_url)

        db.session.add(Category(name=name))
        db.session.commit()
        flash('分类创建成功', 'success')
        return redirect(next_url)

    return render_template('add_category.html', next_url=next_url)


@app.route('/add_tag', methods=['GET', 'POST'])
@login_required
@admin_required
def add_tag():
    next_url = request.args.get('next') or request.form.get('next') or url_for('new_post')

    if request.method == 'POST':
        name = request.form['name'].strip()
        if not name:
            flash('标签名称不能为空', 'danger')
            return redirect(next_url)

        if Tag.query.filter_by(name=name).first():
            flash('标签已存在', 'danger')
            return redirect(next_url)

        db.session.add(Tag(name=name))
        db.session.commit()
        flash('标签创建成功', 'success')
        return redirect(next_url)

    return render_template('add_tag.html', next_url=next_url)


@app.route('/manage_taxonomy')
@login_required
@admin_required
def manage_taxonomy():
    next_url = request.args.get('next') or url_for('new_post')
    categories = Category.query.order_by(Category.name.asc()).all()
    tags = Tag.query.order_by(Tag.name.asc()).all()
    admins = User.query.filter_by(is_admin=True).order_by(User.username.asc()).all()
    return render_template('manage_taxonomy.html', categories=categories, tags=tags, next_url=next_url, admins=admins)


@app.route('/manage/user/promote', methods=['POST'])
@login_required
@admin_required
def promote_admin():
    next_url = request.form.get('next') or url_for('manage_taxonomy')
    username = (request.form.get('username') or '').strip()

    if not username:
        flash('请输入用户名', 'danger')
        return redirect(next_url)

    user = User.query.filter_by(username=username).first()
    if not user:
        flash('用户不存在', 'danger')
        return redirect(next_url)

    if user.is_admin:
        flash('该用户已是管理员', 'danger')
        return redirect(next_url)

    user.is_admin = True
    db.session.commit()
    flash(f'已将 {user.username} 提升为管理员', 'success')
    return redirect(next_url)


@app.route('/manage/user/demote', methods=['POST'])
@login_required
@admin_required
def demote_admin():
    next_url = request.form.get('next') or url_for('manage_taxonomy')
    user_id = request.form.get('user_id', type=int)

    if not user_id:
        flash('参数不完整', 'danger')
        return redirect(next_url)

    user = db.session.get(User, user_id)
    if not user or not user.is_admin:
        flash('目标用户不是管理员', 'danger')
        return redirect(next_url)

    admin_count = User.query.filter_by(is_admin=True).count()
    if admin_count <= 1:
        flash('至少保留一个管理员，无法撤销最后一个管理员', 'danger')
        return redirect(next_url)

    user.is_admin = False
    db.session.commit()
    flash(f'已撤销 {user.username} 的管理员权限', 'success')
    return redirect(next_url)


@app.route('/manage/category/<int:category_id>/rename', methods=['POST'])
@login_required
@admin_required
def rename_category(category_id):
    next_url = request.form.get('next') or url_for('manage_taxonomy')
    category = Category.query.get_or_404(category_id)
    new_name = request.form['name'].strip()

    if not new_name:
        flash('分类名称不能为空', 'danger')
        return redirect(next_url)

    exists = Category.query.filter(Category.id != category.id, Category.name == new_name).first()
    if exists:
        flash('分类名称已存在', 'danger')
        return redirect(next_url)

    category.name = new_name
    db.session.commit()
    flash('分类已重命名', 'success')
    return redirect(next_url)


@app.route('/manage/category/<int:category_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_category(category_id):
    next_url = request.form.get('next') or url_for('manage_taxonomy')
    category = Category.query.get_or_404(category_id)

    for post_obj in category.posts:
        post_obj.category_id = None

    db.session.delete(category)
    db.session.commit()
    flash('分类已删除', 'success')
    return redirect(next_url)


@app.route('/manage/tag/<int:tag_id>/rename', methods=['POST'])
@login_required
@admin_required
def rename_tag(tag_id):
    next_url = request.form.get('next') or url_for('manage_taxonomy')
    tag = Tag.query.get_or_404(tag_id)
    new_name = request.form['name'].strip()

    if not new_name:
        flash('标签名称不能为空', 'danger')
        return redirect(next_url)

    exists = Tag.query.filter(Tag.id != tag.id, Tag.name == new_name).first()
    if exists:
        flash('标签名称已存在', 'danger')
        return redirect(next_url)

    tag.name = new_name
    db.session.commit()
    flash('标签已重命名', 'success')
    return redirect(next_url)


@app.route('/manage/tag/<int:tag_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_tag(tag_id):
    next_url = request.form.get('next') or url_for('manage_taxonomy')
    tag = Tag.query.get_or_404(tag_id)

    for post_obj in tag.posts.all():
        post_obj.tags.remove(tag)

    db.session.delete(tag)
    db.session.commit()
    flash('标签已删除', 'success')
    return redirect(next_url)


@app.route('/post/<int:post_id>')
def post(post_id):
    post_obj = Post.query.get_or_404(post_id)
    now = datetime.utcnow()
    recent_threshold = now - timedelta(seconds=VIEW_DEDUPE_SECONDS)

    should_count_view = True
    if current_user.is_authenticated:
        exists = (
            ViewEvent.query.filter(
                ViewEvent.post_id == post_obj.id,
                ViewEvent.viewer_user_id == current_user.id,
                ViewEvent.created_at >= recent_threshold,
            )
            .first()
            is not None
        )
        should_count_view = not exists
    else:
        key = f"viewed:{post_obj.id}"
        last_ts = session.get(key)
        if last_ts and isinstance(last_ts, (int, float)) and (now.timestamp() - float(last_ts) < VIEW_DEDUPE_SECONDS):
            should_count_view = False
        else:
            session[key] = now.timestamp()

    if should_count_view:
        post_obj.views = (post_obj.views or 0) + 1
        db.session.add(ViewEvent(post_id=post_obj.id, viewer_user_id=current_user.id if current_user.is_authenticated else None))
        db.session.commit()

    enrich_posts_with_actions([post_obj])
    post_obj.author_followers_count = post_obj.author.followers.count()
    post_obj.is_following_author = False
    if current_user.is_authenticated and current_user.id != post_obj.author.id:
        post_obj.is_following_author = current_user.following.filter_by(id=post_obj.author.id).first() is not None

    comment_like_counts = {
        comment_id: count
        for comment_id, count in (
            db.session.query(comment_likes.c.comment_id, db.func.count(comment_likes.c.user_id))
            .filter(comment_likes.c.comment_id.in_([c.id for c in post_obj.comments]))
            .group_by(comment_likes.c.comment_id)
            .all()
        )
    } if post_obj.comments else {}

    liked_comment_ids = set()
    if current_user.is_authenticated and post_obj.comments:
        liked_rows = (
            db.session.query(comment_likes.c.comment_id)
            .filter(comment_likes.c.comment_id.in_([c.id for c in post_obj.comments]), comment_likes.c.user_id == current_user.id)
            .all()
        )
        liked_comment_ids = {comment_id for (comment_id,) in liked_rows}

    for c in post_obj.comments:
        c.like_count = comment_like_counts.get(c.id, 0)
        c.is_liked = c.id in liked_comment_ids

    prev_post = (
        Post.query.filter(Post.id != post_obj.id, Post.date_posted < post_obj.date_posted)
        .order_by(Post.date_posted.desc())
        .first()
    )
    next_post = (
        Post.query.filter(Post.id != post_obj.id, Post.date_posted > post_obj.date_posted)
        .order_by(Post.date_posted.asc())
        .first()
    )

    related_query = Post.query.filter(Post.id != post_obj.id)
    if post_obj.category_id:
        related_query = related_query.filter(Post.category_id == post_obj.category_id)
    elif post_obj.tags:
        related_query = related_query.join(Post.tags).filter(Tag.id.in_([t.id for t in post_obj.tags]))

    related_posts = related_query.order_by(Post.views.desc(), Post.date_posted.desc()).limit(6).all()
    enrich_posts_with_actions(related_posts)

    return render_template('post.html', post=post_obj, prev_post=prev_post, next_post=next_post, related_posts=related_posts)


@app.route('/post/<int:post_id>/update', methods=['GET', 'POST'])
@login_required
def update_post(post_id):
    post_obj = Post.query.get_or_404(post_id)
    if post_obj.author != current_user:
        return redirect(url_for('post', post_id=post_obj.id))

    categories = Category.query.order_by(Category.name.asc()).all()
    tags = Tag.query.order_by(Tag.name.asc()).all()

    if request.method == 'POST':
        post_obj.title = request.form['title'].strip()
        content = request.form['content']
        category_id = request.form.get('category_id', type=int)

        images = []
        for file in request.files.getlist('image'):
            filename = save_post_image(file)
            if filename:
                images.append(filename)

        if images:
            content = build_image_html(images) + '<br>' + content

        post_obj.content = content
        post_obj.category_id = category_id if category_id else None
        post_obj.tags = extract_selected_tags()

        db.session.commit()
        flash('您的文章已更新成功！', 'success')
        return redirect(url_for('post', post_id=post_obj.id))

    return render_template('update_post.html', post=post_obj, categories=categories, tags=tags)


@app.route('/post/<int:post_id>/delete', methods=['POST'])
@login_required
def delete_post(post_id):
    post_obj = Post.query.get_or_404(post_id)
    # 普通用户：只能删除自己的帖子；管理员：可删除任意帖子
    if not current_user.is_admin and post_obj.author != current_user:
        return redirect(url_for('post', post_id=post_obj.id))

    # 先删除该帖下所有评论，避免外键约束报错
    for c in list(post_obj.comments):
        db.session.delete(c)

    db.session.delete(post_obj)
    db.session.commit()
    flash('您的文章已删除成功！', 'success')
    # 后台删除时，返回到后台帖子列表；否则返回首页
    ref = request.referrer or ''
    if '/admin/posts' in ref:
        return redirect(url_for('admin_posts'))
    return redirect(url_for('home'))


@app.route('/post/<int:post_id>/comment', methods=['POST'])
@login_required
def add_comment(post_id):
    post_obj = Post.query.get_or_404(post_id)
    content = request.form['content']
    comment = Comment(content=content, author=current_user, post=post_obj)
    db.session.add(comment)
    db.session.flush()
    create_notification(
        recipient_id=post_obj.user_id,
        actor_id=current_user.id,
        type_='post_comment',
        post_id=post_obj.id,
        comment_id=comment.id,
        dedupe=False,
    )
    db.session.commit()
    flash('您的评论已添加成功！', 'success')
    return redirect(url_for('post', post_id=post_obj.id))


@app.route('/comment/<int:comment_id>/like', methods=['POST'])
@login_required
def toggle_comment_like(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    if current_user in comment.liked_by:
        comment.liked_by.remove(current_user)
        flash('已取消评论点赞', 'success')
    else:
        comment.liked_by.append(current_user)
        flash('评论点赞成功', 'success')
    db.session.commit()
    return redirect(request.referrer or url_for('post', post_id=comment.post_id))


@app.route('/post/<int:post_id>/like', methods=['POST'])
@login_required
def toggle_like(post_id):
    post_obj = Post.query.get_or_404(post_id)
    wants_json = request.headers.get('X-Requested-With') == 'fetch'
    if current_user in post_obj.liked_by:
        post_obj.liked_by.remove(current_user)
        is_liked = False
    else:
        post_obj.liked_by.append(current_user)
        create_notification(
            recipient_id=post_obj.user_id,
            actor_id=current_user.id,
            type_='post_like',
            post_id=post_obj.id,
            dedupe=True,
        )
        is_liked = True
    db.session.commit()
    if wants_json:
        return jsonify(ok=True, is_liked=is_liked, like_count=int(post_obj.liked_by.count()))
    return redirect(request.referrer or url_for('post', post_id=post_id))


@app.route('/post/<int:post_id>/favorite', methods=['POST'])
@login_required
def toggle_favorite(post_id):
    post_obj = Post.query.get_or_404(post_id)
    wants_json = request.headers.get('X-Requested-With') == 'fetch'
    if current_user in post_obj.favorited_by:
        post_obj.favorited_by.remove(current_user)
        is_favorited = False
    else:
        post_obj.favorited_by.append(current_user)
        is_favorited = True
    db.session.commit()
    if wants_json:
        return jsonify(ok=True, is_favorited=is_favorited, favorite_count=int(post_obj.favorited_by.count()))
    return redirect(request.referrer or url_for('post', post_id=post_id))


@app.route('/user/<int:user_id>/follow', methods=['POST'])
@login_required
def toggle_follow(user_id):
    target_user = db.session.get(User, user_id)
    wants_json = request.headers.get('X-Requested-With') == 'fetch'
    if not target_user:
        flash('用户不存在', 'danger')
        if wants_json:
            return jsonify(ok=False, error='user_not_found'), 404
        return redirect(url_for('home'))

    if target_user.id == current_user.id:
        flash('不能关注自己', 'danger')
        if wants_json:
            return jsonify(ok=False, error='cannot_follow_self'), 400
        return redirect(request.referrer or url_for('user_profile', user_id=user_id))

    if current_user.following.filter_by(id=target_user.id).first():
        current_user.following.remove(target_user)
        db.session.add(FollowEvent(actor_id=current_user.id, target_id=target_user.id, action='unfollow'))
        is_following = False
    else:
        current_user.following.append(target_user)
        db.session.add(FollowEvent(actor_id=current_user.id, target_id=target_user.id, action='follow'))
        create_notification(
            recipient_id=target_user.id,
            actor_id=current_user.id,
            type_='user_follow',
            dedupe=True,
        )
        is_following = True
    db.session.commit()

    if wants_json:
        return jsonify(ok=True, is_following=is_following, followers_count=int(target_user.followers.count()))
    return redirect(request.referrer or url_for('user_profile', user_id=user_id))


@app.route('/category/<int:category_id>')
def category_posts(category_id):
    category = Category.query.get_or_404(category_id)
    page = request.args.get('page', 1, type=int)
    posts = Post.query.filter_by(category_id=category_id).order_by(Post.date_posted.desc()).paginate(page=page, per_page=PER_PAGE, error_out=False)
    return render_template('category_posts.html', category=category, posts=posts)


@app.route('/tag/<int:tag_id>')
def tag_posts(tag_id):
    tag = Tag.query.get_or_404(tag_id)
    page = request.args.get('page', 1, type=int)
    posts = tag.posts.order_by(Post.date_posted.desc()).paginate(page=page, per_page=PER_PAGE, error_out=False)
    return render_template('tag_posts.html', tag=tag, posts=posts)


@app.route('/search', methods=['GET'])
def search():
    keyword = (request.args.get('keyword') or '').strip()
    category_id = request.args.get('category_id', type=int)
    tag_id = request.args.get('tag_id', type=int)
    sort = request.args.get('sort', 'relevance')
    page = request.args.get('page', 1, type=int)

    categories = Category.query.order_by(Category.name.asc()).all()
    tags = Tag.query.order_by(Tag.name.asc()).all()

    query = Post.query.join(User, Post.user_id == User.id)

    if category_id:
        query = query.filter(Post.category_id == category_id)
    if tag_id:
        query = query.join(Post.tags).filter(Tag.id == tag_id)

    relevance_expr = None
    if keyword:
        title_match = Post.title.contains(keyword)
        content_match = Post.content.contains(keyword)
        author_match = User.username.contains(keyword)

        query = query.filter(or_(title_match, content_match, author_match))

        relevance_expr = (
            case((title_match, 3), else_=0)
            + case((content_match, 1), else_=0)
            + case((author_match, 2), else_=0)
        )

    if sort == 'latest':
        query = query.order_by(Post.date_posted.desc())
    else:
        sort = 'relevance'
        if relevance_expr is not None:
            query = query.order_by(relevance_expr.desc(), Post.date_posted.desc())
        else:
            query = query.order_by(Post.date_posted.desc())

    posts = query.distinct().paginate(page=page, per_page=PER_PAGE, error_out=False)
    enrich_posts_with_actions(posts.items)

    pagination_params = dict(request.args)
    pagination_params.pop('page', None)

    return render_template(
        'search_results.html',
        posts=posts,
        keyword=keyword,
        sort=sort,
        categories=categories,
        tags=tags,
        selected_category_id=category_id,
        selected_tag_id=tag_id,
        pagination_endpoint='search',
        pagination_params=pagination_params
    )


@app.route('/rank')
def rank():
    sort = request.args.get('sort', 'likes')
    page = request.args.get('page', 1, type=int)

    like_sq = (
        db.session.query(post_likes.c.post_id.label('post_id'), db.func.count(post_likes.c.user_id).label('likes'))
        .group_by(post_likes.c.post_id)
        .subquery()
    )
    fav_sq = (
        db.session.query(post_favorites.c.post_id.label('post_id'), db.func.count(post_favorites.c.user_id).label('favs'))
        .group_by(post_favorites.c.post_id)
        .subquery()
    )
    comment_sq = (
        db.session.query(Comment.post_id.label('post_id'), db.func.count(Comment.id).label('comments'))
        .group_by(Comment.post_id)
        .subquery()
    )
    comment_like_sq = (
        db.session.query(Comment.post_id.label('post_id'), db.func.count(comment_likes.c.user_id).label('comment_likes'))
        .join(comment_likes, comment_likes.c.comment_id == Comment.id)
        .group_by(Comment.post_id)
        .subquery()
    )

    q = (
        db.session.query(
            Post,
            db.func.coalesce(like_sq.c.likes, 0).label('like_count'),
            db.func.coalesce(fav_sq.c.favs, 0).label('favorite_count'),
            db.func.coalesce(comment_sq.c.comments, 0).label('comment_count'),
            db.func.coalesce(comment_like_sq.c.comment_likes, 0).label('comment_like_count'),
        )
        .outerjoin(like_sq, like_sq.c.post_id == Post.id)
        .outerjoin(fav_sq, fav_sq.c.post_id == Post.id)
        .outerjoin(comment_sq, comment_sq.c.post_id == Post.id)
        .outerjoin(comment_like_sq, comment_like_sq.c.post_id == Post.id)
    )

    if sort == 'favorites':
        q = q.order_by(db.text('favorite_count DESC'), Post.date_posted.desc())
    elif sort == 'comments':
        q = q.order_by(db.text('comment_count DESC'), Post.date_posted.desc())
    elif sort == 'comment_likes':
        q = q.order_by(db.text('comment_like_count DESC'), Post.date_posted.desc())
    else:
        sort = 'likes'
        q = q.order_by(db.text('like_count DESC'), Post.date_posted.desc())

    rows = q.paginate(page=page, per_page=PER_PAGE, error_out=False)

    items = []
    for p, like_count, favorite_count, comment_count, comment_like_count in rows.items:
        p.like_count = int(like_count or 0)
        p.favorite_count = int(favorite_count or 0)
        p.comment_count = int(comment_count or 0)
        p.comment_like_count = int(comment_like_count or 0)
        items.append(p)

    enrich_posts_with_actions(items)
    pagination_params = dict(request.args)
    pagination_params.pop('page', None)

    return render_template(
        'rank.html',
        sort=sort,
        posts=rows,
        items=items,
        pagination_endpoint='rank',
        pagination_params=pagination_params,
    )


@app.route('/notifications/read_all', methods=['POST'])
@login_required
def notifications_read_all():
    Notification.query.filter_by(recipient_id=current_user.id, is_read=False).update({'is_read': True})
    db.session.commit()
    flash('已全部标记为已读', 'success')
    return redirect(request.referrer or url_for('profile', tab='notifications'))


@app.route('/notifications/<int:note_id>/read', methods=['POST'])
@login_required
def notification_read(note_id):
    note = Notification.query.get_or_404(note_id)
    if note.recipient_id != current_user.id:
        abort(403)
    note.is_read = True
    db.session.commit()
    return redirect(request.referrer or url_for('profile', tab='notifications'))


def _series_last_days(days: int):
    today = date.today()
    labels = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    index = {d: idx for idx, d in enumerate(labels)}
    return labels, index


@app.route('/stats')
def stats():
    today = date.today()
    start_dt = datetime.combine(today, datetime.min.time())

    total_posts = Post.query.count()
    total_comments = Comment.query.count()
    total_views = db.session.query(db.func.coalesce(db.func.sum(Post.views), 0)).scalar() or 0

    today_posts = Post.query.filter(Post.date_posted >= start_dt).count()
    today_comments = Comment.query.filter(Comment.date_posted >= start_dt).count()
    today_views = ViewEvent.query.filter(ViewEvent.created_at >= start_dt).count()

    # Hot posts Top10 (views + likes + favorites)
    like_sq = (
        db.session.query(post_likes.c.post_id.label('post_id'), db.func.count(post_likes.c.user_id).label('likes'))
        .group_by(post_likes.c.post_id)
        .subquery()
    )
    fav_sq = (
        db.session.query(post_favorites.c.post_id.label('post_id'), db.func.count(post_favorites.c.user_id).label('favs'))
        .group_by(post_favorites.c.post_id)
        .subquery()
    )
    hot_posts = (
        db.session.query(
            Post,
            (db.func.coalesce(like_sq.c.likes, 0)).label('like_count'),
            (db.func.coalesce(fav_sq.c.favs, 0)).label('favorite_count'),
            (Post.views + db.func.coalesce(like_sq.c.likes, 0) * 2 + db.func.coalesce(fav_sq.c.favs, 0) * 2).label('score'),
        )
        .outerjoin(like_sq, like_sq.c.post_id == Post.id)
        .outerjoin(fav_sq, fav_sq.c.post_id == Post.id)
        .order_by(db.text('score DESC'), Post.date_posted.desc())
        .limit(10)
        .all()
    )

    top_categories = (
        db.session.query(Category, db.func.count(Post.id).label('cnt'))
        .outerjoin(Post, Post.category_id == Category.id)
        .group_by(Category.id)
        .order_by(db.text('cnt DESC'), Category.name.asc())
        .limit(10)
        .all()
    )
    top_tags = (
        db.session.query(Tag, db.func.count(post_tags.c.post_id).label('cnt'))
        .outerjoin(post_tags, post_tags.c.tag_id == Tag.id)
        .group_by(Tag.id)
        .order_by(db.text('cnt DESC'), Tag.name.asc())
        .limit(10)
        .all()
    )

    labels, idx = _series_last_days(7)
    views_series = [0] * 7
    rows = (
        db.session.query(db.func.date(ViewEvent.created_at).label('d'), db.func.count(ViewEvent.id))
        .filter(ViewEvent.created_at >= start_dt - timedelta(days=6))
        .group_by(db.text('d'))
        .all()
    )
    for d, c in rows:
        if d in idx:
            views_series[idx[d]] = int(c)

    return render_template(
        'stats.html',
        total=dict(posts=total_posts, comments=total_comments, views=total_views),
        today=dict(posts=today_posts, comments=today_comments, views=today_views),
        hot_posts=hot_posts,
        top_categories=top_categories,
        top_tags=top_tags,
        trend=dict(labels=labels, views=views_series),
    )

