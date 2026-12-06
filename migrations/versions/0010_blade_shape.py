from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE leaflab.plants ADD COLUMN blade_shape text NOT NULL DEFAULT 'standard'
        CHECK (blade_shape IN ('standard', 'clarinervium', 'warocqueanum', 'veitchii'))
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before removing plant blade shapes.")
