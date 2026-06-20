"""add notifications

Revision ID: ef2d3a4b5c6d
Revises: d1f0b3c1a6c9
Create Date: 2026-03-28 00:10:00.000000

"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'ef2d3a4b5c6d'
down_revision = 'd1f0b3c1a6c9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'notification',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('recipient_id', sa.Integer(), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=True),
        sa.Column('type', sa.String(length=30), nullable=False),
        sa.Column('post_id', sa.Integer(), nullable=True),
        sa.Column('comment_id', sa.Integer(), nullable=True),
        sa.Column('is_read', sa.Boolean(), nullable=False, server_default=sa.text('0')),
        sa.ForeignKeyConstraint(['actor_id'], ['user.id']),
        sa.ForeignKeyConstraint(['comment_id'], ['comment.id']),
        sa.ForeignKeyConstraint(['post_id'], ['post.id']),
        sa.ForeignKeyConstraint(['recipient_id'], ['user.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_notification_created_at', 'notification', ['created_at'], unique=False)
    op.create_index('ix_notification_recipient_id', 'notification', ['recipient_id'], unique=False)
    op.create_index('ix_notification_actor_id', 'notification', ['actor_id'], unique=False)
    op.create_index('ix_notification_type', 'notification', ['type'], unique=False)
    op.create_index('ix_notification_post_id', 'notification', ['post_id'], unique=False)
    op.create_index('ix_notification_comment_id', 'notification', ['comment_id'], unique=False)
    op.create_index('ix_notification_is_read', 'notification', ['is_read'], unique=False)


def downgrade():
    op.drop_index('ix_notification_is_read', table_name='notification')
    op.drop_index('ix_notification_comment_id', table_name='notification')
    op.drop_index('ix_notification_post_id', table_name='notification')
    op.drop_index('ix_notification_type', table_name='notification')
    op.drop_index('ix_notification_actor_id', table_name='notification')
    op.drop_index('ix_notification_recipient_id', table_name='notification')
    op.drop_index('ix_notification_created_at', table_name='notification')
    op.drop_table('notification')

