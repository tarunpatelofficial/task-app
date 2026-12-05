"""task version column for optimistic locking

Revision ID: c4d8e2f1a7b3
Revises: a1c9e4b7d2f0
Create Date: 2026-12-05 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'c4d8e2f1a7b3'
down_revision = 'a1c9e4b7d2f0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # server_default fills every existing row with 1, so this is safe on a database that already has tasks
    op.add_column("tasks", sa.Column("version", sa.Integer(), server_default="1", nullable=False))


def downgrade() -> None:
    op.drop_column("tasks", "version")
