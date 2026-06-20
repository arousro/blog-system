"""add post views column

Revision ID: 878a1d601a8c
Revises: 322fd38c1046
Create Date: 2026-03-25 19:45:22.294732

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision = '878a1d601a8c'
down_revision = '322fd38c1046'
branch_labels = None
depends_on = None


def _table_exists(bind, table_name):
    return table_name in inspect(bind).get_table_names()


def _column_exists(bind, table_name, column_name):
    cols = inspect(bind).get_columns(table_name)
    return any(c['name'] == column_name for c in cols)


def upgrade():
    bind = op.get_bind()

    if not _table_exists(bind, 'user_follows'):
        op.create_table(
            'user_follows',
            sa.Column('follower_id', sa.Integer(), nullable=False),
            sa.Column('followed_id', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['followed_id'], ['user.id']),
            sa.ForeignKeyConstraint(['follower_id'], ['user.id']),
            sa.PrimaryKeyConstraint('follower_id', 'followed_id')
        )

    if not _table_exists(bind, 'post_favorites'):
        op.create_table(
            'post_favorites',
            sa.Column('post_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['post_id'], ['post.id']),
            sa.ForeignKeyConstraint(['user_id'], ['user.id']),
            sa.PrimaryKeyConstraint('post_id', 'user_id')
        )

    if not _table_exists(bind, 'post_likes'):
        op.create_table(
            'post_likes',
            sa.Column('post_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['post_id'], ['post.id']),
            sa.ForeignKeyConstraint(['user_id'], ['user.id']),
            sa.PrimaryKeyConstraint('post_id', 'user_id')
        )

    if _table_exists(bind, 'post') and not _column_exists(bind, 'post', 'views'):
        with op.batch_alter_table('post', schema=None) as batch_op:
            batch_op.add_column(sa.Column('views', sa.Integer(), nullable=False, server_default='0'))

        with op.batch_alter_table('post', schema=None) as batch_op:
            batch_op.alter_column('views', server_default=None)


def downgrade():
    bind = op.get_bind()

    if _table_exists(bind, 'post') and _column_exists(bind, 'post', 'views'):
        with op.batch_alter_table('post', schema=None) as batch_op:
            batch_op.drop_column('views')

    if _table_exists(bind, 'post_likes'):
        op.drop_table('post_likes')
    if _table_exists(bind, 'post_favorites'):
        op.drop_table('post_favorites')
    if _table_exists(bind, 'user_follows'):
        op.drop_table('user_follows')
