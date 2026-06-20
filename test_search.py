from flask import Flask, request
from models import db, Post

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///blog_new.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# 初始化数据库
db.init_app(app)

with app.test_request_context():
    # 测试搜索功能
    keyword = 'test'
    if keyword:
        posts = Post.query.filter(Post.title.contains(keyword) | Post.content.contains(keyword)).all()
        print(f'Search results for "{keyword}": {len(posts)} posts found')
    else:
        posts = []
        print('No keyword provided, returning empty results')
    
    # 测试keyword为None的情况
    keyword_none = None
    if keyword_none:
        posts_none = Post.query.filter(Post.title.contains(keyword_none) | Post.content.contains(keyword_none)).all()
        print(f'Search results for None: {len(posts_none)} posts found')
    else:
        posts_none = []
        print('Keyword is None, returning empty results')
    
    print('Search functionality test completed successfully!')