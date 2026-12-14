"""entities.registration_key: upsert key for registry connectors

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa

from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('entities', sa.Column('registration_key', sa.String(length=40), nullable=True))
    op.create_unique_constraint('uq_entities_registration_key', 'entities', ['registration_key'])


def downgrade() -> None:
    op.drop_constraint('uq_entities_registration_key', 'entities', type_='unique')
    op.drop_column('entities', 'registration_key')
