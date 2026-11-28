import argparse
import os
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv

from leaflab.auth import Owner
from leaflab.db import engine_for
from leaflab.service import Service, json_data

load_dotenv()
parser = argparse.ArgumentParser()
parser.add_argument("--owner", type=UUID, required=True)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
if args.owner not in {
    UUID(item.strip()) for item in os.environ["LEAFLAB_ALLOWED_USER_IDS"].split(",")
}:
    raise SystemExit("Owner must be allowlisted")
result = Service(engine_for(os.environ["DATABASE_URL"])).export_owner_data(
    Owner(args.owner)
)
fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
with os.fdopen(fd, "w") as handle:
    handle.write(json_data(result))
