"""users.token_version for revoking tokens after a password change

Revision ID: d5e9f3a2b8c4
Revises: c4d8e2f1a7b3
Create Date: 2026-12-05 14:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'd5e9f3a2b8c4'
down_revision = 'c4d8e2f1a7b3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # server_default gives every existing user 0, which matches tokens issued before this column existed,
    # so nobody is logged out by the upgrade.
    op.add_column("users", sa.Column("token_version", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("users", "token_version")
