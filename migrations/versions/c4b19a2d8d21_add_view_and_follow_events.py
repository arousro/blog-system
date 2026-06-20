"""add view and follow events

Revision ID: c4b19a2d8d21
Revises: b53e7797197f
Create Date: 2026-03-27 23:55:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4b19a2d8d21'
down_revision = 'b53e7797197f'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'view_event',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('post_id', sa.Integer(), nullable=False),
        sa.Column('viewer_user_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['post_id'], ['post.id']),
        sa.ForeignKeyConstraint(['viewer_user_id'], ['user.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_view_event_created_at', 'view_event', ['created_at'], unique=False)
    op.create_index('ix_view_event_post_id', 'view_event', ['post_id'], unique=False)
    op.create_index('ix_view_event_viewer_user_id', 'view_event', ['viewer_user_id'], unique=False)

    op.create_table(
        'follow_event',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(length=10), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['user.id']),
        sa.ForeignKeyConstraint(['target_id'], ['user.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_follow_event_created_at', 'follow_event', ['created_at'], unique=False)
    op.create_index('ix_follow_event_actor_id', 'follow_event', ['actor_id'], unique=False)
    op.create_index('ix_follow_event_target_id', 'follow_event', ['target_id'], unique=False)


def downgrade():
    op.drop_index('ix_follow_event_target_id', table_name='follow_event')
    op.drop_index('ix_follow_event_actor_id', table_name='follow_event')
    op.drop_index('ix_follow_event_created_at', table_name='follow_event')
    op.drop_table('follow_event')

    op.drop_index('ix_view_event_viewer_user_id', table_name='view_event')
    op.drop_index('ix_view_event_post_id', table_name='view_event')
    op.drop_index('ix_view_event_created_at', table_name='view_event')
    op.drop_table('view_event')

