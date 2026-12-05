"""case-insensitive unique usernames

Revision ID: a1c9e4b7d2f0
Revises: f3e6739ddd06
Create Date: 2026-12-05 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'a1c9e4b7d2f0'
down_revision = 'f3e6739ddd06'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fail early with a readable message if existing data already violates the new rule.
    clashes = op.get_bind().execute(
        sa.text(
            "SELECT lower(username) AS name, count(*) AS n, string_agg(username, ', ') AS variants "
            "FROM users GROUP BY lower(username) HAVING count(*) > 1"
        )
    ).fetchall()
    if clashes:
        details = "; ".join(f"{row.variants}" for row in clashes)
        raise RuntimeError(
            "Cannot make usernames case-insensitive: these usernames differ only by case: "
            f"{details}. Rename or delete one of each pair, then run the migration again."
        )
    op.create_index('uq_users_username_lower', 'users', [sa.text('lower(username)')], unique=True)


def downgrade() -> None:
    op.drop_index('uq_users_username_lower', table_name='users')
