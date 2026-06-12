import requests

from config import STUDENT_ID, STUDENT_SERVER_URL, TEACHER_BASE_URL


def main() -> None:
    resp = requests.post(
        f"{TEACHER_BASE_URL}/competition/register",
        headers={"X-Student-ID": STUDENT_ID},
        json={"server_url": STUDENT_SERVER_URL},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    print(data)
    # RegisterResponse: message, student_id, server_url
    print(
        f"✅ {data.get('message', '')} | "
        f"student_id={data.get('student_id')} | "
        f"server_url={data.get('server_url')}"
    )


if __name__ == "__main__":
    main()
