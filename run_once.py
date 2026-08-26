import json

from app.config import get_settings
from app.container import build_processor, build_repository


if __name__ == "__main__":
    settings = get_settings()
    repository = build_repository(settings)
    print(json.dumps(build_processor(settings, repository).run(), indent=2))

