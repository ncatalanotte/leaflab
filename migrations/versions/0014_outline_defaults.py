from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE leaflab.plants
            ADD COLUMN reuse_blade_trace boolean NOT NULL DEFAULT false;
        ALTER TABLE leaflab.leaves
            ADD COLUMN outline_override jsonb;
    """)


def downgrade():
    raise RuntimeError(
        "Restore a verified backup before removing leaf outline overrides."
    )
