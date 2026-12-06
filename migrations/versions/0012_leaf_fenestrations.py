from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE leaflab.leaves
        ADD COLUMN fenestrations_left integer CHECK (fenestrations_left BETWEEN 0 AND 9999),
        ADD COLUMN fenestrations_right integer CHECK (fenestrations_right BETWEEN 0 AND 9999)
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before removing leaf counts.")
