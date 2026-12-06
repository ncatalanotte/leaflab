from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE leaflab.leaves
        ADD COLUMN blade_shape text CHECK (blade_shape IN ('standard', 'clarinervium', 'warocqueanum', 'veitchii', 'photo')),
        ADD COLUMN blade_trace jsonb,
        ADD CHECK ((blade_shape IS NOT DISTINCT FROM 'photo') = (blade_trace IS NOT NULL))
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup before removing saved leaf outlines.")
