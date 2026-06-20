import sqlite3
from pathlib import Path

DB_PATH = Path("instance/blog_users.db")  # 按你的实际库路径改

def has_column(conn, table, column):
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == column for r in rows)

def table_exists(conn, table):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,)
    ).fetchone()
    return row is not None

def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"数据库不存在: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")

    # 1) 补列：user.is_admin
    if table_exists(conn, "user") and not has_column(conn, "user", "is_admin"):
        conn.execute("ALTER TABLE user ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0;")
        print("Added column: user.is_admin")
    else:
        print("Skip column: user.is_admin")

    # 2) 补列：post.views
    if table_exists(conn, "post") and not has_column(conn, "post", "views"):
        conn.execute("ALTER TABLE post ADD COLUMN views INTEGER NOT NULL DEFAULT 0;")
        print("Added column: post.views")
    else:
        print("Skip column: post.views")

    # 3) 点赞关系表
    conn.execute("""
    CREATE TABLE IF NOT EXISTS post_likes (
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        PRIMARY KEY (post_id, user_id),
        FOREIGN KEY(post_id) REFERENCES post(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES user(id) ON DELETE CASCADE
    );
    """)

    # 4) 收藏关系表
    conn.execute("""
    CREATE TABLE IF NOT EXISTS post_favorites (
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        PRIMARY KEY (post_id, user_id),
        FOREIGN KEY(post_id) REFERENCES post(id) ON DELETE CASCADE,
        FOREIGN KEY(user_id) REFERENCES user(id) ON DELETE CASCADE
    );
    """)

    # 5) 关注关系表（用户关注用户）
    conn.execute("""
    CREATE TABLE IF NOT EXISTS user_follows (
        follower_id INTEGER NOT NULL,
        followed_id INTEGER NOT NULL,
        PRIMARY KEY (follower_id, followed_id),
        FOREIGN KEY(follower_id) REFERENCES user(id) ON DELETE CASCADE,
        FOREIGN KEY(followed_id) REFERENCES user(id) ON DELETE CASCADE
    );
    """)

    # 可选索引（提升查询性能）
    conn.execute("CREATE INDEX IF NOT EXISTS idx_post_likes_user_id ON post_likes(user_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_post_favorites_user_id ON post_favorites(user_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_user_follows_followed_id ON user_follows(followed_id);")

    conn.commit()
    conn.close()
    print("Patch completed.")

if __name__ == "__main__":
    main()