import re

from flask import Flask
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_wtf import CSRFProtect
from flask_wtf.csrf import generate_csrf
from flask_bcrypt import Bcrypt
from sqlalchemy import inspect
from werkzeug.middleware.proxy_fix import ProxyFix
import logging
from datetime import datetime

# 导入配置
from config import Config

# 导入数据库
from models import db, User

# 创建 Flask 应用
app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# 加载配置
app.config.from_object(Config)

# 配置日志
logging.basicConfig(level=logging.INFO)
app.logger.setLevel(logging.INFO)

# 初始化数据库和迁移
db.init_app(app)
migrate = Migrate(app, db)
csrf = CSRFProtect(app)
bcrypt = Bcrypt(app)

# 初始化登录管理器
login_manager = LoginManager(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# 导入路由
from routes import *

@app.context_processor
def inject_globals():
    return {"current_year": datetime.utcnow().year}


@app.after_request
def auto_inject_csrf_to_post_forms(response):
    content_type = (response.content_type or '').lower()
    if 'text/html' not in content_type:
        return response

    html = response.get_data(as_text=True)
    if not html or '<form' not in html.lower():
        return response

    token = generate_csrf()

    form_pattern = re.compile(
        r'(<form\b[^>]*\bmethod\s*=\s*["\']?post["\']?[^>]*>)(.*?)(</form>)',
        flags=re.IGNORECASE | re.DOTALL,
    )

    def inject_hidden_input(match):
        form_open, form_body, form_close = match.groups()
        if re.search(r'name\s*=\s*["\']csrf_token["\']', form_body, flags=re.IGNORECASE):
            return match.group(0)
        hidden = f'<input type="hidden" name="csrf_token" value="{token}">'
        return f'{form_open}{hidden}{form_body}{form_close}'

    patched_html = form_pattern.sub(inject_hidden_input, html)
    if patched_html != html:
        response.set_data(patched_html)
    return response


def bootstrap_defaults():
    with app.app_context():
        # 演示环境兜底：若核心表缺失则自动建表，避免空库导致页面报错
        from models import Category, Tag, Post, Comment, Notification, ViewEvent, FollowEvent

        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        required_tables = {'user', 'post', 'comment', 'category', 'tag'}

        if not required_tables.issubset(tables):
            db.create_all()
            inspector = inspect(db.engine)
            tables = set(inspector.get_table_names())

        if {'category', 'tag', 'user'}.issubset(tables):
            if Category.query.count() == 0:
                default_categories = ['技术', '生活', '旅行', '美食', '运动']
                for cat in default_categories:
                    db.session.add(Category(name=cat))
                db.session.commit()

            if Tag.query.count() == 0:
                default_tags = ['Python', 'Flask', 'Web开发', '数据库', '编程']
                for tag in default_tags:
                    db.session.add(Tag(name=tag))
                db.session.commit()

            # 强制固定管理员账号：用户名 arousro，密码 123456
            password_hash = bcrypt.generate_password_hash('123456').decode('utf-8')
            admin = User.query.filter_by(username='arousro').first()
            if not admin:
                admin = User(username='arousro', password=password_hash, is_admin=True)
                db.session.add(admin)
            else:
                admin.password = password_hash
                admin.is_admin = True
            db.session.commit()

            def ensure_user(username: str, password_plain: str, *, is_admin: bool = False) -> User:
                u = User.query.filter_by(username=username).first()
                pwd_hash = bcrypt.generate_password_hash(password_plain).decode('utf-8')
                if not u:
                    u = User(username=username, password=pwd_hash, is_admin=is_admin)
                    db.session.add(u)
                else:
                    u.password = pwd_hash
                    u.is_admin = bool(is_admin or u.is_admin)
                db.session.flush()
                return u

            def seed_demo_data():
                # 仅在启用开关且数据量很少时填充，避免污染真实数据
                if not app.config.get('DEMO_SEED'):
                    return
                if Post.query.count() >= 8:
                    return

                alice = ensure_user('alice', '123456', is_admin=False)
                bob = ensure_user('bob', '123456', is_admin=False)
                carol = ensure_user('carol', '123456', is_admin=False)
                dave = ensure_user('dave', '123456', is_admin=False)

                categories = {c.name: c for c in Category.query.all()}
                tags = {t.name: t for t in Tag.query.all()}

                def pick_category(name: str) -> Category | None:
                    return categories.get(name)

                def pick_tags(names: list[str]):
                    return [tags[n] for n in names if n in tags]

                demo_posts = [
                    dict(
                        author=alice,
                        title='Flask 入门：从路由到模板渲染',
                        category='技术',
                        tags=['Python', 'Flask', 'Web开发'],
                        content=(
                            '<p>这篇文章用最小示例带你跑通一个 Flask 应用：路由、模板、静态资源与表单。</p>'
                            '<h2>1. 路由</h2><p>用 <code>@app.route</code> 定义页面入口。</p>'
                            '<h2>2. 模板</h2><p>用 Jinja2 让页面结构更清晰。</p>'
                            '<p>最后我们会加上登录、评论、点赞，让功能更贴近真实项目。</p>'
                        ),
                    ),
                    dict(
                        author=bob,
                        title='如何写出更“可展示”的项目：指标面板与排行榜',
                        category='技术',
                        tags=['Web开发', '数据库'],
                        content=(
                            '<p>做答辩时最关键的是“可讲述”。把行为沉淀成数据，再把数据可视化，就能讲清楚价值。</p>'
                            '<ul><li>浏览趋势：访问事件聚合</li><li>热门文章：views/like/favorite 组合评分</li></ul>'
                            '<p>即使功能不复杂，展示也会很饱满。</p>'
                        ),
                    ),
                    dict(
                        author=carol,
                        title='旅行随笔：把风景写进代码里',
                        category='旅行',
                        tags=['编程'],
                        content=(
                            '<p>旅行像是一次重启：把杂乱的缓存清掉，让自己重新对世界好奇。</p>'
                            '<p>这次路过海边，想到“技术栈”也像行李：带对了轻松，带多了累赘。</p>'
                        ),
                    ),
                    dict(
                        author=dave,
                        title='美食记录：三分钟搞定一碗番茄鸡蛋面',
                        category='美食',
                        tags=['生活'],
                        content=(
                            '<p>番茄炒出沙，鸡蛋先成型，最后合体收汁。</p>'
                            '<p>关键是火候：大火出香，小火入味。</p>'
                        ),
                    ),
                    dict(
                        author=admin,
                        title='项目演示指南：从注册到通知闭环',
                        category='技术',
                        tags=['Flask', '数据库'],
                        content=(
                            '<p>这一篇用来给答辩演示：注册用户 → 发帖 → 点赞/收藏/评论/关注 → 通知中心查看。</p>'
                            '<p>管理员还可以进行分类/标签管理，保证内容体系可维护。</p>'
                        ),
                    ),
                ]

                created_posts: list[Post] = []
                for item in demo_posts:
                    p = Post(
                        title=item['title'],
                        content=item['content'],
                        author=item['author'],
                        category_id=(pick_category(item['category']).id if pick_category(item['category']) else None),
                        views=0,
                    )
                    p.tags = pick_tags(item['tags'])
                    db.session.add(p)
                    created_posts.append(p)

                db.session.flush()

                # 评论 + 点赞 + 收藏 + 关注，顺便产出通知
                def add_comment(post_obj: Post, author: User, text: str):
                    c = Comment(content=text, author=author, post=post_obj)
                    db.session.add(c)
                    db.session.flush()
                    if post_obj.user_id != author.id:
                        db.session.add(
                            Notification(
                                recipient_id=post_obj.user_id,
                                actor_id=author.id,
                                type='post_comment',
                                post_id=post_obj.id,
                                comment_id=c.id,
                                is_read=False,
                            )
                        )
                    return c

                # 关注关系 + follow_event + 通知
                def follow(follower: User, target: User):
                    if follower.id == target.id:
                        return
                    if follower.following.filter_by(id=target.id).first():
                        return
                    follower.following.append(target)
                    db.session.add(FollowEvent(actor_id=follower.id, target_id=target.id, action='follow'))
                    db.session.add(
                        Notification(
                            recipient_id=target.id,
                            actor_id=follower.id,
                            type='user_follow',
                            post_id=None,
                            comment_id=None,
                            is_read=False,
                        )
                    )

                # 浏览事件（用于趋势/统计更饱满）
                def add_views(post_obj: Post, n: int):
                    post_obj.views = int(post_obj.views or 0) + int(n)
                    for _ in range(min(n, 30)):
                        db.session.add(ViewEvent(post_id=post_obj.id, viewer_user_id=None))

                # 行为编排
                if created_posts:
                    add_views(created_posts[0], 35)
                    add_views(created_posts[1], 22)
                    add_views(created_posts[2], 12)
                    add_views(created_posts[3], 8)
                    add_views(created_posts[4], 16)

                    # 评论
                    add_comment(created_posts[0], bob, '讲得很清晰，路由+模板这一套非常适合答辩演示。')
                    add_comment(created_posts[0], admin, '后面我会补一个“通知闭环”的演示，欢迎继续完善。')
                    add_comment(created_posts[1], alice, '数据面板+排行榜确实能把价值讲出来，点赞。')
                    add_comment(created_posts[4], alice, '按这个流程走，现场演示会非常顺。')

                    # 点赞/收藏（用关联表关系）
                    # Post.liked_by / Post.favorited_by 是 dynamic，append 即可
                    created_posts[0].liked_by.append(admin)
                    created_posts[0].liked_by.append(bob)
                    created_posts[1].liked_by.append(alice)
                    created_posts[1].favorited_by.append(admin)
                    created_posts[2].favorited_by.append(bob)

                    # 点赞通知（给作者）
                    db.session.add(
                        Notification(
                            recipient_id=created_posts[0].user_id,
                            actor_id=admin.id,
                            type='post_like',
                            post_id=created_posts[0].id,
                            comment_id=None,
                            is_read=False,
                        )
                    )
                    db.session.add(
                        Notification(
                            recipient_id=created_posts[0].user_id,
                            actor_id=bob.id,
                            type='post_like',
                            post_id=created_posts[0].id,
                            comment_id=None,
                            is_read=False,
                        )
                    )

                    # 关注
                    follow(alice, bob)
                    follow(bob, alice)
                    follow(carol, alice)
                    follow(admin, alice)

                db.session.commit()

            seed_demo_data()


bootstrap_defaults()


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)
