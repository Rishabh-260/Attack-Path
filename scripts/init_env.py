import os
import secrets
from pathlib import Path


def main() -> None:
    target = Path(__file__).resolve().parents[1] / ".env"
    try:
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(".env already exists. Use the existing RANGE_OPERATOR_KEY.")
        return

    with open(descriptor, "w", encoding="ascii", newline="\n") as stream:
        stream.write(
            f"RANGE_OPERATOR_KEY={secrets.token_urlsafe(32)}\n"
            f"POSTGRES_PASSWORD={secrets.token_urlsafe(32)}\n"
            "RANGE_PORT=8080\n"
        )
    print("Created .env. Use its RANGE_OPERATOR_KEY to open a session.")


if __name__ == "__main__":
    main()
