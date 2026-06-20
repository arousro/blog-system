import os


class Config:
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key')
    SQLALCHEMY_DATABASE_URI = 'sqlite:///' + os.path.join(BASE_DIR, 'blog_users.db').replace('\\', '/')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # 演示数据开关：设置 DEMO_SEED=1 可自动填充示例内容（仅在库内容很少时）
    DEMO_SEED = os.environ.get('DEMO_SEED', '').strip() in {'1', 'true', 'True', 'yes', 'YES'}
    POST_IMAGE_FOLDER = os.path.join(BASE_DIR, 'static', 'post_images')
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB limit
