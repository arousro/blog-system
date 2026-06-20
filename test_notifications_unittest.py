import os
import tempfile
import unittest

from app import app
from models import db, User, Post, Notification


class NotificationFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        cls._tmp.close()
        app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=False,
            SQLALCHEMY_DATABASE_URI="sqlite:///" + cls._tmp.name.replace("\\", "/"),
        )

        with app.app_context():
            db.drop_all()
            db.create_all()

    @classmethod
    def tearDownClass(cls):
        try:
            os.unlink(cls._tmp.name)
        except OSError:
            pass

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            Notification.query.delete()
            Post.query.delete()
            User.query.delete()
            db.session.commit()

            # register two users
            self.client.post("/register", data={"username": "alice", "password": "pass"}, follow_redirects=True)
            self.client.post("/register", data={"username": "bob", "password": "pass"}, follow_redirects=True)

            alice = User.query.filter_by(username="alice").first()
            bob = User.query.filter_by(username="bob").first()
            self.alice_id = alice.id
            self.bob_id = bob.id

            # alice creates a post (direct insert)
            p = Post(title="Hello", content="World", user_id=self.alice_id)
            db.session.add(p)
            db.session.commit()
            self.post_id = p.id

    def login(self, username):
        return self.client.post("/login", data={"username": username, "password": "pass"}, follow_redirects=True)

    def logout(self):
        return self.client.get("/logout", follow_redirects=True)

    def test_follow_creates_notification(self):
        self.login("bob")
        self.client.post(f"/user/{self.alice_id}/follow", follow_redirects=True)
        with app.app_context():
            n = Notification.query.filter_by(recipient_id=self.alice_id, type="user_follow").first()
            self.assertIsNotNone(n)
            self.assertEqual(n.actor_id, self.bob_id)

    def test_post_like_creates_notification_once(self):
        self.login("bob")
        self.client.post(f"/post/{self.post_id}/like", follow_redirects=True)
        # unlike + like again should not create duplicate (dedupe=True)
        self.client.post(f"/post/{self.post_id}/like", follow_redirects=True)
        self.client.post(f"/post/{self.post_id}/like", follow_redirects=True)
        with app.app_context():
            notes = Notification.query.filter_by(recipient_id=self.alice_id, type="post_like", post_id=self.post_id).all()
            self.assertEqual(len(notes), 1)

    def test_comment_creates_notification_each_time(self):
        self.login("bob")
        self.client.post(f"/post/{self.post_id}/comment", data={"content": "c1"}, follow_redirects=True)
        self.client.post(f"/post/{self.post_id}/comment", data={"content": "c2"}, follow_redirects=True)
        with app.app_context():
            notes = Notification.query.filter_by(recipient_id=self.alice_id, type="post_comment", post_id=self.post_id).all()
            self.assertEqual(len(notes), 2)

    def test_mark_all_read(self):
        self.login("bob")
        self.client.post(f"/post/{self.post_id}/like", follow_redirects=True)
        self.client.post(f"/post/{self.post_id}/comment", data={"content": "c1"}, follow_redirects=True)
        self.logout()

        self.login("alice")
        self.client.post("/notifications/read_all", follow_redirects=True)
        with app.app_context():
            unread = Notification.query.filter_by(recipient_id=self.alice_id, is_read=False).count()
            self.assertEqual(unread, 0)


if __name__ == "__main__":
    unittest.main()

