import argparse

import requests

from config import STUDENT_ID, TEACHER_BASE_URL


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Trigger the exam on the Teacher Server."
    )
    parser.add_argument(
        "--document-received",
        action="store_true",
        help=(
            "Set this on RE-submissions: the document was already uploaded, "
            "chunked and embedded, so the Teacher Server will skip /upload and "
            "only send questions. Omit it on the very first run."
        ),
    )
    args = parser.parse_args()

    resp = requests.post(
        f"{TEACHER_BASE_URL}/competition/evaluate",
        headers={"X-Student-ID": STUDENT_ID},
        json={"document_received": args.document_received},
        timeout=800,
    )
    resp.raise_for_status()
    data = resp.json()
    print(data)
    # EvaluateResponse: message, final_score
    print(f"✅ {data.get('message', '')} | final_score={data.get('final_score')}")


if __name__ == "__main__":
    main()
